"""Group copied reports, tidy manufacturer names, and split without leaks."""

import json
import math
import random
import re
import zlib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from fieldline.ingest import SEED, CleanReport

CUTOFF = date(2022, 1, 1)
GOLDEN, TUNE, DEMO = 200, 50, 300
HARMED = 50  # of the 250 to label; otherwise almost none would involve a patient being hurt
MAX_CHARS = 4_000  # longer reports are too slow to label and too long for the live demo
# Kept out of training entirely, to test makers the model has never seen.
HELD_OUT = {"Fresenius Kabi", "Zyno Medical"}
SPLITS = ("train", "golden", "tune", "demo", "spare")

SHINGLE = 5
SIMILAR = 0.8
BANDS, BAND_ROWS = 32, 4  # 128 permutations
PRIME = (1 << 31) - 1

# First match wins. Smiths comes before ICU, which bought it and co-signs its reports.
MAKERS = [
    ("Unknown", r"^(unk|unknown|n/?a|none|frn)\b|^pump, infusion|^$"),
    ("Smiths Medical", r"smith\W{0,2}s? medical|^st\.? paul|deltec"),
    ("Baxter", r"baxter|^sigma\b|^sharp corp"),  # Sharp built Baxter's Flogard pumps
    ("CareFusion", r"care ?fusion|^alaris|^cardinal health|^becton|^bd\b"),
    ("ICU Medical", r"hospira|\bicu medical"),
    ("Moog", r"^moog|zevex"),
    ("B. Braun", r"\bb\W{0,2}braun"),
    ("Fresenius Kabi", r"fresenius|ivenix"),
    ("Q Core", r"^q ?core|^eitan"),
    ("KORU Medical", r"koru|repro-?med|^rms medical"),
    ("Zyno Medical", r"^zyno"),
    ("InfuTronix", r"^infu ?tronix"),
    ("WalkMed", r"^walkmed"),
    ("Iradimed", r"^iradimed"),
    ("Covidien", r"^covidien"),
    ("CME", r"^cme\b"),
    ("Cane", r"^can[eè]\b"),
    ("Belmont", r"^belmont"),
    ("Medtronic", r"^medt\w*nic"),  # insulin parts; misspellings slip past the download filter
]
GROUP_OF = {
    "Baxter": "baxter", "CareFusion": "carefusion",
    "Smiths Medical": "smiths", "ICU Medical": "hospira_icu",
}
SUFFIX = re.compile(r"[\s,.]+(inc|llc|ltd|corp|corporation|co|company|ag|gmbh|limited|s\.?p\.?a|s\.?a\.?s?)\.?$", re.I)


class DatasetRow(CleanReport):
    maker: str
    maker_group: str
    copy_group: int
    copy_count: int
    unseen_maker: bool = False
    near_train: bool = False
    split: str = "spare"
    label_rank: int | None = None


def canonical_manufacturer(name: str) -> str:
    name = " ".join(name.split())
    for canonical, pattern in MAKERS:
        if re.search(pattern, name, re.I):
            return canonical
    while (shorter := SUFFIX.sub("", name)) != name:
        name = shorter
    return name.strip(" ,.").title()


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z#]+", re.sub(r"\d+", "#", text.lower())))


def _shingles(tokens: tuple[str, ...]) -> frozenset[int]:
    last = max(1, len(tokens) - SHINGLE + 1)
    return frozenset(zlib.crc32(" ".join(tokens[i : i + SHINGLE]).encode()) % PRIME for i in range(last))


