import json
import shutil

import pytest
from test_evaluate import TEXTS, answer, row, train_rows, write
from test_evaluate import label as plain_label

from fieldline import evaluate as ev
from fieldline import promotion as p
from fieldline import schema as s
from fieldline.cli import main
from fieldline.extract import PROMPT_VERSION, load_hard_cases
from fieldline.labels import Label

OUTCOMES = ("no_harm", "injury", "death", "no_patient_involved")


def label(i, **changes):
    base = {"report_id": str(i), "problem_codes": ["Crack"], "component": "housing", "outcome": OUTCOMES[i % 4],
            "cause_stated": i % 2 == 0, "source": "hand"}
    return Label(**base | changes)


def right(lab, **changes):
    """What a system would answer if it got this report right."""
    base = {"group": int(lab.report_id), "valid": True, "codes": frozenset(lab.problem_codes), "component": lab.component,
            "outcome": lab.outcome, "cause_stated": lab.cause_stated, "quotes_total": 1, "quotes_found": 1}
    return ev.Item(lab, **base | changes)


def perfect(n=100, **changes):
    return [right(label(i, **changes)) for i in range(n)]


def wrong(items, count, **changes):
    """The first `count` reports, about evenly spread over outcomes, answered wrongly."""
    return [right(x.label, **changes) if i < count else x for i, x in enumerate(items)]


def check(checks, name):
    return next(c for c in checks if c.name == name)


def judged(task, ours, reference=None):
    gap, checks = p.judge(task, ours, reference or ours)
    return gap, {c.name: c.passed for c in checks}


def test_rules_are_the_ones_fixed_before_scoring():
    assert p.FLOORS == {"problem_codes": 0.85, "component": 0.90, "outcome": 0.95, "cause": 0.90}
    assert (p.MARGIN, p.MIN_VALID, p.MIN_EXAMPLES) == (-0.05, 0.99, 10)


@pytest.mark.parametrize("task", ["problem_codes", "component", "outcome", "cause"])
def test_a_perfect_model_passes_everything_that_was_measured(task):
    gap, passed = judged(task, perfect())
    assert (gap.value, gap.low) == (0, 0)
    assert passed.pop(p.QUOTES) is None
    assert set(passed.values()) == {True}


def test_every_check_must_pass():
    good = s.Check(name="a", passed=True, detail="")
    assert p.ready([good, good])
    assert not p.ready([good, s.Check(name="b", passed=False, detail="")])
    assert not p.ready([])


def test_unmeasured_check_blocks():
    good = s.Check(name="a", passed=True, detail="")
    assert not p.ready([good, s.Check(name="b", passed=None, detail="")])
    assert not p.ready(p.judge("outcome", perfect(), perfect())[1])


def test_ai_labels_block():
    items = perfect()
    items[7] = right(label(7, source="ai"))
    checks = p.judge("outcome", items, items)[1]
    assert check(checks, p.LABELS).passed is False and "99 of 100" in check(checks, p.LABELS).detail
    checked = [right(label(i, source="checked")) for i in range(100)]
    assert judged("outcome", checked)[1][p.LABELS] is True


def test_floor_passes_when_exactly_met_and_not_one_report_lower():
    assert judged("outcome", wrong(perfect(), 5, outcome="not_stated"))[1][p.FLOOR] is True
    assert judged("outcome", wrong(perfect(), 6, outcome="not_stated"))[1][p.FLOOR] is False


def test_valid_rate_passes_at_exactly_99():
    assert judged("component", wrong(perfect(), 1, valid=False))[1][p.VALID] is True
    assert judged("component", wrong(perfect(), 2, valid=False))[1][p.VALID] is False


@pytest.mark.parametrize("low,passed", [(-0.05, False), (-0.0499, True), (0.01, True), (-0.2, False)])
def test_gap_must_be_strictly_above_the_margin(monkeypatch, low, passed):
    monkeypatch.setattr(p, "difference", lambda *a, **k: s.Interval(value=0.02, low=low, high=0.1))
    assert judged("outcome", perfect())[1][p.CLOSE] is passed


