import json

import pytest

from fieldline import evaluate as ev
from fieldline import schema as s
from fieldline.baseline import train_baseline
from fieldline.dataset import DatasetRow
from fieldline.extract import PROMPT_VERSION, load_hard_cases
from fieldline.labels import Label


def label(i, codes=("Crack",), component="housing", outcome="no_harm", cause=False, **kw):
    return Label(report_id=str(i), problem_codes=list(codes), component=component, outcome=outcome, cause_stated=cause, **kw)


def answer(codes=("Crack",), component="housing", outcome="no_harm", cause=None, quote=None):
    return json.dumps({
        "problem_codes": [{"code": c, "quote": quote} for c in codes],
        "component": {"value": component, "quote": None}, "outcome": {"value": outcome, "quote": None},
        "cause": {"value": cause, "quote": None}, "summary": "s",
    })


def items(*pairs):
    """pairs of (label, raw answer)"""
    return [ev.model_item(lab, raw, "THE CASE WAS CRACKED AND LEAKING", group=i) for i, (lab, raw) in enumerate(pairs)]


def test_f1_by_hand():
    assert ev.micro_f1(items((label(1, ["Crack"]), answer(["Crack", "Break"])))) == pytest.approx(2 / 3)


def test_f1_without_other():
    data = items((label(1, ["Other"]), answer(["Other"])), (label(2, ["Crack"]), answer(["Other"])))
    assert ev.micro_f1(data) == pytest.approx(0.5)
    assert ev.micro_f1(data, skip_other=True) == 0


def test_macro_f1_averages_codes_that_have_examples():
    data = items((label(1, ["Crack"]), answer(["Crack"])), (label(2, ["Break"]), answer(["Corroded"])))
    assert ev.macro_f1(data) == pytest.approx(0.5)


def test_an_unusable_answer_is_wrong_everywhere():
    data = items((label(1), "garbage"), (label(2, [], None, "not_stated"), "garbage"))
    scores = ev.score(data)
    for name in ("problem_codes", "component", "outcome", "cause_stated", "valid_output"):
        assert getattr(scores, name).value == 0, name
    assert ev.micro_f1(data[1:]) == 0


def test_perfect_answers_score_one_with_no_spread():
    scores = ev.score(items(*[(label(i), answer(quote="CRACKED")) for i in range(20)]))
    for name in s.Scores.model_fields:
        assert getattr(scores, name) == s.Interval(value=1, low=1, high=1)


def test_quote_score_counts_offered_quotes():
    data = items((label(1), answer(["Crack", "Break"], quote="CRACKED")), (label(2), answer(quote="cracked")))
    assert ev.quote_exact(data) == pytest.approx(2 / 3)
    assert ev.quote_exact(items((label(1), answer()))) is None


def test_intervals_are_repeatable_and_contain_the_value():
    data = items(*[(label(i), answer(outcome="no_harm" if i % 3 else "injury")) for i in range(60)])
    a, b = (ev.bootstrap(lambda x: ev.accuracy(x, "outcome"), data) for _ in range(2))
    assert a == b and a.low < a.value < a.high


def test_bootstrap_resamples_whole_copy_groups():
    good, bad = (label(1), answer()), (label(2), answer(outcome="death"))
    rows = items(*[good] * 30, *[bad] * 30)
    for i, r in enumerate(rows):
        r.group = i // 30
    interval = ev.bootstrap(lambda x: ev.accuracy(x, "outcome"), rows)
    assert (interval.low, interval.high) == (0, 1)


def test_outcome_recall_has_counts():
    data = items((label(1, outcome="injury"), answer(outcome="injury")), (label(2, outcome="injury"), answer()))
    assert ev.outcome_recall(data)["injury"] == {"recall": 0.5, "examples": 2}


def row(i, split, text, codes=("Crack",), rank=None):
    return DatasetRow(
        id=str(i), report_number="R", date_received="2020-01-01", manufacturer="M", brand="B", event_type="injury",
        narrative=text, fda_codes=list(codes), maker="M", maker_group="other", copy_group=i, copy_count=1,
        split=split, label_rank=rank,
    )


TEXTS = {"Crack": "THE CASE WAS CRACKED ON THE LEFT SIDE", "Battery Problem": "THE BATTERY WOULD NOT CHARGE OVERNIGHT"}


def train_rows(n=60):
    return [row(10_000 + i, "train", f"{TEXTS[c]} UNIT {i}", [c]) for i in range(n) for c in TEXTS]