def group_copies(reports: list[CleanReport]) -> dict[str, int]:
    """Give near-identical reports the same group number."""
    texts: dict[tuple[str, ...], int] = {}
    text_of = {r.id: texts.setdefault(_tokens(r.narrative), len(texts)) for r in reports}
    shingles = [_shingles(t) for t in texts]

    parent = list(range(len(shingles)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rng = np.random.default_rng(SEED)
    a = rng.integers(1, PRIME, BANDS * BAND_ROWS, dtype=np.uint64)
    b = rng.integers(0, PRIME, BANDS * BAND_ROWS, dtype=np.uint64)
    buckets: dict[tuple[int, bytes], list[int]] = defaultdict(list)
    for i, s in enumerate(shingles):
        values = np.fromiter(s, dtype=np.uint64)[:, None]
        signature = ((values * a + b) % PRIME).min(axis=0).reshape(BANDS, BAND_ROWS)
        for band in range(BANDS):
            buckets[band, signature[band].tobytes()].append(i)

    for members in buckets.values():
        for n, i in enumerate(members):
            for j in members[n + 1 :]:
                if root(i) == root(j):
                    continue
                x, y = shingles[i], shingles[j]
                shared = len(x & y)
                if shared >= SIMILAR * (len(x) + len(y) - shared):
                    parent[root(j)] = root(i)
    return {key: root(i) for key, i in text_of.items()}


def _mark_near_train(later: list[DatasetRow], train: list[DatasetRow]) -> None:
    """Flag reports sharing most of their words with a training report.

    Stricter than group_copies: one changed word in a short template breaks several
    shingles. It isn't used for grouping, because that one word can be the failure itself.

    Two sets this similar must share one of their rarest words, so only those are compared.
    """
    later_words = [frozenset(_tokens(r.narrative)) for r in later]
    train_words = {frozenset(_tokens(r.narrative)) for r in train}
    frequency = Counter(w for words in (*later_words, *train_words) for w in words)

    def rarest(words: frozenset[str]) -> list[str]:
        ordered = sorted(words, key=lambda w: (frequency[w], w))
        return ordered[: len(words) - math.ceil(SIMILAR * len(words)) + 1]

    index: dict[str, list[frozenset[str]]] = defaultdict(list)
    for words in train_words:
        for w in rarest(words):
            index[w].append(words)
    for r, x in zip(later, later_words):
        candidates = {y for w in rarest(x) for y in index.get(w, ())}
        r.near_train = any(len(x & y) >= SIMILAR * len(x | y) for y in candidates)


def _pick_balanced(rows: list[DatasetRow], n: int, rng: random.Random) -> list[DatasetRow]:
    """Take turns between maker groups, and inside each prefer the code picked least so far."""
    pools: dict[str, dict[str, list[DatasetRow]]] = defaultdict(lambda: defaultdict(list))
    frequency = Counter(c for r in rows for c in r.fda_codes)
    for r in rng.sample(rows, len(rows)):
        rarest = min(r.fda_codes, key=lambda c: (frequency[c], c), default="none")
        pools[r.maker_group][rarest].append(r)
    picked, by_group, by_code = [], Counter(), Counter()
    while pools and len(picked) < n:
        group = min(pools, key=lambda g: (by_group[g], g))
        code = min(pools[group], key=lambda c: (by_code[c], c))
        picked.append(pools[group][code].pop())
        by_group[group] += 1
        by_code[code] += 1
        if not pools[group][code]:
            del pools[group][code]
        if not pools[group]:
            del pools[group]
    rng.shuffle(picked)
    return picked


def build(reports: list[CleanReport]) -> list[DatasetRow]:
    """Return one report per copy group, each with a split."""
    reports = sorted(reports, key=lambda r: (r.date_received, int(r.id)))
    makers = {r.id: canonical_manufacturer(r.manufacturer) for r in reports}
    reports = [
        r for r in reports
        if makers[r.id] != "Medtronic"
        and not (makers[r.id] == "Unknown" and r.brand.upper().startswith("RESERVOIR"))
        and not (makers[r.id] in HELD_OUT and r.date_received < CUTOFF)
    ]
    known = {makers[r.id] for r in reports if r.date_received < CUTOFF} | {"Unknown"}

    groups = group_copies(reports)
    sizes = Counter(groups.values())
    rows: dict[int, DatasetRow] = {}
    for r in reports:  # oldest first, so a group that spans the cutoff is kept as training data
        if groups[r.id] not in rows:
            maker = makers[r.id]
            rows[groups[r.id]] = DatasetRow(
                **r.model_dump(), maker=maker, maker_group=GROUP_OF.get(maker, "other"),
                copy_group=groups[r.id], copy_count=sizes[groups[r.id]], unseen_maker=maker not in known,
            )

    train = [r for r in rows.values() if r.date_received < CUTOFF]
    for row in train:
        row.split = "train"
    later = [r for r in rows.values() if r.date_received >= CUTOFF]
    _mark_near_train(later, train)
    later = [r for r in later if len(r.narrative) <= MAX_CHARS and not r.near_train]
    rng = random.Random(SEED)
    harmed = [r for r in later if r.event_type in ("injury", "death")]
    others = [r for r in later if r.event_type not in ("injury", "death")]
    picked = _pick_balanced(harmed, HARMED, rng)
    picked += _pick_balanced(others, GOLDEN + TUNE - len(picked), rng)
    rng.shuffle(picked)
    for rank, row in enumerate(picked):
        row.split, row.label_rank = ("golden" if rank < GOLDEN else "tune"), rank
    rest = [r for r in later if r.split == "spare"]
    for row in rng.sample(rest, min(DEMO, len(rest))):
        row.split = "demo"
    return list(rows.values())


def golden_order(rows: list[DatasetRow]) -> list[str]:
    """Labelling order: 200 golden reports, then 50 for tuning."""
    return [r.id for r in sorted((r for r in rows if r.label_rank is not None), key=lambda r: r.label_rank)]


def run(out: Path) -> Counter:
    reports = [CleanReport.model_validate_json(x) for x in (out / "clean.jsonl").open()]
    rows = build(reports)
    with (out / "dataset.jsonl").open("w") as f:
        f.writelines(r.model_dump_json() + "\n" for r in rows)
    (out / "golden_order.json").write_text(json.dumps(golden_order(rows), indent=1) + "\n")
    return Counter(r.split for r in rows)
