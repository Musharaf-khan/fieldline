"""Prepare the reports and answers used to train the small model."""

import json
import random
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from fieldline.dataset import MAX_CHARS, DatasetRow
from fieldline.extract import ROOT, load_hard_cases, parse_output, write_folder, write_pack
from fieldline.ingest import SEED
from fieldline.schema import CODES, COMPONENTS, OUTCOMES

COUNT = 4_000
PER_CODE = 30  # FDA codes are noisy, but they are the only guide to rare problems
SERIOUS = ("injury", "death")
HELD_OUT = 300
MINIMUM = 2_000
NAMES = {n.casefold() for n in (*CODES, *COMPONENTS, *OUTCOMES)}
OVER, UNDER = "Excess Flow or Over-Infusion", "Insufficient Flow or Under Infusion"


def _words(*words: str) -> re.Pattern:
    return re.compile(rf"\b({'|'.join(words)})\b", re.I)


NEGATED = _words("no", "not", "without", "never", "none", "unharmed", r"\w+n't")
HARM = _words(
    r"harm\w*", r"injur\w*", "adverse", r"\w*effects?", r"affects?", r"interventions?", r"consequences?", "ill",
    r"complications?", r"symptoms?", r"react\w*", r"impact\w*", "unharmed", "hurt", r"treatment\w*",
)
WELL = _words("fine", "stable", "asymptomatic", "ok", "okay")
NOT_IN_USE = _words(
    r"involv\w*", r"connected", "attached", "in use", "being used", "on a patient",
    r"test\w*", r"inspect\w*", "maintenance", "storage", "calibration", "prior to", "before")
NO_FAULT = re.compile(
    r"\bno (?:\w+ ){0,2}(?:malfunction|defect|fault|failure|problem)|not (?:alleg|find|a (?:pump|device) )|"
    r"user error|(?:as|per) (?:intended|designed|specification)|within specification", re.I,
)
SUSPECTED = _words(
    "may", "might", "could", "possibl[ey]", "probabl[ey]", "likely", r"suspect\w*", "appears?", "appeared",
    r"believ\w*", "potential(?:ly)?", "unknown", "undetermined",
)


def choose_reports(rows: list[DatasetRow], count: int = COUNT) -> list[DatasetRow]:
    """Every injury and death, then enough of each rare code, then an even spread over makers."""
    pool = sorted((r for r in rows if r.split == "train" and len(r.narrative) <= MAX_CHARS), key=lambda r: r.id)
    random.Random(SEED).shuffle(pool)
    pool.sort(key=lambda r: r.event_type not in SERIOUS)  # so a serious report beats its harmless copies
    groups: set[int] = set()
    pool = [r for r in pool if not (r.copy_group in groups or groups.add(r.copy_group))]
    if len(pool) < count:
        raise ValueError(f"Only {len(pool)} training reports, {count} needed")

    chosen = {r.id: r for r in pool if r.event_type in SERIOUS}
    codes = Counter(c for r in chosen.values() for c in set(r.fda_codes))
    frequency = Counter(c for r in pool for c in set(r.fda_codes))
    for code in sorted(frequency, key=lambda c: (frequency[c], c)):
        for r in pool:
            if codes[code] >= PER_CODE:
                break
            if code in r.fda_codes and r.id not in chosen:
                chosen[r.id] = r
                codes.update(set(r.fda_codes))
    if len(chosen) > count:
        raise ValueError(f"{len(chosen)} reports must be included, more than the {count} asked for")

    makers = Counter(r.maker_group for r in chosen.values())
    waiting = defaultdict(list)
    for r in reversed(pool):
        if r.id not in chosen:
            waiting[r.maker_group].append(r)
    while len(chosen) < count:
        maker = min((m for m in waiting if waiting[m]), key=lambda m: (makers[m], m))
        r = waiting[maker].pop()
        chosen[r.id] = r
        makers[maker] += 1
    return list(chosen.values())


def write_teacher_pack(rows: list[DatasetRow], out: Path, count: int = COUNT) -> int:
    chosen = choose_reports(rows, count)
    return write_folder([{"id": r.id, "narrative": r.narrative, "set": "train"} for r in chosen], out)


