"""Score every system against the test labels. No published number comes from anywhere else."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import NamedTuple

from fieldline.baseline import train_baseline
from fieldline.dataset import DatasetRow, golden_order
from fieldline.extract import PROMPT_VERSION, HardCase, load_hard_cases, parse_output
from fieldline.ingest import SEED
from fieldline.labels import Label, answers, load_drafts, load_labels
from fieldline.schema import OUTCOMES, Interval, LabelCounts, Metrics, Scores, SystemResult

NEEDED = 100
MIN_TUNE_LABELS = 20
ROUNDS = 2000


@dataclass
class Paths:
    root: Path = Path(".")

    def __post_init__(self):
        self.dataset = self.root / "data" / "dataset.jsonl"
        self.runs = self.root / "data" / "runs"
        self.labels = self.root / "golden" / "labels.jsonl"
        self.metrics = self.root / "results" / "metrics.json"
        self.details = self.root / "results" / "details.json"
        self.attempts = self.root / "results" / "attempts.jsonl"
        self.board = self.root / "results" / "board.json"
        self.drill = self.root / "results" / "drill.json"
        self.decisions = self.root / "results" / "decisions.jsonl"


@dataclass
class Item:
    """One report: the label and what a system answered. `codes_only` is for the baseline."""

    label: Label
    group: int
    valid: bool
    codes: frozenset[str] = frozenset()
    component: str | None = None
    outcome: str | None = None
    cause_stated: bool | None = None
    quotes_total: int = 0
    quotes_found: int = 0
    codes_only: bool = False


def model_item(label: Label, raw: str, narrative: str, group: int) -> Item:
    r = parse_output(raw, narrative)
    if r.extraction is None:
        return Item(label, group, valid=False)
    e = r.extraction
    return Item(
        label, group, True, frozenset(c.code for c in e.problem_codes), e.component.value, e.outcome.value,
        e.cause.value is not None, r.quotes_total, r.quotes_found,
    )


def baseline_item(label: Label, codes: list[str], group: int) -> Item:
    return Item(label, group, True, frozenset(codes), codes_only=True)


def _counts(items: list[Item], code: str | None = None, skip_other: bool = False) -> tuple[int, int, int]:
    """True positives, false positives, false negatives."""
    tp = fp = fn = 0
    for i in items:
        truth, guess = set(i.label.problem_codes), set(i.codes)
        if not i.valid and not truth and code is None:
            fp += 1  # otherwise a failed answer would cost nothing on a report with no problem
        if code:
            truth, guess = truth & {code}, guess & {code}
        if skip_other:
            truth, guess = truth - {"Other"}, guess - {"Other"}
        tp += len(truth & guess)
        fp += len(guess - truth)
        fn += len(truth - guess)
    return tp, fp, fn


def _f1(tp: int, fp: int, fn: int) -> float:
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0


def micro_f1(items: list[Item], skip_other: bool = False) -> float:
    return _f1(*_counts(items, skip_other=skip_other))


def macro_f1(items: list[Item]) -> float:
    codes = sorted({c for i in items for c in i.label.problem_codes})
    return sum(_f1(*_counts(items, code=c)) for c in codes) / len(codes) if codes else 1.0


def accuracy(items: list[Item], field: str) -> float:
    return sum(i.valid and getattr(i, field) == getattr(i.label, field) for i in items) / len(items)


def quote_exact(items: list[Item]) -> float | None:
    total = sum(i.quotes_total for i in items)
    return sum(i.quotes_found for i in items) / total if total else None


def valid_output(items: list[Item]) -> float:
    return sum(i.valid for i in items) / len(items)


def outcome_recall(items: list[Item]) -> dict[str, dict]:
    found = {}
    for o in OUTCOMES:
        those = [i for i in items if i.label.outcome == o]
        if those:
            found[o] = {"recall": round(accuracy(those, "outcome"), 4), "examples": len(those)}
    return found


def bootstrap(
    fn: Callable[[list[Item]], float | None], items: list[Item], n: int = ROUNDS, tail: float = 0.025
) -> Interval | None:
    """95% interval by default (`tail` is cut from each end), drawing whole copy groups so near-identical reports don't look like extra proof."""
    value = fn(items)
    if value is None:
        return None
    groups = defaultdict(list)
    for i in items:
        groups[i.group].append(i)
    pools = list(groups.values())
    rng = random.Random(SEED)
    draws = (fn([i for pool in rng.choices(pools, k=len(pools)) for i in pool]) for _ in range(n))
    results = sorted(d for d in draws if d is not None)
    low, high = results[int(tail * len(results))], results[min(int((1 - tail) * len(results)), len(results) - 1)]
    return Interval(value=round(value, 4), low=round(low, 4), high=round(high, 4))


