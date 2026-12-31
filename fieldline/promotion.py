"""Has our small model earned the right to replace the reference model on a task?

The limits come from the design and were fixed before any test score existed. Don't loosen them to fit a result.
"""

from collections import Counter

from fieldline.evaluate import MEASURES, Item, difference, valid_output
from fieldline.schema import Check, Difference

MARGIN = -0.05  # the lower limit of (ours minus reference) must be above this
MIN_VALID = 0.99
MIN_EXAMPLES = 10
FLOORS = {"problem_codes": 0.85, "component": 0.90, "outcome": 0.95, "cause": 0.90}
MEASURE = {"problem_codes": "problem_codes", "component": "component", "outcome": "outcome", "cause": "cause_stated"}
# A task can't pass with too few examples of these, however good the average looks.
MUST_PROVE = {"outcome": ("injury", "death"), "cause": ("stated",)}

CLOSE = "Close to the reference model"
FLOOR = "Good enough by itself"
VALID = "Usable answers"
EXAMPLES = "Enough examples"
QUOTES = "Quotes support the answer"
LABELS = "Labels checked by a person"


def examples(task: str, items: list[Item]) -> Counter[str]:
    """How many labelled reports there are for each possible answer."""
    labels = [i.label for i in items]
    if task == "problem_codes":
        return Counter(code for x in labels for code in x.problem_codes)
    if task == "component":
        return Counter(x.component or "not stated" for x in labels)
    if task == "outcome":
        return Counter(x.outcome for x in labels)
    return Counter("stated" if x.cause_stated else "not stated" for x in labels)


def _enough(task: str, items: list[Item]) -> Check:
    counts = examples(task, items)
    needed = MUST_PROVE.get(task, ())
    thin = {name: counts[name] for name in {*counts, *needed} if counts[name] < MIN_EXAMPLES}
    detail = f"Every answer has at least {MIN_EXAMPLES} examples."
    if thin:
        listed = ", ".join(f"{name} ({n})" for name, n in sorted(thin.items(), key=lambda x: (-x[1], x[0])))
        detail = f"Not proven for answers with fewer than {MIN_EXAMPLES} examples: {listed}."
    return Check(name=EXAMPLES, passed=not any(name in thin for name in needed), detail=detail)


def judge(task: str, ours: list[Item], reference: list[Item]) -> tuple[Difference | None, list[Check]]:
    """Every check for one task, in the order the board shows them. A check nobody measured has `passed` None."""
    if not ours:
        raise ValueError("There are no labelled reports to judge.")
    fn, floor = MEASURES[MEASURE[task]], FLOORS[task]
    enough = _enough(task, ours)
    gap = None
    close = Check(name=CLOSE, passed=None, detail="Too few examples to compare.")
    good = Check(name=FLOOR, passed=None, detail="Too few examples to score.")
    if task != "cause" or enough.passed:  # with almost no causes, always answering "none" would score well
        interval = difference(fn, ours, reference, tail=0.05)
        gap = Difference(value=interval.value, low=interval.low)
        close = Check(
            name=CLOSE, passed=gap.low > MARGIN,
            detail=f"Could be as low as {gap.low * 100:+.1f} points. Must be above {MARGIN * 100:+.0f}.",
        )
        value = fn(ours)
        good = Check(name=FLOOR, passed=value >= floor, detail=f"Scores {value:.1%}. Needs {floor:.0%}.")
    valid = valid_output(ours)
    by_person = sum(i.label.source != "ai" for i in ours)
    return gap, [
        close,
        good,
        Check(name=VALID, passed=valid >= MIN_VALID, detail=f"{valid:.1%} usable. Needs {MIN_VALID:.0%}."),
        enough,
        Check(name=QUOTES, passed=None, detail="Only a person can judge this, and nobody has yet."),
        Check(name=LABELS, passed=by_person == len(ours), detail=f"{by_person} of {len(ours)} were."),
    ]


def ready(checks: list[Check]) -> bool:
    return bool(checks) and all(c.passed is True for c in checks)