def test_the_gap_uses_a_one_sided_95_percent_limit():
    ours, reference = wrong(perfect(), 10, outcome="not_stated"), wrong(perfect(), 4, outcome="not_stated")
    fn = ev.MEASURES["outcome"]
    gap = p.judge("outcome", ours, reference)[0]
    assert gap.low == ev.difference(fn, ours, reference, tail=0.05).low
    assert gap.low > ev.difference(fn, ours, reference).low


def test_a_good_score_far_below_the_reference_fails_the_gap():
    ours = wrong(perfect(), 5, outcome="not_stated")
    passed = judged("outcome", ours, perfect())[1]
    assert passed[p.FLOOR] is True and passed[p.CLOSE] is False


def test_five_stated_causes_is_not_enough():
    items = [right(label(i, cause_stated=i < 5)) for i in range(100)]
    gap, checks = p.judge("cause", items, items)
    assert gap is None
    assert check(checks, p.EXAMPLES).passed is False and "5" in check(checks, p.EXAMPLES).detail
    assert check(checks, p.CLOSE).passed is None and check(checks, p.FLOOR).passed is None
    ten = [right(label(i, cause_stated=i < 10)) for i in range(100)]
    assert judged("cause", ten)[1][p.EXAMPLES] is True


def test_outcome_needs_enough_injuries_and_deaths():
    """Harm is where a wrong answer matters most, so a good average can't hide too few examples of it."""
    items = [right(label(i, outcome="death" if i < 9 else "injury" if i < 30 else "no_harm")) for i in range(100)]
    gap, checks = p.judge("outcome", items, items)
    assert gap is not None and check(checks, p.EXAMPLES).passed is False
    assert "death (9)" in check(checks, p.EXAMPLES).detail and "injury" not in check(checks, p.EXAMPLES).detail


def test_rare_codes_are_named_but_do_not_block():
    items = [right(label(i, problem_codes=["Crack"] if i else ["Break"])) for i in range(100)]
    found = check(p.judge("problem_codes", items, items)[1], p.EXAMPLES)
    assert found.passed is True and "Break (1)" in found.detail and "Crack" not in found.detail


def test_near_copies_count_once():
    """Ten copies of one mistake are one piece of evidence, so the limit must be less certain."""
    ours = wrong(perfect(), 10, outcome="not_stated")
    apart = p.judge("outcome", ours, perfect())[0]
    for i, x in enumerate(ours):
        x.group = i // 10
    copies = p.judge("outcome", ours, perfect())[0]
    assert copies.value == apart.value and copies.low < apart.low


def test_default_interval_is_unchanged():
    data = wrong(perfect(60), 20, outcome="not_stated")
    fn = ev.MEASURES["outcome"]
    assert ev.bootstrap(fn, data) == ev.bootstrap(fn, data, tail=0.025)
    wide, narrow = ev.bootstrap(fn, data), ev.bootstrap(fn, data, tail=0.05)
    assert wide.value == narrow.value and wide.low < narrow.low and wide.high > narrow.high


def test_no_reports_is_an_error_not_a_pass():
    with pytest.raises(ValueError, match="no labelled reports"):
        p.judge("outcome", [], [])


def test_sample_board_shows_every_kind_of_check():
    board = s.Board.model_validate(json.loads((ev.Path(__file__).parent.parent / "sample-data" / "board.json").read_text()))
    assert board.sample and {c.passed for t in board.tasks for c in t.checks} == {True, False, None}
    names = [p.CLOSE, p.FLOOR, p.VALID, p.EXAMPLES, p.QUOTES, p.LABELS]
    assert all([c.name for c in t.checks] == names for t in board.tasks)
    assert all(p.ready(t.checks) for t in board.tasks if t.status == "promoted")