def cause_counts(items: list[Item]) -> dict[str, float]:
    """Few reports state a cause, so the plain score rewards a model that never gives one."""
    stated = [i for i in items if i.label.cause_stated]
    return {
        "stated": len(stated),
        "found": sum(i.cause_stated is True for i in stated),
        "invented": sum(i.cause_stated is True and not i.label.cause_stated for i in items),
        "always_no_cause": round(1 - len(stated) / len(items), 4),
    }


class Pair(NamedTuple):
    group: int
    a: Item
    b: Item


def difference(
    fn: Callable[[list[Item]], float | None], a: list[Item], b: list[Item], tail: float = 0.025
) -> Interval | None:
    """How much better `a` is than `b` on the same reports, drawn together so shared hard reports cancel out."""
    if [i.label.report_id for i in a] != [i.label.report_id for i in b]:
        raise ValueError("Both models must be scored on the same reports.")

    def gap(pairs: list[Pair]) -> float | None:
        x, y = fn([p.a for p in pairs]), fn([p.b for p in pairs])
        return None if x is None or y is None else x - y

    return bootstrap(gap, [Pair(i.group, i, j) for i, j in zip(a, b, strict=True)], tail=tail)


MEASURES: dict[str, Callable[[list[Item]], float | None]] = {
    "problem_codes": micro_f1,
    "component": lambda x: accuracy(x, "component"),
    "outcome": lambda x: accuracy(x, "outcome"),
    "cause_stated": lambda x: accuracy(x, "cause_stated"),
    "quote_exact": quote_exact,
    "valid_output": valid_output,
}


def score(items: list[Item]) -> Scores:
    if not items:
        raise ValueError("There are no labelled reports to score.")
    codes = bootstrap(micro_f1, items)
    if items[0].codes_only:
        return Scores(problem_codes=codes, component=None, outcome=None, cause_stated=None,
                      quote_exact=None, valid_output=None)
    return Scores(**{name: bootstrap(fn, items) for name, fn in MEASURES.items()})


def passes(case: HardCase, raw: str) -> bool:
    e = parse_output(raw, case.narrative).extraction
    if e is None:
        return False
    want, codes = case.expected, {c.code for c in e.problem_codes}
    return (
        set(want.required_codes) <= codes <= {*want.required_codes, *want.optional_codes}
        and e.component.value in want.components
        and e.outcome.value in want.outcomes
        and (e.cause.value is not None) == want.cause_stated
        and not any(q.text in bad for q in e.quotes() for bad in want.misleading_quotes)
    )


def load_run(path: Path, needed: list[str]) -> dict[str, dict]:
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Download it from Kaggle first.")
    rows = {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}
    if any(r["prompt_version"] != PROMPT_VERSION for r in rows.values()):
        raise ValueError(f"{path.name} was made with another prompt version. Run Kaggle again.")
    if len({(r["model"], r["revision"]) for r in rows.values()}) > 1:
        raise ValueError(f"{path.name} mixes answers from different models.")
    if missing := [i for i in needed if i not in rows]:
        raise ValueError(f"{path.name} has no answer for {len(missing)} labelled reports or hard cases.")
    return rows


