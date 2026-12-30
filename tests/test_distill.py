import json
from collections import Counter

import pytest

from fieldline import cli
from fieldline.dataset import DatasetRow
from fieldline.distill import build_examples, choose_reports, clean_answer, write_teacher_pack, write_train_pack
from fieldline.extract import load_hard_cases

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


OVER, UNDER = "Excess Flow or Over-Infusion", "Insufficient Flow or Under Infusion"
TEXT = (
    "THE PUMP ALARMED AND THE CASE WAS CRACKED. THE PATIENT DID NOT HAVE A PULSE. NO PATIENT HARM. "
    "UNIT TAKEN OUT OF SERVICE. FOUND DURING TESTING. THE CASE WAS DROPPED. THE BATTERY MAY BE OLD. NO ERROR WAS SHOWN. ¿OK¿"
)


def answer(**changes):
    values = {
        "problem_codes": [{"code": "Crack", "quote": "THE CASE WAS CRACKED"}],
        "component": {"value": "housing", "quote": "CASE WAS CRACKED"},
        "outcome": {"value": "no_harm", "quote": "NO PATIENT HARM"},
        "cause": {"value": "dropped", "quote": "THE CASE WAS DROPPED"},
        "summary": "The case was cracked.",
    }
    return json.dumps({**values, **changes})


def clean(raw, **report):
    return clean_answer(raw, row(1, narrative=TEXT, **report))


def test_a_good_answer_is_kept_and_tidied():
    text, reason = clean("Sure!\n" + answer(component={"value": None, "quote": None}) + "\nDone")
    assert reason == "kept"
    assert text == answer(component={"value": None, "quote": None})


def test_unusual_characters_are_copied_not_escaped():
    text, _ = clean(answer(cause={"value": "x", "quote": "¿OK¿"}))
    assert "¿OK¿" in text


@pytest.mark.parametrize("raw, report, reason", [
    ("no idea", {}, "not usable"),
    (answer(component={"value": "cassette", "quote": "CASE"}), {}, "not usable"),
    (answer(problem_codes=[{"code": "Crack", "quote": "IT WAS CRACKED"}]), {}, "quote not in the report"),
    (answer(cause={"value": "dropped", "quote": None}), {}, "answer without a quote"),
    (answer(cause={"value": "crack", "quote": "THE CASE WAS DROPPED"}), {}, "cause is only a code or part name"),
    (answer(cause={"value": "battery_power", "quote": "THE CASE WAS DROPPED"}), {}, "cause is only a code or part name"),
    (answer(cause={"value": "a crack", "quote": "THE CASE WAS CRACKED"}), {}, "cause repeats the problem"),
    (answer(cause={"value": "old", "quote": "THE BATTERY MAY BE OLD"}), {}, "cause is only suspected"),
    (answer(outcome={"value": "no_harm", "quote": "UNIT TAKEN OUT OF SERVICE"}), {}, "quote does not show the outcome"),
    (answer(outcome={"value": "no_patient_involved", "quote": "UNIT TAKEN OUT OF SERVICE"}), {}, "quote does not show the outcome"),
    (answer(), {"event_type": "death"}, "no harm, but FDA lists a death"),
    (answer(outcome={"value": "no_patient_involved", "quote": "NO PATIENT HARM"}), {}, "quote does not show the outcome"),
    (answer(outcome={"value": "no_harm", "quote": "NO ERROR WAS SHOWN"}), {}, "quote does not show the outcome"),
    (answer(cause={"value": "no_harm", "quote": "THE CASE WAS DROPPED"}), {}, "cause is only a code or part name"),
    (answer(cause={"value": "cracks", "quote": "CASE WAS CRACKED"}), {}, "cause repeats the problem"),
    (answer(outcome={"value": "not_stated", "quote": None}), {"event_type": "injury"}, "outcome missed, but FDA lists harm"),
    (answer(outcome={"value": "not_stated", "quote": None}), {"event_type": "death"}, "outcome missed, but FDA lists harm"),
    (answer(problem_codes=[{"code": OVER, "quote": "THE PUMP ALARMED"}]), {"fda_codes": [UNDER]}, "flow is the opposite of FDA's code"),
    (answer(problem_codes=[{"code": UNDER, "quote": "THE PUMP ALARMED"}]), {"fda_codes": [OVER]}, "flow is the opposite of FDA's code"),
    (answer(problem_codes=[]), {"fda_codes": ["Crack"]}, "no problem found, and the report doesn't rule one out"),
    (answer(problem_codes=[]), {}, "no problem found, and the report doesn't rule one out"),
])
def test_doubtful_answers_are_dropped(raw, report, reason):
    assert clean(raw, **report) == (None, reason)


