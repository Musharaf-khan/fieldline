import json
from collections import Counter

import pytest

from fieldline import cli
from fieldline.dataset import DatasetRow
from fieldline.distill import choose_reports, write_teacher_pack

GROUPS = ["baxter", "carefusion", "smiths", "hospira_icu", "other"]


def row(i, **changes):
    values = dict(
        id=str(i), report_number=f"R{i}", date_received="2020-01-01", manufacturer="M", brand="B",
        event_type="malfunction", narrative=f"THE PUMP STOPPED {i}", fda_codes=["Other"], maker="M",
        maker_group=GROUPS[0] if i % 10 < 6 else GROUPS[1 + i % 4], copy_group=i, copy_count=1, split="train",
    )
    return DatasetRow(**{**values, **changes})


ROWS = [
    *(row(i) for i in range(1000)),
    *(row(i, event_type="injury") for i in range(1000, 1040)),
    *(row(i, event_type="death") for i in range(1040, 1050)),
    *(row(i, fda_codes=["Crack"]) for i in range(1050, 1100)),
    *(row(i, fda_codes=["Corroded", "Other"]) for i in range(1100, 1112)),
]


def test_only_short_training_reports_are_chosen():
    bad = [row(2000 + i, split=s, event_type="death") for i, s in enumerate(["golden", "tune", "demo", "spare"])]
    long = row(3000, narrative="X" * 4001, event_type="death")
    edge = row(3001, narrative="X" * 4000, event_type="death")
    ids = {r.id for r in choose_reports([*ROWS, *bad, long, edge], 300)}
    assert not ids & {r.id for r in [*bad, long]} and "3001" in ids


def test_same_choice_every_time_whatever_the_file_order():
    first = choose_reports(ROWS, 300)
    assert len(first) == 300
    assert [r.id for r in first] == [r.id for r in choose_reports(ROWS[::-1], 300)]


def test_one_report_per_group_of_copies_and_the_serious_one_wins():
    copies = [row(4000 + i, copy_group=7777) for i in range(5)] + [row(4005, copy_group=7777, event_type="injury")]
    chosen = choose_reports([*ROWS, *copies], 300)
    assert max(Counter(r.copy_group for r in chosen).values()) == 1
    assert [r.id for r in chosen if r.copy_group == 7777] == ["4005"]


def test_every_injury_and_death_and_enough_of_each_code():
    chosen = choose_reports(ROWS, 300)
    assert sum(r.event_type in ("injury", "death") for r in chosen) == 50
    codes = Counter(c for r in chosen for c in r.fda_codes)
    assert codes["Crack"] >= 30 and codes["Corroded"] == 12  # only 12 exist


def test_the_rest_is_spread_evenly_over_makers():
    chosen = choose_reports([row(i) for i in range(1000)], 300)
    assert set(Counter(r.maker_group for r in chosen).values()) == {60}


def test_too_few_reports_is_an_error():
    with pytest.raises(ValueError, match="1112"):
        choose_reports(ROWS, 4000)


def test_pack_holds_report_text_only(tmp_path):
    out = tmp_path / "teacher"
    assert write_teacher_pack(ROWS, out, 300) == 300
    packed = [json.loads(line) for line in (out / "input.jsonl").read_text().splitlines()]
    assert len(packed) == 300 and all(set(r) == {"id", "narrative", "set"} and r["set"] == "train" for r in packed)
    names = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert names == {"input.jsonl", "run_extract.py", "fieldline/__init__.py", "fieldline/schema.py", "fieldline/extract.py"}


def test_teacher_pack_command(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "dataset.jsonl").write_text("".join(row(i).model_dump_json() + "\n" for i in range(4100)))
    assert cli.main(["teacher-pack", "--data", str(data), "--out", str(tmp_path / "teacher")]) == 0
    assert "Packed 4000 reports" in capsys.readouterr().out and (tmp_path / "teacher.zip").exists()