def fingerprint(paths: Paths) -> dict[str, str]:
    """Identifies the exact labels and answers behind a set of scores."""
    files = {"labels": paths.labels, "drafts": paths.labels.with_name("drafts.jsonl"),
             "small": paths.runs / "small.jsonl", "reference": paths.runs / "reference.jsonl"}
    if (paths.runs / "trained.jsonl").exists():
        files["trained"] = paths.runs / "trained.jsonl"
    return {name: hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else "none" for name, f in files.items()}


class Labelled(NamedTuple):
    rows: list[DatasetRow]
    chosen: dict[str, DatasetRow]  # the reports in this group, in file order
    labels: dict[str, Label]
    drafts: dict
    used: list[Label]  # what gets scored, in file order


def labelled(paths: Paths, group: str = "golden", ai_labels: bool = False) -> Labelled:
    """The reports and labels behind a set of scores. The board uses this too, so both judge the same reports."""
    rows = [DatasetRow.model_validate_json(x) for x in paths.dataset.open()]
    chosen = {r.id: r for r in rows if r.split == group}
    if set(chosen) & {r.id for r in rows if r.split == "train"}:
        raise ValueError("A test report is also in the training data. Fix the split before scoring.")
    labels = load_labels(paths.labels)
    drafts = load_drafts(paths.labels.with_name("drafts.jsonl"))
    if group == "golden":
        first = golden_order(rows)[:NEEDED]
        if ai_labels:
            for i in first:
                if i not in labels and i in drafts:
                    labels[i] = Label(**drafts[i].model_dump(exclude={"note"}), source="ai")
        done = sum(i in labels for i in first)
        if done < NEEDED:
            raise ValueError(f"{done} of {NEEDED} test reports are labelled. Scores stay hidden until all are done.")
    used = [labels[i] for i in chosen if i in labels and not labels[i].skipped_reason]
    if not used:
        raise ValueError("There are no labelled reports to score.")
    return Labelled(rows, chosen, labels, drafts, used)


def saved_metrics(paths: Paths) -> Metrics:
    """The saved scores, but only if they belong to the labels and answers on disk now."""
    if not paths.metrics.exists() or not paths.details.exists():
        raise FileNotFoundError("There are no results yet. Run `fieldline evaluate` first.")
    if json.loads(paths.details.read_text()).get("made_from") != fingerprint(paths):
        raise ValueError("Labels or model answers changed after the last scoring. Run `fieldline evaluate` again.")
    return Metrics.model_validate_json(paths.metrics.read_text())


