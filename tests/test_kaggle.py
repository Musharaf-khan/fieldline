import importlib.util
import json
from pathlib import Path

import pytest

from fieldline import extract as x
from fieldline.dataset import DatasetRow

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("run_extract", ROOT / "kaggle" / "run_extract.py")
run_extract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_extract)

ROWS = [{"id": str(i), "narrative": "PUMP " * (i + 1), "set": "golden" if i % 2 else "demo"} for i in range(50)]


def fake(batch):
    return [f"answer {len(m[-1]['content'])}" for m in batch]


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_writes_one_complete_row_per_report(tmp_path):
    out = tmp_path / "o.jsonl"
    run_extract.run(ROWS, fake, out, run_extract.MODELS["small"], batch_size=8)
    rows = read(out)
    assert {r["id"] for r in rows} == {r["id"] for r in ROWS} and len(rows) == 50
    assert set(rows[0]) == {"id", "model", "revision", "prompt_version", "raw", "latency_ms"}
    assert rows[0]["prompt_version"] == x.PROMPT_VERSION
    assert rows[0]["revision"] == run_extract.MODELS["small"].revision


def test_resumes_after_a_crash_and_a_half_written_line(tmp_path):
    out = tmp_path / "o.jsonl"
    calls = []

    def crash(batch):
        calls.append(len(batch))
        if len(calls) == 3:
            raise RuntimeError("GPU lost")
        return fake(batch)

    with pytest.raises(RuntimeError):
        run_extract.run(ROWS, crash, out, run_extract.MODELS["small"], batch_size=8)
    assert len(read(out)) == 16
    with out.open("a") as f:
        f.write('{"id": "49", "raw": "cut')
    again = []
    run_extract.run(ROWS, lambda b: again.append(len(b)) or fake(b), out, run_extract.MODELS["small"], batch_size=8)
    assert sum(again) == 34 and len(read(out)) == 50


def test_rows_from_another_prompt_are_redone(tmp_path):
    out = tmp_path / "o.jsonl"
    out.write_text(json.dumps({"id": "1", "prompt_version": "old", "revision": "old"}) + "\n")
    run_extract.run(ROWS, fake, out, run_extract.MODELS["small"], batch_size=8)
    assert len(read(out)) == 50 and all(r["prompt_version"] == x.PROMPT_VERSION for r in read(out))


def test_pack_has_the_right_reports_and_no_answers(tmp_path):
    row = dict(
        report_number="R", date_received="2023-01-01", manufacturer="M", brand="B", event_type="injury",
        fda_codes=["Crack"], maker="M", maker_group="other", copy_group=1, copy_count=1,
    )
    splits = ["train", "golden", "tune", "demo", "spare"]
    rows = [DatasetRow(id=str(i), narrative=f"TEXT {i}", split=s, **row) for i, s in enumerate(splits)]
    assert x.write_pack(rows, tmp_path / "pack") == 33
    packed = read(tmp_path / "pack" / "input.jsonl")
    assert all(set(r) == {"id", "narrative", "set"} for r in packed)
    assert {r["set"] for r in packed} == {"golden", "tune", "demo", "hard"}
    names = {p.relative_to(tmp_path / "pack").as_posix() for p in (tmp_path / "pack").rglob("*") if p.is_file()}
    assert names == {"input.jsonl", "run_extract.py", "fieldline/__init__.py", "fieldline/schema.py", "fieldline/extract.py"}


def test_only_the_chosen_set_is_run():
    assert {r["set"] for r in run_extract.choose(ROWS, chosen="golden", ids=None, limit=None)} == {"golden"}
    assert len(run_extract.choose(ROWS, chosen="demo", ids=None, limit=4)) == 4
    assert [r["id"] for r in run_extract.choose(ROWS, chosen=None, ids="3,5", limit=None)] == ["3", "5"]


def test_report_says_why_answers_were_rejected(tmp_path, capsys):
    out = tmp_path / "o.jsonl"
    out.write_text(json.dumps({"id": "1", "raw": "no idea"}) + "\n")
    run_extract.report(ROWS, out)
    assert "1 x not JSON" in capsys.readouterr().out


def test_two_parts_cover_everything_once_with_equal_work():
    parts = [run_extract.take_part(ROWS, p) for p in ("1/2", "2/2")]
    ids = [r["id"] for part in parts for r in part]
    assert len(ids) == 50 and set(ids) == {r["id"] for r in ROWS}
    sizes = [sum(len(r["narrative"]) for r in part) for part in parts]
    assert abs(sizes[0] - sizes[1]) < 0.05 * sum(sizes)
    assert run_extract.take_part(ROWS, None) == ROWS


@pytest.mark.parametrize("bad", ["0/2", "3/2", "1", "a/b", "1/0"])
def test_a_bad_part_is_refused(bad):
    with pytest.raises(ValueError, match="part"):
        run_extract.take_part(ROWS, bad)
