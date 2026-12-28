"""Prepare the reports and answers used to train the small model."""

import random
from collections import Counter, defaultdict
from pathlib import Path

from fieldline.dataset import MAX_CHARS, DatasetRow
from fieldline.extract import write_folder
from fieldline.ingest import SEED

COUNT = 4_000
PER_CODE = 30  # FDA codes are noisy, but they are the only guide to rare problems
SERIOUS = ("injury", "death")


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
