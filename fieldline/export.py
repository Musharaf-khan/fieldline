"""Write the JSON files the screen reads, and check them."""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from fieldline import schema
from fieldline.dataset import DatasetRow
from fieldline.drill import TooFewAnswers
from fieldline.drill import build as build_drill
from fieldline.evaluate import Paths, load_run, saved_metrics
from fieldline.extract import ROOT, parse_output
from fieldline.promotion import build as build_board
from fieldline.search import Index, build_index

SNIPPET = 140


def check_site(folder: Path) -> int:
    """Validate a folder of site files and return how many reports it has."""

    def load(name: str):
        return json.loads((folder / name).read_text())

    schema.Config.model_validate(load("config.json"))
    meta = schema.Meta.model_validate(load("meta.json"))
    schema.Metrics.model_validate(load("metrics.json"))
    if (folder / "board.json").exists():
        schema.Board.model_validate(load("board.json"))
    if (folder / "drill.json").exists():
        schema.Drill.model_validate(load("drill.json"))
    rows = [schema.ReportRow.model_validate(r) for r in load("reports.json")]
    for row in rows:
        detail = schema.ReportDetail.model_validate(load(f"reports/{row.id}.json"))
        if any(getattr(detail, f) != getattr(row, f) for f in schema.ReportRow.model_fields):
            raise ValueError(f"report {row.id} differs between the list and its own file")
    if meta.report_count != len(rows):
        raise ValueError("report_count does not match reports.json")
    return len(rows)


def _download_date(paths: Paths) -> str:
    files = list((paths.root / "data" / "raw").glob("*.json"))
    if not files:
        raise FileNotFoundError("The downloaded reports are missing, so the snapshot date is unknown.")
    return datetime.fromtimestamp(max(f.stat().st_mtime for f in files), UTC).date().isoformat()


def export_site(paths: Paths, out: Path, snapshot_date: str | None = None, live_url: str | None = None, models=None) -> int:
    """Write the demo reports with the reference model's answers. Nothing is replaced unless all of it is valid."""
    metrics = saved_metrics(paths)
    # Built now, not copied from results/board.json, so the site can never show an old board.
    board = build_board(paths) if (paths.runs / "trained.jsonl").exists() else None
    if out.exists() and any(out.iterdir()) and not (out / "meta.json").exists():
        raise ValueError(f"{out} is not a Fieldline site folder, so it was left alone.")
    rows = [r for r in map(DatasetRow.model_validate_json, paths.dataset.open()) if r.split == "demo"]
    rows.sort(key=lambda r: (r.date_received, r.id), reverse=True)
    run = load_run(paths.runs / "reference.jsonl", [r.id for r in rows])

    part = out.with_name(out.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    (part / "reports").mkdir(parents=True)

    def write(name: str, data) -> None:
        (part / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")

    try:
        database = part / "search.db"
        build_index(rows, database, models)
        index = Index(database, models)
        listed = []
        for r in rows:
            result = parse_output(run[r.id]["raw"], r.narrative)
            codes = [c.code for c in result.extraction.problem_codes] if result.extraction else []
            row = schema.ReportRow(
                id=r.id, date_received=r.date_received.isoformat(), manufacturer=r.manufacturer, brand=r.brand,
                event_type=r.event_type, review_status="pending", problem_codes=codes, snippet=r.narrative[:SNIPPET],
            )
            detail = schema.ReportDetail(
                **row.model_dump(), report_number=r.report_number, narrative=r.narrative, fda_problem_codes=r.fda_codes,
                extraction=result.extraction, extraction_error=result.error, model=run[r.id]["model"].split("/")[-1],
                similar=[schema.Similar(id=h.id, score=h.score) for h in index.similar(r.id)],
            )
            listed.append(row.model_dump())
            write(f"reports/{r.id}.json", detail.model_dump())
        index.db.close()
        database.unlink()  # the site only needs the links
        write("reports.json", listed)
        write("metrics.json", metrics.model_dump())
        if board:
            write("board.json", board.model_dump(by_alias=True))
            try:
                write("drill.json", build_drill(paths).model_dump())
            except TooFewAnswers:
                pass  # the page leaves the drill out when there is no file
        write("meta.json", schema.Meta(
            sample=False, snapshot_date=snapshot_date or _download_date(paths), report_count=len(rows),
            code_list=list(schema.CODES), components=list(schema.COMPONENTS), outcomes=list(schema.OUTCOMES),
        ).model_dump())
        write("config.json", schema.Config(
            mode="static", features=schema.Features(board=board is not None, live=bool(live_url)),
            live=schema.Live(kind="gradio" if live_url else "none", url=live_url),
        ).model_dump())
        count = check_site(part)
        if out.exists():
            shutil.rmtree(out)
        part.replace(out)
        return count
    finally:
        shutil.rmtree(part, ignore_errors=True)


def write_space(out: Path) -> None:
    """Write the folder to upload as the live Hugging Face Space."""
    if out.exists() and any(out.iterdir()) and not (out / "run_extract.py").exists():
        raise ValueError(f"{out} is not a Fieldline Space folder, so it was left alone.")
    shutil.rmtree(out, ignore_errors=True)
    (out / "fieldline").mkdir(parents=True)
    for source in ("space/app.py", "space/README.md", "space/requirements.txt", "kaggle/run_extract.py"):
        shutil.copy(ROOT / source, out)
    for name in ("__init__.py", "schema.py", "extract.py"):
        shutil.copy(ROOT / "fieldline" / name, out / "fieldline")