# The commands


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    """100 labelled reports. The file order differs from the labelling order, as it does in the real data."""
    paths = ev.Paths(tmp_path_factory.mktemp("scored"))
    golden = [row(i, "golden", TEXTS["Crack"], rank=199 - i) for i in range(200)]
    tune = [row(i, "tune", TEXTS["Crack"], rank=i) for i in range(200, 250)]
    write(paths.dataset, [r.model_dump_json() for r in golden + tune + train_rows()])
    outcomes = {i: "death" if i % 5 == 0 else "injury" if i % 5 == 1 else "no_harm" for i in range(200)}
    write(paths.labels, [plain_label(i, outcome=outcomes[i], cause=i % 2 == 0).model_dump_json() for i in range(100, 200)])
    ids = [str(i) for i in range(250)] + [c.id for c in load_hard_cases()]
    for key in ("small", "reference", "trained"):
        lines = []
        for i in ids:
            n = int(i) if i.isdigit() else 0
            miss = key == "small" and n % 3 == 0 or key == "trained" and n in (110, 160)
            raw = answer(outcome="not_stated" if miss else outcomes.get(n, "no_harm"), cause="worn" if n % 2 == 0 else None)
            lines.append(json.dumps({"id": i, "model": key, "revision": f"{key}-1", "prompt_version": PROMPT_VERSION,
                                     "raw": raw, "latency_ms": 5}))
        write(paths.runs / f"{key}.jsonl", lines)
    ev.evaluate(paths)
    return paths


@pytest.fixture
def project(scored, tmp_path):
    """Scoring is slow, so it is done once and copied."""
    shutil.copytree(scored.root, tmp_path / "project")
    return ev.Paths(tmp_path / "project")


@pytest.fixture
def quotes_reviewed(monkeypatch):
    """As if a person had also judged the quotes. Nothing in the real project can do this yet."""
    real = p.judge

    def judge(*args):
        gap, checks = real(*args)
        return gap, [c.model_copy(update={"passed": True}) if c.name == p.QUOTES else c for c in checks]

    monkeypatch.setattr(p, "judge", judge)


def task(board, name):
    return next(t for t in board.tasks if t.id == name)


def change_run(paths, key, **changes):
    file = paths.runs / f"{key}.jsonl"
    write(file, [json.dumps(json.loads(x) | changes) for x in file.read_text().splitlines()])
    ev.evaluate(paths)


def test_board_uses_the_scoring_order(project):
    ours, reference, _ = p.scored_items(project)
    assert [x.label.report_id for x in ours] == [str(i) for i in range(100, 200)]
    saved = json.loads(project.details.read_text())["differences"]["trained_minus_reference"]
    for name, fn in ev.MEASURES.items():
        gap = ev.difference(fn, ours, reference)
        assert (gap.model_dump() if gap else None) == saved[name]


def test_board_has_every_task_and_starts_in_shadowing(project):
    board = p.build(project)
    assert [t.id for t in board.tasks] == list(p.FLOORS) and not board.sample
    assert {t.status for t in board.tasks} == {"shadowing"} and all(t.history == [] for t in board.tasks)
    assert board.labels.by_hand == 100
    one = task(board, "outcome")
    assert (one.golden_count, one.valid_rate, one.required_low) == (100, 1, -0.05)
    assert (one.candidate, one.reference) == ("trained", "reference")


@pytest.mark.parametrize("change", ["labels", "answers", "no scores"])
def test_board_stops_if_labels_changed(project, change):
    if change == "labels":
        with project.labels.open("a") as f:
            f.write(plain_label(5).model_dump_json() + "\n")
    elif change == "answers":
        write(project.runs / "trained.jsonl", (project.runs / "trained.jsonl").read_text().splitlines()[:-1])
    else:
        project.details.unlink()
    with pytest.raises((ValueError, OSError), match="fieldline evaluate"):
        p.build(project)