def clean_answer(raw: str, report: DatasetRow) -> tuple[str | None, str]:
    """The answer as training text, or None and why it was dropped. Nothing is ever repaired."""
    result = parse_output(raw, report.narrative)
    found = result.extraction
    if found is None:
        return None, "not usable"
    if result.quotes_found < result.quotes_total:
        return None, "quote not in the report"
    outcome, cause = found.outcome, found.cause
    given = [*found.problem_codes, *(f for f in (found.component, cause) if f.value is not None)]
    given += [outcome] if outcome.value != "not_stated" else []
    if any(f.quote is None for f in given):
        return None, "answer without a quote"
    if cause.value is not None:
        if cause.value.strip().casefold() in NAMES:
            return None, "cause is only a code or part name"
        problems = [c.quote.text for c in found.problem_codes]
        if any(cause.quote.text in text or text in cause.quote.text for text in problems):
            return None, "cause repeats the problem"
        if SUSPECTED.search(cause.quote.text):
            return None, "cause is only suspected"
    said = outcome.quote.text if outcome.quote else ""
    if outcome.value == "no_harm" and not ((NEGATED.search(said) and HARM.search(said)) or WELL.search(said)):
        return None, "quote does not show the outcome"
    if outcome.value == "no_patient_involved" and not NOT_IN_USE.search(said):
        return None, "quote does not show the outcome"
    # FDA's own fields are noisy, so they only veto an answer. They never replace one.
    if outcome.value in ("no_harm", "no_patient_involved") and report.event_type == "death":
        return None, "no harm, but FDA lists a death"
    if outcome.value == "not_stated" and report.event_type in SERIOUS:
        return None, "outcome missed, but FDA lists harm"
    codes, fda = {c.code for c in found.problem_codes}, set(report.fda_codes)
    for given_flow, opposite in ((OVER, UNDER), (UNDER, OVER)):
        if given_flow in codes and opposite in fda and given_flow not in fda:
            return None, "flow is the opposite of FDA's code"
    if not codes and (fda - {"Other"} or not NO_FAULT.search(report.narrative)):
        return None, "no problem found, and the report doesn't rule one out"

    def pair(f) -> dict:
        return {"value": f.value, "quote": f.quote.text if f.quote else None}

    answer = {
        "problem_codes": [{"code": c.code, "quote": c.quote.text} for c in found.problem_codes],
        "component": pair(found.component), "outcome": pair(outcome), "cause": pair(cause), "summary": found.summary,
    }
    return json.dumps(answer, ensure_ascii=False), "kept"


@dataclass
class Examples:
    train: list[dict]
    held_out: list[dict]
    reasons: Counter
    codes: Counter


def build_examples(
    rows: list[DatasetRow], answers: list[dict], held_out: int = HELD_OUT, minimum: int = MINIMUM
) -> Examples:
    by_id = {r.id: r for r in rows}
    if len({a["id"] for a in answers}) < len(answers):
        raise ValueError("A report was answered twice")
    wrong = [a["id"] for a in answers if a["id"] not in by_id or by_id[a["id"]].split != "train"]
    if wrong:
        raise ValueError(f"Not training reports: {', '.join(wrong[:5])}")
    used = [by_id[a["id"]] for a in answers]
    if {r.copy_group for r in used} & {r.copy_group for r in rows if r.split != "train"}:
        raise ValueError("A training report is a copy of a report kept for testing")
    if {r.narrative for r in used} & {c.narrative for c in load_hard_cases()}:
        raise ValueError("A training report is a hard case")

    kept, reasons, codes = [], Counter(), Counter()
    for a in sorted(answers, key=lambda a: a["id"]):
        report = by_id[a["id"]]
        text, reason = clean_answer(a["raw"], report)
        reasons[reason] += 1
        if text:
            kept.append({"id": report.id, "narrative": report.narrative, "answer": text})
            codes.update(c["code"] for c in json.loads(text)["problem_codes"])
    if len(kept) < minimum:
        raise ValueError(f"Only {len(kept)} good answers, {minimum} needed")
    random.Random(SEED).shuffle(kept)
    return Examples(kept[held_out:], kept[:held_out], reasons, codes)


def write_train_pack(rows: list[DatasetRow], answer_files: list[Path], out: Path) -> Examples:
    """Training examples, plus the usual 580 reports for the trained model to answer afterwards."""
    answers = [json.loads(line) for path in answer_files for line in path.open()]
    result = build_examples(rows, answers, HELD_OUT, MINIMUM)
    write_pack(rows, out)
    shutil.copy(ROOT / "kaggle" / "train.py", out)
    for name, examples in (("train", result.train), ("held_out", result.held_out)):
        (out / f"{name}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in examples))
    return result
