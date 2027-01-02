"""A simulated bad day: put faults into good answers and see which safety check notices.

It starts from real answers by our model that passed the automatic checks. They are treated as correct here only,
so nothing in the drill says how accurate the model is.
"""

import json
import random
from math import comb

from fieldline.dataset import DatasetRow
from fieldline.evaluate import MEASURES, Item, Paths, load_run, model_item
from fieldline.extract import parse_output
from fieldline.ingest import SEED
from fieldline.labels import Label
from fieldline.monitor import REVIEW_EVERY, REVIEW_SIZE, Monitor, is_bad
from fieldline.promotion import FLOORS
from fieldline.schema import Drill, DrillRun

class TooFewAnswers(ValueError):
    pass


START = 100  # faults begin after this many good answers
TASK = "outcome"


def _break(raw: str) -> str:
    return raw[: len(raw) // 2]


def _misquote(raw: str) -> str:
    data = json.loads(raw)
    data["outcome"]["quote"] = "THE PUMP WAS LATER FOUND TO BE WORKING PERFECTLY [INVENTED]"
    data["outcome"]["value"] = data["outcome"]["value"] if data["outcome"]["value"] != "not_stated" else "no_harm"
    return json.dumps(data)


def _wrong(raw: str) -> str:
    """Well formed, and wrong: harm is invented or hidden."""
    data = json.loads(raw)
    data["outcome"]["value"] = "no_harm" if data["outcome"]["value"] in ("injury", "death") else "injury"
    return json.dumps(data)


# id, name, what is injected, into every Nth answer
FAULTS = (
    ("healthy", "No fault", None, 0),
    ("broken", "Broken answers", _break, 4),
    ("misquoted", "Made-up quotes", _misquote, 4),
    ("wrong", "Wrong answers that look right", _wrong, 4),
    ("rarely_wrong", "Wrong answers that look right", _wrong, 10),
)


def chance_of_at_least(k: int, total: int, wrong: int, sample: int) -> float:
    """Chance that a random sample holds at least k of the wrong answers."""
    missed = sum(comb(wrong, i) * comb(total - wrong, sample - i) for i in range(k))
    return 1 - missed / comb(total, sample)


def _monitor() -> Monitor:
    return Monitor(MEASURES[TASK], FLOORS[TASK])


def _fewest_wrong_to_fail() -> int:
    """How many of the 50 reviewed answers must be wrong before the review demotes."""
    label = Label(report_id="x", problem_codes=[], component=None, outcome="no_harm", cause_stated=False)
    for k in range(REVIEW_SIZE + 1):
        items = [Item(label, n, True, outcome="injury" if n < k else "no_harm") for n in range(REVIEW_SIZE)]
        if _monitor().review(items):
            return k
    raise ValueError("A review can never fail at this floor.")


def _good_answers(paths: Paths) -> list[tuple[DatasetRow, str, Label]]:
    run = load_run(paths.runs / "trained.jsonl", [])
    rows = [r for r in map(DatasetRow.model_validate_json, paths.dataset.open()) if r.id in run]
    good = []
    for r in sorted(rows, key=lambda r: (r.date_received, r.id)):
        raw = run[r.id]["raw"]
        result = parse_output(raw, r.narrative)
        if is_bad(result):
            continue
        e = result.extraction
        good.append((r, raw, Label(
            report_id=r.id, problem_codes=[c.code for c in e.problem_codes], component=e.component.value,
            outcome=e.outcome.value, cause_stated=e.cause.value is not None, source="ai",
        )))
    if len(good) < REVIEW_EVERY:
        raise TooFewAnswers(f"The drill needs {REVIEW_EVERY} good answers from our model. There are {len(good)}.")
    return good[:REVIEW_EVERY]


def build(paths: Paths) -> Drill:
    good, needed, runs = _good_answers(paths), _fewest_wrong_to_fail(), []
    for key, name, damage, every in FAULTS:
        monitor, items = _monitor(), []
        injected = bad = 0
        caught_by = caught_at = bad_at_catch = reason = None
        for n, (row, raw, label) in enumerate(good, 1):
            if damage and n > START and (n - START) % every == 0:
                raw, injected = damage(raw), injected + 1
            result = parse_output(raw, row.narrative)
            bad += is_bad(result)
            items.append(model_item(label, raw, row.narrative, row.copy_group))
            alarm = monitor.see(result)
            if alarm and caught_by is None:
                caught_by, caught_at, bad_at_catch, reason = "alarm", n, bad, alarm
        if caught_by is None:
            reason = monitor.review(random.Random(SEED).sample(items, REVIEW_SIZE))
            if reason:
                caught_by, caught_at, bad_at_catch = "review", REVIEW_EVERY, bad
        # Faults the alarm can see never reach the review, so a chance only makes sense for the others.
        chance = chance_of_at_least(needed, REVIEW_EVERY, injected, REVIEW_SIZE) if injected and not bad else None
        runs.append(DrillRun(
            id=key, name=name, answers=REVIEW_EVERY, every=every or None, fault_starts=START + every if damage else None, injected=injected,
            seen_by_alarm=bad, caught_by=caught_by, caught_at=caught_at, bad_at_catch=bad_at_catch, reason=reason,
            catch_chance=None if chance is None else round(chance, 4),
        ))
    return Drill(sample=True, task=TASK, review_fails_at=needed, runs=runs)


def as_text(drill: Drill) -> str:
    lines = ["SIMULATED. Faults were put into good answers on purpose."]
    for r in drill.runs:
        end = f"caught by the {r.caught_by} at answer {r.caught_at}: {r.reason}" if r.caught_by else "NOT CAUGHT"
        end = end if r.injected else "no alarm, as it should be"
        rate = f" (1 in {r.every})" if r.every else ""
        lines.append(f"\n{r.name}{rate}: {r.injected} of {r.answers} answers damaged\n  {end}")
        if r.catch_chance is not None:
            lines.append(f"  The alarm saw {r.seen_by_alarm}. One review catches this {r.catch_chance:.0%} of the time")
    return "\n".join(lines)
