import json
from pathlib import Path

import pytest
from test_evaluate import TEXTS, answer, label, row, train_rows, write, write_run
from test_search import FakeModels

from fieldline import evaluate as ev
from fieldline.export import check_site, export_site
from fieldline.extract import load_hard_cases


@pytest.fixture
def project(tmp_path):
    p = ev.Paths(tmp_path)
    rows = [row(i, "golden", TEXTS["Crack"], rank=i) for i in range(200)]
    rows += [row(i, "tune", TEXTS["Crack"], rank=i) for i in range(200, 250)]
    rows += [row(i, "demo", f"THE CASE WAS CRACKED 😀 ON UNIT {i} " + "AND MORE " * 30) for i in range(300, 306)]
    write(p.dataset, [r.model_dump_json() for r in rows + train_rows()])
    write(p.labels, [label(i).model_dump_json() for i in range(100)])
    (p.root / "data" / "raw").mkdir()
    ids = [r.id for r in rows] + [c.id for c in load_hard_cases()]
    for key in ("small", "reference"):
        write_run(p, key, ids, raw=answer(quote="CRACKED"))
    ev.evaluate(p)
    return p


def export(p, **kw):
    out = p.root / "site"
    return out, export_site(p, out, snapshot_date="2026-12-27", models=FakeModels(), **kw)


def load(path: Path):
    return json.loads(path.read_text())


def test_export_passes_the_site_checks(project):
    out, count = export(project)
    assert count == check_site(out) == 6
    assert load(out / "meta.json")["sample"] is False and load(out / "metrics.json")["sample"] is False
    assert load(out / "config.json") == {
        "mode": "static", "features": {"board": False, "live": False}, "live": {"kind": "none", "url": None}}
    assert not (out / "board.json").exists()


def test_reports_have_answers_and_links_that_work(project):
    out, _ = export(project)
    ids = {r["id"] for r in load(out / "reports.json")}
    assert ids == {str(i) for i in range(300, 306)}
    one = load(out / "reports" / "300.json")
    assert one["model"] == "reference" and one["review_status"] == "pending"
    assert one["extraction"]["problem_codes"][0]["quote"]["text"] == "CRACKED"
    assert len(one["snippet"]) <= 140
    assert one["similar"] and {s["id"] for s in one["similar"]} <= ids - {"300"}


def test_a_failed_answer_is_shown_as_failed(project):
    runs = project.runs / "reference.jsonl"
    lines = [json.loads(x) for x in runs.read_text().splitlines()]
    for x in lines:
        if x["id"] == "301":
            x["raw"] = "broken {"
    write(runs, [json.dumps(x) for x in lines])
    ev.evaluate(project)
    out, _ = export(project)
    one = load(out / "reports" / "301.json")
    assert one["extraction"] is None and one["extraction_error"] and one["problem_codes"] == []


def test_live_address_is_written_when_given(project):
    out, _ = export(project, live_url="https://example.hf.space")
    assert load(out / "config.json")["live"] == {"kind": "gradio", "url": "https://example.hf.space"}


@pytest.mark.parametrize("change", ["labels", "runs", "missing"])
def test_missing_or_outdated_results_stop_the_export(project, change):
    if change == "labels":
        with project.labels.open("a") as f:
            f.write(label(150).model_dump_json() + "\n")
    elif change == "runs":
        write_run(project, "small", ids=["1"])
    else:
        project.metrics.unlink()
    with pytest.raises((ValueError, OSError), match="fieldline evaluate"):
        export(project)
    assert not (project.root / "site").exists()


def test_a_missing_answer_stops_the_export(project):
    runs = project.runs / "reference.jsonl"
    write(runs, [x for x in runs.read_text().splitlines() if json.loads(x)["id"] != "303"])
    ev.evaluate(project)
    with pytest.raises(ValueError, match="no answer for 1"):
        export(project)


def test_exporting_again_replaces_the_files_but_never_other_folders(project):
    out, _ = export(project)
    (out / "reports" / "999.json").write_text("{}")
    export(project)
    assert not (out / "reports" / "999.json").exists()
    other = project.root / "important"
    other.mkdir()
    (other / "thesis.txt").write_text("keep")
    with pytest.raises(ValueError, match="not a Fieldline site"):
        export_site(project, other, snapshot_date="2026-12-27", models=FakeModels())
    assert (other / "thesis.txt").read_text() == "keep"
    assert sorted(x.name for x in project.root.iterdir() if "part" in x.name) == []


def test_export_includes_the_board(project):
    ids = [str(i) for i in range(306)] + [c.id for c in load_hard_cases()]
    write_run(project, "trained", ids)
    with pytest.raises(ValueError, match="fieldline evaluate"):
        export(project)
    ev.evaluate(project)
    out, _ = export(project)
    assert check_site(out) == 6
    assert load(out / "config.json")["features"]["board"] is True
    assert not (out / "drill.json").exists(), "too few answers for a drill"
    board = load(out / "board.json")
    assert board["sample"] is False and len(board["tasks"]) == 4
    assert all(t["status"] == "shadowing" for t in board["tasks"])


def test_export_includes_the_drill_when_there_are_enough_answers(tmp_path):
    p = ev.Paths(tmp_path)
    rows = [row(i, "golden", TEXTS["Crack"], rank=i) for i in range(100)]
    rows += [row(i, "demo", f"THE CASE WAS CRACKED ON UNIT {i}") for i in range(300, 306)]
    rows += [row(i, "tune", TEXTS["Crack"]) for i in range(1000, 1400)]
    write(p.dataset, [r.model_dump_json() for r in rows + train_rows()])
    write(p.labels, [label(i).model_dump_json() for i in range(100)])
    for key in ("small", "reference", "trained"):
        write_run(p, key, [r.id for r in rows] + [c.id for c in load_hard_cases()], raw=answer(quote="CRACKED"))
    ev.evaluate(p)
    out, _ = export(p)
    drill = load(out / "drill.json")
    assert drill["sample"] is True and len(drill["runs"]) == 5
    (out / "drill.json").write_text(json.dumps(drill | {"sample": False}))
    with pytest.raises(ValueError):
        check_site(out)
