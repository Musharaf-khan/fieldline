import json

import pytest
from test_evaluate import answer, label, row, write

from fieldline import drill, schema
from fieldline import evaluate as ev
from fieldline import monitor as m
from fieldline.cli import main
from fieldline.extract import PROMPT_VERSION, parse_output

TEXT = "THE CASE WAS CRACKED. NO ONE WAS HARMED"
GOOD = parse_output(answer(quote="CRACKED"), TEXT)
BROKEN = parse_output("{", TEXT)
MISQUOTED = parse_output(answer(quote="THE CASE MELTED"), TEXT)


def outcome(items):
    return ev.accuracy(items, "outcome")


def watch():
    return m.Monitor(outcome, 0.95)


def reviewed(wrong, n=50):
    return [ev.model_item(label(i), answer(outcome="injury" if i < wrong else "no_harm"), TEXT, i) for i in range(n)]


def test_limits_are_the_ones_in_the_design():
    assert (m.WINDOW, m.MAX_BAD, m.REVIEW_EVERY, m.REVIEW_SIZE) == (100, 5, 500, 50)


@pytest.mark.parametrize("bad", [BROKEN, MISQUOTED])
def test_sixth_bad_output_demotes_not_fifth(bad):
    monitor = watch()
    assert [monitor.see(bad) for _ in range(5)] == [None] * 5
    assert "6 of the latest 6" in monitor.see(bad)


def test_old_outputs_leave_the_window():
    monitor = watch()
    for _ in range(5):
        monitor.see(BROKEN)
    for _ in range(95):
        assert monitor.see(GOOD) is None
    assert monitor.see(BROKEN) is None, "the first bad output is now more than 100 ago"
    early = watch()
    for x in [BROKEN] * 5 + [GOOD] * 94:
        early.see(x)
    assert "6 of the latest 100" in early.see(BROKEN)


def test_healthy_output_never_demotes():
    monitor = watch()
    assert not any(monitor.see(GOOD) for _ in range(600))
    assert monitor.review(reviewed(0)) is None


def test_well_formed_wrong_answers_pass_the_alarm_but_fail_review():
    monitor = watch()
    wrong = parse_output(answer(outcome="death", quote="CRACKED"), TEXT)
    assert not any(monitor.see(wrong) for _ in range(200))
    assert "review" in monitor.review(reviewed(15))


def test_review_needs_its_full_size():
    with pytest.raises(ValueError, match="50"):
        watch().review(reviewed(0, n=49))


def test_critical_failure_demotes_at_once():
    assert "wrong device" in watch().confirm_critical("wrong device blamed")
    with pytest.raises(ValueError, match="invented outcome"):
        watch().confirm_critical("typo")


def test_worst_stretch():
    assert m.worst_stretch([GOOD] * 50 + [BROKEN] * 4 + [GOOD] * 99 + [MISQUOTED] * 3) == 4
    assert m.worst_stretch([]) == 0


def test_catch_chance_by_hand():
    """3 wrong in 5, review 2, caught if at least 1 is wrong: 1 - C(2,2)/C(5,2)."""
    assert drill.chance_of_at_least(1, total=5, wrong=3, sample=2) == pytest.approx(0.9)
    assert drill.chance_of_at_least(1, total=5, wrong=0, sample=2) == 0


@pytest.fixture
def project(tmp_path):
    paths = ev.Paths(tmp_path)
    rows = [row(i, "demo", f"THE CASE WAS CRACKED ON UNIT {i}") for i in range(520)]
    write(paths.dataset, [r.model_dump_json() for r in rows])
    lines = [{"id": str(i), "model": "trained", "revision": "t", "prompt_version": PROMPT_VERSION, "latency_ms": 1,
              "raw": "broken {" if i < 10 else answer(quote="CRACKED")} for i in range(520)]
    write(paths.runs / "trained.jsonl", [json.dumps(x) for x in lines])
    return paths


def runs(paths):
    return {r.id: r for r in drill.build(paths).runs}


def test_drill_shows_what_catches_each_fault(project):
    got = runs(project)
    assert list(got) == ["healthy", "broken", "misquoted", "wrong", "rarely_wrong"]
    assert got["healthy"].caught_by is None and got["healthy"].injected == 0
    for name in ("broken", "misquoted"):
        assert got[name].caught_by == "alarm"
        assert got[name].bad_at_catch == 6 and drill.START < got[name].caught_at < 500
    assert got["wrong"].caught_by == "review" and got["wrong"].caught_at == 500
    assert got["wrong"].catch_chance > 0.9 > got["rarely_wrong"].catch_chance
    assert got["rarely_wrong"].injected < got["wrong"].injected


def test_drill_is_repeatable_and_marked_simulated(project, monkeypatch):
    assert drill.build(project) == drill.build(project)
    monkeypatch.chdir(project.root)
    (project.root / "results").mkdir()
    assert main(["drill"]) == 0
    saved = schema.Drill.model_validate_json(project.drill.read_text())
    assert saved.sample is True and saved == drill.build(project)


def test_drill_needs_enough_clean_answers(project):
    lines = (project.runs / "trained.jsonl").read_text().splitlines()
    write(project.runs / "trained.jsonl", lines[:400])
    with pytest.raises(ValueError, match="500"):
        drill.build(project)
