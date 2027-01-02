"""Has our small model earned the right to replace the reference model on a task?

The limits come from the design and were fixed before any test score existed. Don't loosen them to fit a result.
"""

import json
from collections import Counter
from datetime import UTC, datetime

from fieldline.dataset import DatasetRow
from fieldline.evaluate import (
    MEASURES,
    Item,
    Paths,
    difference,
    labelled,
    load_run,
    model_item,
    saved_metrics,
    valid_output,
)
from fieldline.extract import parse_output
from fieldline.monitor import MAX_BAD, WINDOW, worst_stretch
from fieldline.schema import Board, BoardTask, Check, Difference, StatusChange

MARGIN = -0.05  # the lower limit of (ours minus reference) must be above this
MIN_VALID = 0.99
MIN_EXAMPLES = 10
FLOORS = {"problem_codes": 0.85, "component": 0.90, "outcome": 0.95, "cause": 0.90}
NAMES = {"problem_codes": "Problem codes", "component": "Component", "outcome": "Patient outcome", "cause": "Cause"}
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
        return Counter((x.component or "not stated").replace("_", " ") for x in labels)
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


def scored_items(paths: Paths) -> tuple[list[Item], list[Item], dict[str, dict]]:
    """Our answers and the reference's on exactly the reports behind the saved scores."""
    metrics = saved_metrics(paths)
    if not (paths.runs / "trained.jsonl").exists():
        raise ValueError("There are no answers from our trained model yet, so there is nothing to judge.")
    data = labelled(paths, ai_labels=bool(metrics.labels and metrics.labels.ai_only))
    about, items = {}, {}
    for key in ("trained", "reference"):
        run = load_run(paths.runs / f"{key}.jsonl", [x.report_id for x in data.used])
        about[key] = next(iter(run.values()))
        items[key] = [
            model_item(x, run[x.report_id]["raw"], data.chosen[x.report_id].narrative, data.chosen[x.report_id].copy_group)
            for x in data.used
        ]
    return items["trained"], items["reference"], about


def _decisions(paths: Paths) -> list[dict]:
    return [json.loads(x) for x in paths.decisions.read_text().splitlines()] if paths.decisions.exists() else []


def _history(approvals: list[dict], model: str, checks: list[Check], today: str) -> list[StatusChange]:
    """People only ever approve. Every step back to the reference model is worked out here, not by hand."""
    steps: list[tuple[str, str, str]] = []
    for n, a in enumerate(approvals):
        if n:
            steps.append((a["at"][:10], "shadowing", "Our model changed, or stopped passing, after the last approval"))
        steps.append((a["at"][:10], "promoted", f"Passed every check; approved by {a['by']}"))
    if approvals and approvals[-1]["model"] != model:
        steps.append((today, "shadowing", "A new model has to earn it again"))
    elif approvals and not ready(checks):
        failed = ", ".join(c.name for c in checks if c.passed is not True)
        steps.append((today, "demoted", f"No longer passes: {failed}"))
    before = ["shadowing", *(to for _, to, _ in steps)]
    return [
        StatusChange.model_validate({"at": at, "from": old, "to": to, "reason": why})
        for old, (at, to, why) in zip(before, steps, strict=False)
    ]


def _warning(paths: Paths) -> str | None:
    """Would our model's normal answers set off the alarm? Uses every report it has answered, oldest first."""
    run = load_run(paths.runs / "trained.jsonl", [])
    rows = [r for r in map(DatasetRow.model_validate_json, paths.dataset.open()) if r.id in run]
    rows.sort(key=lambda r: (r.date_received, r.id))
    worst = worst_stretch(parse_output(run[r.id]["raw"], r.narrative) for r in rows)
    if worst <= MAX_BAD:
        return None
    return (
        f"In its worst stretch of {WINDOW} answers, our model gave {worst} that were unusable or misquoted the report. "
        f"More than {MAX_BAD} demotes a task, so even a promoted one would soon lose its place."
    )


def build(paths: Paths) -> Board:
    metrics = saved_metrics(paths)
    ours, reference, about = scored_items(paths)
    decisions = _decisions(paths)
    tasks = []
    for task, name in NAMES.items():
        gap, checks = judge(task, ours, reference)
        approvals = [d for d in decisions if d["task"] == task]
        history = _history(approvals, about["trained"]["revision"], checks, metrics.measured_at)
        tasks.append(BoardTask(
            id=task, name=name, status=history[-1].to if history else "shadowing",
            candidate=about["trained"]["model"].split("/")[-1], reference=about["reference"]["model"].split("/")[-1],
            golden_count=len(ours), difference=gap, required_low=MARGIN, valid_rate=round(valid_output(ours), 4),
            checks=checks, history=history,
        ))
    return Board(sample=False, labels=metrics.labels, warning=_warning(paths), tasks=tasks)


def promote(paths: Paths, task: str, by: str) -> None:
    """Record that a person approved a task. Refuses unless every check passes."""
    by = by.strip()
    if not by:
        raise ValueError("Say who approves it: --by NAME. The name is shown on the board.")
    now = next(t for t in build(paths).tasks if t.id == task)
    if now.status == "promoted":
        raise ValueError(f"{now.name} is already promoted.")
    if not ready(now.checks):
        failed = "\n".join(f"  {c.name}: {c.detail}" for c in now.checks if c.passed is not True)
        raise ValueError(f"{now.name} has not earned promotion. Not passed:\n{failed}")
    entry = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"), "task": task, "by": by,
        "model": scored_items(paths)[2]["trained"]["revision"],
    }
    with paths.decisions.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def as_text(board: Board) -> str:
    done = sum(t.status == "promoted" for t in board.tasks)
    lines = [f"{done} of {len(board.tasks)} tasks promoted."]
    for t in board.tasks:
        lines.append(f"\n{t.name}: {t.status}")
        lines += [f"  {'PASS' if c.passed else 'not checked' if c.passed is None else 'FAIL':<12}{c.name}: {c.detail}"
                  for c in t.checks]
    if board.warning:
        lines.append(f"\nWarning: {board.warning}")
    return "\n".join(lines)