def evaluate(paths: Paths, group: str = "golden", ai_labels: bool = False) -> Metrics:
    """Score the golden set and save it, or score the tuning set and only return it.

    `ai_labels` fills gaps with AI drafts nobody has checked. The saved scores say how many.
    """
    rows, chosen, labels, drafts, used = labelled(paths, group, ai_labels)
    train = [r for r in rows if r.split == "train"]
    skipped = sum(i in labels and labels[i].skipped_reason is not None for i in chosen)
    checked = [x for x in used if x.source == "checked"]
    changed = sum(x.report_id not in drafts or answers(x) != answers(drafts[x.report_id]) for x in checked)

    hard = load_hard_cases()
    needed = [x.report_id for x in used] + [c.id for c in hard]
    runs = {key: load_run(paths.runs / f"{key}.jsonl", needed) for key in ("small", "trained", "reference")
            if key != "trained" or (paths.runs / "trained.jsonl").exists()}

    tune = {r.id: r for r in rows if r.split == "tune"}
    by_hand = [(r.narrative, labels[i].problem_codes) for i, r in tune.items()
               if i in labels and not labels[i].skipped_reason]
    tuned_on = "hand labels" if len(by_hand) >= MIN_TUNE_LABELS else "FDA codes"
    unused = [(r.narrative, r.fda_codes) for r in rows if r.split in ("tune", "spare") and r.fda_codes]
    model = train_baseline(train, by_hand if tuned_on == "hand labels" else unused)
    counts = Counter(c for r in train for c in r.fda_codes)
    common = min(counts, key=lambda c: (-counts[c], c))

    results, details, answered = [], {}, {}

    def add(key: str, name: str, kind: str, items: list[Item], **more) -> None:
        results.append(SystemResult(id=key, name=name, kind=kind, scores=score(items)))
        details[key] = {
            "macro_f1": round(macro_f1(items), 4),
            "micro_f1_without_other": round(micro_f1(items, skip_other=True), 4), **more,
        }

    def group_of(label: Label) -> int:
        return chosen[label.report_id].copy_group

    add("tfidf", "Simple classifier", "baseline",
        [baseline_item(x, model.predict(chosen[x.report_id].narrative), group_of(x)) for x in used],
        threshold=model.threshold, threshold_chosen_on=tuned_on)
    for key, kind, title in (
        ("small", "small", "Small model, untrained"),
        ("trained", "trained", "Small model, after training"),
        ("reference", "reference", "Reference model"),
    ):
        if key not in runs:
            continue
        run = runs[key]
        items = [model_item(x, run[x.report_id]["raw"], chosen[x.report_id].narrative, group_of(x)) for x in used]
        answered[key] = items
        first = next(iter(run.values()))
        passed = [c.id for c in hard if passes(c, run[c.id]["raw"])]
        add(key, f"{title} ({first['model'].split('/')[-1]})", kind, items,
            model=first["model"], revision=first["revision"], prompt_version=first["prompt_version"],
            median_ms_per_report=median(r["latency_ms"] for r in run.values()),
            outcome_recall=outcome_recall(items), causes=cause_counts(items),
            hard_cases_passed=len(passed), hard_cases_total=len(hard),
            hard_cases_failed=[c.id for c in hard if c.id not in passed])

    differences = {
        f"trained_minus_{other}": {
            name: gap.model_dump() if (gap := difference(fn, answered["trained"], answered[other])) else None
            for name, fn in MEASURES.items()
        }
        for other in ("small", "reference") if "trained" in answered
    }
    now = datetime.now(UTC)
    made = Counter(x.source for x in used)
    counts = LabelCounts(by_hand=made["hand"], checked=made["checked"], ai_only=made["ai"])
    metrics = Metrics(sample=False, golden_count=len(used), labels=counts, measured_at=now.date().isoformat(), systems=results)
    if group == "golden":
        paths.metrics.parent.mkdir(parents=True, exist_ok=True)
        full = {
            "made_from": fingerprint(paths), "skipped": skipped, "labels": counts.model_dump(), "drafts_changed": changed, "systems": details,
            **({"differences": differences} if differences else {}),
            "always_most_common_code": {
                "code": common,
                "micro_f1": round(micro_f1([baseline_item(x, [common], group_of(x)) for x in used]), 4),
            },
            "examples_per_code": dict(Counter(c for x in used for c in x.problem_codes).most_common()),
        }
        paths.metrics.write_text(metrics.model_dump_json(indent=2) + "\n")
        paths.details.write_text(json.dumps(full, indent=2) + "\n")
        with paths.attempts.open("a") as f:
            f.write(json.dumps({"at": now.isoformat(timespec="seconds"), "metrics": metrics.model_dump(), **full}) + "\n")
    return metrics


def as_table(metrics: Metrics) -> str:
    fields = list(Scores.model_fields)
    lines = ["| System | " + " | ".join(f.replace("_", " ") for f in fields) + " |", "|---" * (len(fields) + 1) + "|"]
    for system in metrics.systems:
        cells = []
        for f in fields:
            x = getattr(system.scores, f)
            cells.append("n/a" if x is None else f"{x.value:.0%} ({x.low * 100:.0f} to {x.high * 100:.0f})")
        lines.append(f"| {system.name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