def test_board_needs_a_trained_model(project):
    (project.runs / "trained.jsonl").unlink()
    ev.evaluate(project)
    with pytest.raises(ValueError, match="trained model"):
        p.build(project)


def test_board_keeps_ai_labels_as_ai_labels(project):
    lines = [json.loads(x) for x in project.labels.read_text().splitlines()]
    project.labels.unlink()
    keep = ("report_id", "problem_codes", "component", "outcome", "cause_stated")
    write(project.labels.with_name("drafts.jsonl"), [json.dumps({k: x[k] for k in keep}) for x in lines])
    ev.evaluate(project, ai_labels=True)
    board = p.build(project)
    assert board.labels.ai_only == 100
    assert all(check(t.checks, p.LABELS).passed is False for t in board.tasks)


def test_promote_refuses_and_lists_failed_checks(project, monkeypatch, capsys):
    monkeypatch.chdir(project.root)
    assert main(["promote", "outcome", "--by", "Sam"]) == 1
    said = capsys.readouterr()
    assert p.QUOTES in said.err + said.out and p.VALID not in said.err + said.out
    assert not project.decisions.exists()


@pytest.mark.parametrize("name", ["", "   "])
def test_promote_needs_a_name(project, quotes_reviewed, name):
    with pytest.raises(ValueError, match="name"):
        p.promote(project, "outcome", name)
    assert not project.decisions.exists()


def test_promote_records_who_and_when(project, quotes_reviewed):
    p.promote(project, "outcome", " Sam ")
    saved = json.loads(project.decisions.read_text())
    assert saved["by"] == "Sam" and saved["task"] == "outcome" and saved["model"] == "trained-1" and saved["at"]
    board = p.build(project)
    assert task(board, "outcome").status == "promoted" and task(board, "component").status == "shadowing"
    (change,) = task(board, "outcome").history
    assert (change.from_, change.to) == ("shadowing", "promoted") and "Sam" in change.reason
    with pytest.raises(ValueError, match="already"):
        p.promote(project, "outcome", "Sam")
    assert len(project.decisions.read_text().splitlines()) == 1


def test_new_model_goes_back_to_shadowing(project, quotes_reviewed):
    p.promote(project, "outcome", "Sam")
    change_run(project, "trained", revision="trained-2")
    one = task(p.build(project), "outcome")
    assert one.status == "shadowing"
    assert [h.to for h in one.history] == ["promoted", "shadowing"] and "new model" in one.history[-1].reason
    p.promote(project, "outcome", "Sam")
    assert task(p.build(project), "outcome").status == "promoted"


def test_a_promoted_task_that_stops_passing_is_demoted(project, quotes_reviewed):
    p.promote(project, "outcome", "Sam")
    change_run(project, "trained", raw=answer(outcome="not_stated"))
    one = task(p.build(project), "outcome")
    assert one.status == "demoted" and p.FLOOR in one.history[-1].reason
    with pytest.raises(ValueError, match=p.FLOOR):
        p.promote(project, "outcome", "Sam")


def test_the_board_command_writes_the_file(project, monkeypatch, capsys):
    monkeypatch.chdir(project.root)
    assert main(["board"]) == 0
    first = project.board.read_text()
    assert s.Board.model_validate_json(first) == p.build(project)
    assert "0 of 4" in capsys.readouterr().out
    assert main(["board"]) == 0 and project.board.read_text() == first


def test_board_warns_when_normal_answers_would_trip_the_alarm(project):
    assert p.build(project).warning is None
    lines = [json.loads(x) for x in (project.runs / "trained.jsonl").read_text().splitlines()]
    for x in lines[100:107]:  # next to each other when sorted by date, then id
        x["raw"] = "broken {"
    write(project.runs / "trained.jsonl", [json.dumps(x) for x in lines])
    ev.evaluate(project)
    assert "gave 7 that were unusable" in p.build(project).warning