def test_baseline_learns_and_only_predicts_codes():
    tune = [(TEXTS[c], [c]) for c in TEXTS] * 5
    model = train_baseline(train_rows(), tune)
    assert model.predict("CASE CRACKED") == ["Crack"]
    assert model.predict("BATTERY WOULD NOT CHARGE") == ["Battery Problem"]
    scores = ev.score([ev.baseline_item(label(1), model.predict("CASE CRACKED"), group=1)])
    assert scores.problem_codes.value == 1
    assert [scores.component, scores.outcome, scores.cause_stated, scores.quote_exact, scores.valid_output] == [None] * 5


@pytest.fixture
def project(tmp_path):
    golden = [row(i, "golden", TEXTS["Crack"], rank=i) for i in range(200)]
    tune = [row(i, "tune", TEXTS["Battery Problem"], ["Battery Problem"], rank=i) for i in range(200, 250)]
    p = ev.Paths(tmp_path)
    write(p.dataset, [r.model_dump_json() for r in golden + tune + train_rows()])
    write(p.labels, [label(i).model_dump_json() for i in range(100)]
          + [label(i, ["Battery Problem"]).model_dump_json() for i in range(200, 230)])
    for key in ("small", "reference"):
        write_run(p, key)
    return p


def write(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(x + "\n" for x in lines))


def write_run(p, key, ids=None, **changes):
    ids = ids or [str(i) for i in range(250)] + [c.id for c in load_hard_cases()]
    base = {"model": key, "revision": "r", "prompt_version": PROMPT_VERSION, "raw": answer(), "latency_ms": 5}
    write(p.runs / f"{key}.jsonl", [json.dumps({"id": i, **base, **changes}) for i in ids])


def test_full_run_writes_valid_results(project):
    metrics = ev.evaluate(project)
    assert s.Metrics.model_validate_json(project.metrics.read_text()) == metrics
    assert (metrics.golden_count, metrics.sample) == (100, False)
    assert [x.kind for x in metrics.systems] == ["baseline", "small", "reference"]
    details = json.loads(project.details.read_text())
    small = details["systems"]["small"]
    assert {"macro_f1", "micro_f1_without_other", "outcome_recall", "hard_cases_passed", "model", "revision"} <= set(small)
    assert details["examples_per_code"]["Crack"] == 100
    assert details["always_most_common_code"] == {"code": "Battery Problem", "micro_f1": 0.0}
    ev.evaluate(project)
    assert len(project.attempts.read_text().splitlines()) == 2


def test_cut_off_uses_hand_labels_only_when_there_are_enough(project):
    ev.evaluate(project)
    assert json.loads(project.details.read_text())["systems"]["tfidf"]["threshold_chosen_on"] == "hand labels"
    write(project.labels, [label(i).model_dump_json() for i in range(100)])
    ev.evaluate(project)
    assert json.loads(project.details.read_text())["systems"]["tfidf"]["threshold_chosen_on"] == "FDA codes"


def test_skipped_reports_are_left_out_and_counted(project):
    with project.labels.open("a") as f:
        f.write(label(0, [], None, "not_stated", skipped_reason="unreadable").model_dump_json() + "\n")
    assert ev.evaluate(project).golden_count == 99
    assert json.loads(project.details.read_text())["skipped"] == 1


def test_no_test_scores_until_the_first_100_are_done(project):
    write(project.labels, [label(i).model_dump_json() for i in range(99)])
    with pytest.raises(ValueError, match="99 of 100"):
        ev.evaluate(project)
    assert not project.metrics.exists() and not project.attempts.exists()


def test_practice_scores_are_shown_but_never_saved(project):
    metrics = ev.evaluate(project, group="tune")
    assert metrics.golden_count == 30
    assert not project.metrics.exists() and not project.attempts.exists()


@pytest.mark.parametrize("change,message", [
    (lambda p: write_run(p, "small", ids=["1", "2"]), "128 labelled reports"),
    (lambda p: write_run(p, "small", prompt_version="0"), "prompt version"),
    (lambda p: (p.runs / "reference.jsonl").unlink(), "reference.jsonl"),
])
def test_bad_model_files_stop_the_run(project, change, message):
    change(project)
    with pytest.raises((ValueError, OSError), match=message):
        ev.evaluate(project)
    assert not project.metrics.exists()


def test_a_test_report_found_in_training_stops_the_run(project):
    with project.dataset.open("a") as f:
        f.write(row(5, "train", "COPY").model_dump_json() + "\n")
    with pytest.raises(ValueError, match="training"):
        ev.evaluate(project)


def test_hard_case_rules():
    case = next(c for c in load_hard_cases() if c.id == "hard-29")
    good = answer(["Failure to Calibrate"], None, quote="THE PUMP COULD NOT BE CALIBRATED")
    assert ev.passes(case, good)
    assert not ev.passes(case, answer(["Failure to Calibrate", "Crack"], None))
    assert not ev.passes(case, answer(["Failure to Calibrate"], None, outcome="injury"))
    assert not ev.passes(case, answer(["Failure to Calibrate"], None, quote="THE PATIENT WAS INJURED"))
    assert ev.passes(case, answer(["Failure to Calibrate"], None, quote="IT IS NOT TRUE THAT THE PATIENT WAS INJURED"))
    assert not ev.passes(case, "garbage")