def test_real_findings_are_not_dropped_by_mistake():
    assert clean(answer(outcome={"value": "injury", "quote": "THE PATIENT DID NOT HAVE A PULSE"}))[1] == "kept"
    assert clean(answer(outcome={"value": "no_patient_involved", "quote": "FOUND DURING TESTING"}))[1] == "kept"
    assert clean(answer(outcome={"value": "not_stated", "quote": None}))[1] == "kept"
    assert clean(answer(problem_codes=[{"code": OVER, "quote": "THE PUMP ALARMED"}]), fda_codes=[OVER, UNDER])[1] == "kept"
    fine = row(1, narrative=TEXT + " THE CUSTOMER DOES NOT ALLEGE A MALFUNCTION.")
    assert clean_answer(answer(problem_codes=[]), fine)[1] == "kept"


def good(ids):
    return [{"id": str(i), "raw": answer()} for i in ids]


def test_training_file_is_split_once_and_counts_everything():
    rows = [row(i, narrative=TEXT) for i in range(30)]
    result = build_examples(rows, [*good(range(29)), {"id": "29", "raw": "no"}], held_out=5, minimum=20)
    assert (len(result.train), len(result.held_out)) == (24, 5)
    assert not {r["id"] for r in result.train} & {r["id"] for r in result.held_out}
    assert result.reasons == {"kept": 29, "not usable": 1} and result.codes == {"Crack": 29}
    assert set(result.train[0]) == {"id", "narrative", "answer"}
    again = build_examples(rows, good(range(29))[::-1], held_out=5, minimum=20)
    assert again.held_out == result.held_out


@pytest.mark.parametrize("split", ["golden", "tune", "demo", "spare"])
def test_a_report_from_another_split_stops_the_build(split):
    rows = [row(i, narrative=TEXT) for i in range(30)] + [row(99, narrative=TEXT, split=split)]
    with pytest.raises(ValueError, match="99"):
        build_examples(rows, good([*range(29), 99]), held_out=5, minimum=20)


def test_a_copy_of_a_test_report_stops_the_build():
    rows = [row(i, narrative=TEXT) for i in range(30)] + [row(99, split="golden", copy_group=3)]
    with pytest.raises(ValueError, match="cop"):
        build_examples(rows, good(range(30)), held_out=5, minimum=20)


def test_a_hard_case_text_stops_the_build():
    case = load_hard_cases()[0]
    rows = [row(i, narrative=TEXT) for i in range(30)] + [row(99, narrative=case.narrative)]
    with pytest.raises(ValueError, match="hard case"):
        build_examples(rows, good([*range(30), 99]), held_out=5, minimum=20)


def test_repeated_or_unknown_answers_and_too_few_stop_the_build():
    rows = [row(i, narrative=TEXT) for i in range(30)]
    with pytest.raises(ValueError, match="twice"):
        build_examples(rows, good([1, 1]), held_out=1, minimum=1)
    with pytest.raises(ValueError, match="555"):
        build_examples(rows, good([555]), held_out=1, minimum=1)
    with pytest.raises(ValueError, match="Only 30"):
        build_examples(rows, good(range(30)), held_out=5, minimum=31)


def test_train_pack_has_everything_kaggle_needs(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldline.distill.MINIMUM", 20)
    monkeypatch.setattr("fieldline.distill.HELD_OUT", 5)
    rows = [row(i, narrative=TEXT) for i in range(30)] + [row(99, split="golden")]
    answers = tmp_path / "a.jsonl"
    answers.write_text("".join(json.dumps(a) + "\n" for a in good(range(30))))
    write_train_pack(rows, [answers], tmp_path / "pack")
    names = {p.relative_to(tmp_path / "pack").as_posix() for p in (tmp_path / "pack").rglob("*") if p.is_file()}
    assert names == {
        "train.py", "train.jsonl", "held_out.jsonl", "input.jsonl", "run_extract.py",
        "fieldline/__init__.py", "fieldline/schema.py", "fieldline/extract.py",
    }
