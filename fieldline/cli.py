import argparse
import json
import shutil
import sys
from pathlib import Path

import httpx

from fieldline import dataset, extract, ingest, schema


def check_site(folder: Path) -> int:
    """Validate a folder of site files and return how many reports it has."""

    def load(name: str):
        return json.loads((folder / name).read_text())

    schema.Config.model_validate(load("config.json"))
    meta = schema.Meta.model_validate(load("meta.json"))
    schema.Metrics.model_validate(load("metrics.json"))
    if (folder / "board.json").exists():
        schema.Board.model_validate(load("board.json"))
    rows = [schema.ReportRow.model_validate(r) for r in load("reports.json")]
    for row in rows:
        detail = schema.ReportDetail.model_validate(load(f"reports/{row.id}.json"))
        if any(getattr(detail, f) != getattr(row, f) for f in schema.ReportRow.model_fields):
            raise ValueError(f"report {row.id} differs between the list and its own file")
    if meta.report_count != len(rows):
        raise ValueError("report_count does not match reports.json")
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fieldline")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate a folder of site files")
    check.add_argument("folder", type=Path)
    fetch = commands.add_parser("ingest", help="download and clean FDA reports")
    fetch.add_argument("--out", type=Path, default=Path("data"))
    build = commands.add_parser("dataset", help="group copies and split the clean reports")
    build.add_argument("--out", type=Path, default=Path("data"))
    pack = commands.add_parser("kaggle-pack", help="write the folder to upload to Kaggle")
    pack.add_argument("--data", type=Path, default=Path("data"))
    pack.add_argument("--out", type=Path, default=Path("build/kaggle"))
    label = commands.add_parser("label", help="open the page for labelling reports by hand")
    label.add_argument("--data", type=Path, default=Path("data"))
    label.add_argument("--labels", type=Path, default=Path("golden/labels.jsonl"))
    label.add_argument("--port", type=int, default=8000)
    score = commands.add_parser("evaluate", help="score every system against the hand labels")
    score.add_argument("--practice", action="store_true", help="score the practice reports and save nothing")
    score.add_argument("--search", action="store_true", help="score the search instead, and save it")
    find = commands.add_parser("index", help="build the search index")
    find.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    try:
        if args.command == "ingest":
            with httpx.Client(timeout=60) as client:
                stats = ingest.fetch_sample(args.out, client)
            summary = ingest.clean_all(args.out)
            print(f"Downloaded {stats.rows} rows in {stats.requests} requests")
            print(f"Kept {summary.kept}, rejected {dict(summary.rejected)}")
            return 0
        if args.command == "dataset":
            print(f"Built {dict(dataset.run(args.out))}")
            return 0
        if args.command == "kaggle-pack":
            rows = [dataset.DatasetRow.model_validate_json(x) for x in (args.data / "dataset.jsonl").open()]
            count = extract.write_pack(rows, args.out)
            print(f"Packed {count} reports in {shutil.make_archive(str(args.out), 'zip', args.out)}")
            return 0
        if args.command == "label":
            import uvicorn

            from fieldline.api import create_app

            app = create_app(args.data, args.labels)
            print(f"Open http://127.0.0.1:{args.port}/label?set=practice  (Control+C stops it)", flush=True)
            uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
            return 0
        if args.command == "index" or (args.command == "evaluate" and args.search):
            from fieldline import search

            folder = args.data if args.command == "index" else Path("data")
            rows = [dataset.DatasetRow.model_validate_json(x) for x in (folder / "dataset.jsonl").open()]
            rows = [r for r in rows if r.split in ("demo", "spare")]  # never the reports used for scoring
            if args.command == "index":
                search.build_index(rows, folder / "search.db")
                print(f"Indexed {len(rows)} reports")
                return 0
            result = search.evaluate_search(search.Index(folder / "search.db"), rows, search.load_queries())
            Path("results").mkdir(exist_ok=True)
            Path("results/search.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "evaluate":
            from fieldline import evaluate

            metrics = evaluate.evaluate(evaluate.Paths(), "tune" if args.practice else "golden")
            print(f"{metrics.golden_count} reports" + (", practice only, not saved" if args.practice else ""))
            print(evaluate.as_table(metrics))
            return 0
        print(f"OK: {check_site(args.folder)} reports")
    except (OSError, ValueError, httpx.HTTPError) as error:
        print(f"Failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