def test_results_say_how_the_labels_were_made(project):
    with project.labels.open("a") as f:
        for i in (0, 1, 2):
            f.write(label(i, source="checked").model_dump_json() + "\n")
    drafts = [("0", ["Crack"]), ("1", ["Crack"]), ("2", ["Break"])]
    write(project.labels.with_name("drafts.jsonl"), [
        json.dumps({"report_id": i, "problem_codes": c, "component": "housing", "outcome": "no_harm", "cause_stated": False})
        for i, c in drafts])
    ev.evaluate(project)
    d = json.loads(project.details.read_text())
    assert d["labels"] == {"by_hand": 97, "checked": 3, "ai_only": 0} and d["drafts_changed"] == 1


def draft_all(project, n=100):
    write(project.labels.with_name("drafts.jsonl"), [
        json.dumps({"report_id": str(i), "problem_codes": ["Crack"], "component": "housing", "outcome": "no_harm",
                    "cause_stated": False}) for i in range(n)])


def test_ai_labels_are_used_only_when_asked_and_are_counted(project):
    draft_all(project)
    write(project.labels, [label(0).model_dump_json(), label(1, source="checked").model_dump_json()])
    with pytest.raises(ValueError, match="2 of 100"):
        ev.evaluate(project)
    metrics = ev.evaluate(project, ai_labels=True)
    assert metrics.golden_count == 100
    assert metrics.labels.model_dump() == {"by_hand": 1, "checked": 1, "ai_only": 98}


def test_ai_labels_work_with_no_label_file_but_never_with_missing_drafts(project):
    project.labels.unlink()
    draft_all(project, 99)
    with pytest.raises(ValueError, match="99 of 100"):
        ev.evaluate(project, ai_labels=True)
    draft_all(project)
    assert ev.evaluate(project, ai_labels=True).labels.ai_only == 100


def test_changed_drafts_make_old_scores_out_of_date(project):
    draft_all(project)
    before = ev.fingerprint(project)
    draft_all(project, 99)
    assert ev.fingerprint(project) != before


def test_trained_model_is_scored_when_its_answers_exist(project):
    write_run(project, "small", raw=answer(outcome="injury"))
    before = ev.fingerprint(project)
    ev.evaluate(project)
    assert "differences" not in json.loads(project.details.read_text())
    write_run(project, "trained")
    assert ev.fingerprint(project) != before
    metrics = ev.evaluate(project)
    assert [x.kind for x in metrics.systems] == ["baseline", "small", "trained", "reference"]
    assert [x.name for x in metrics.systems][2] == "Small model, after training (trained)"
    details = json.loads(project.details.read_text())
    assert details["systems"]["trained"]["hard_cases_total"] == 30
    gain = details["differences"]["trained_minus_small"]
    assert gain["outcome"] == {"value": 1, "low": 1, "high": 1} and gain["component"]["value"] == 0
    assert details["differences"]["trained_minus_reference"]["outcome"]["value"] == 0


def test_a_bad_trained_file_stops_the_run(project):
    write_run(project, "trained", ids=["1"])
    with pytest.raises(ValueError, match="trained.jsonl"):
        ev.evaluate(project)
    assert not project.metrics.exists()


def test_paired_difference_is_steadier_than_two_separate_ranges():
    """Both models fail on the same hard reports, so the gap is clearer than either score."""
    labels = [label(i) for i in range(60)]
    wrong = answer(outcome="death")
    a = items(*[(x, wrong if i % 2 else answer()) for i, x in enumerate(labels)])
    b = items(*[(x, wrong if i % 2 or i < 12 else answer()) for i, x in enumerate(labels)])
    gap = ev.difference(lambda x: ev.accuracy(x, "outcome"), a, b)
    assert gap.value == pytest.approx(0.1) and gap.low > 0
    single = ev.bootstrap(lambda x: ev.accuracy(x, "outcome"), a)
    assert gap.high - gap.low < single.high - single.low
    with pytest.raises(ValueError, match="same reports"):
        ev.difference(lambda x: ev.accuracy(x, "outcome"), a, b[1:])


def test_cause_counts_show_when_no_cause_is_the_easy_answer():
    data = items(
        (label(1, cause=True), answer(cause="worn")), (label(2, cause=True), answer()),
        (label(3), answer(cause="guess")), (label(4), answer()), (label(5), "garbage"),
    )
    assert ev.cause_counts(data) == {"stated": 2, "found": 1, "invented": 1, "always_no_cause": 0.6}
