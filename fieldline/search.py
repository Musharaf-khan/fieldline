"""Find reports by keyword and by meaning. An empty list means there isn't enough evidence."""

import json
import os
import random
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

from fieldline.dataset import DatasetRow
from fieldline.ingest import SEED

EMBEDDER = "BAAI/bge-small-en-v1.5"
RERANKER = "Xenova/ms-marco-MiniLM-L-6-v2"
POOL = 50
MIN_SCORE = 0.001  # picked on the first 30 test searches; the reranker gives very low scores to paraphrases
MIN_SIMILAR = 0.85  # below this, fewer than half of the matches share an FDA code
QUERIES = Path(__file__).parent.parent / "golden" / "search_queries.jsonl"


@dataclass
class Hit:
    id: str
    score: float
    snippet: str


class Models:
    """Small models that run on the processor. Each is downloaded on first use."""

    name = EMBEDDER

    def __init__(self, offline: bool = False):
        # the library's own default is a temporary folder that the system empties
        folder = os.environ.get("FASTEMBED_CACHE_PATH") or Path.home() / ".cache" / "fieldline"
        self.options = {"cache_dir": str(folder), "local_files_only": offline}

    @cached_property
    def _embedder(self):
        from fastembed import TextEmbedding

        return TextEmbedding(EMBEDDER, **self.options)

    @cached_property
    def _reranker(self):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(RERANKER, **self.options)

    def passages(self, texts: list[str]) -> np.ndarray:
        # similar lengths together, so short texts aren't padded to match long ones
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        found = np.empty((len(texts), 384), dtype=np.float32)
        for i, v in zip(order, self._embedder.embed([texts[i] for i in order], batch_size=32)):
            found[i] = v
        return found

    def query(self, text: str) -> np.ndarray:
        return next(iter(self._embedder.query_embed(text)))

    def scores(self, query: str, texts: list[str]) -> list[float]:
        raw = np.array(list(self._reranker.rerank(query, texts)))
        return (1 / (1 + np.exp(-raw))).tolist()


def build_index(rows: list[DatasetRow], path: Path, models=None) -> None:
    if not rows:
        raise ValueError("There are no reports to index.")
    models = models or Models()
    vectors = models.passages([r.narrative for r in rows]).astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.unlink(missing_ok=True)
    db = sqlite3.connect(part)
    db.executescript(
        "CREATE TABLE reports(n INTEGER PRIMARY KEY, id TEXT, copy_group INTEGER, narrative TEXT);"
        "CREATE VIRTUAL TABLE words USING fts5(narrative, content='reports', content_rowid='n', tokenize='porter unicode61');"
        "CREATE TABLE extra(model TEXT, vectors BLOB);"
    )
    db.executemany("INSERT INTO reports VALUES(?,?,?,?)",
                   [(n, r.id, r.copy_group, r.narrative) for n, r in enumerate(rows)])
    db.execute("INSERT INTO words(words) VALUES('rebuild')")
    db.execute("INSERT INTO extra VALUES(?,?)", (models.name, vectors.tobytes()))
    db.commit()
    db.close()
    part.replace(path)


def fuse(rankings: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal rank fusion: high places in several lists beat one very high place."""
    points = defaultdict(float)
    for ranking in rankings:
        for place, n in enumerate(ranking, 1):
            points[n] += 1 / (k + place)
    return sorted(points, key=lambda n: (-points[n], n))


def _words(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"[^\W_]+", text.lower())))


def _snippet(text: str, words: list[str], size: int = 200) -> str:
    places = [m.start() for w in words if len(w) > 3 or w.isdigit() for m in [re.search(rf"\b{re.escape(w)}", text, re.I)] if m]
    start = max(0, min(places) - 40) if places and min(places) > size - 40 else 0
    piece = text[start : start + size].strip()
    return ("…" if start else "") + piece + ("…" if start + size < len(text) else "")


class Index:
    def __init__(self, path: Path, models=None, in_memory: bool = False):
        self.models = models or Models()
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing. Build the search index first.")
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        if in_memory:
            disk, self.db = self.db, sqlite3.connect(":memory:", check_same_thread=False)
            disk.backup(self.db)
            disk.close()
        name, blob = self.db.execute("SELECT model, vectors FROM extra").fetchone()
        if name != self.models.name:
            raise ValueError("The index was made with another model. Build the search index again.")
        found = self.db.execute("SELECT id, copy_group, narrative FROM reports ORDER BY n").fetchall()
        self.ids = [r[0] for r in found]
        self.groups = [r[1] for r in found]
        self.texts = [r[2] for r in found]
        self.at = {report_id: n for n, report_id in enumerate(self.ids)}
        self.vectors = np.frombuffer(blob, dtype=np.float32).reshape(len(found), -1)

    def by_keyword(self, text: str, n: int = POOL) -> list[int]:
        words = _words(text)[:64]
        if not words:
            return []
        query = " OR ".join(f'"{w}"' for w in words)
        return [r[0] for r in self.db.execute("SELECT rowid FROM words WHERE words MATCH ? ORDER BY rank, rowid LIMIT ?", (query, n))]

    def by_meaning(self, vector: np.ndarray, n: int = POOL) -> list[int]:
        return np.argsort(-(self.vectors @ vector), kind="stable")[:n].tolist()

    def combined(self, text: str) -> list[int]:
        return fuse([self.by_keyword(text), self.by_meaning(self.models.query(text))])

    def reranked(self, text: str) -> list[tuple[int, float]]:
        """Best first. Reports containing every number in the search go ahead of the rest."""
        pool = self.combined(text)[:POOL]
        numbers = {w for w in _words(text) if w.isdigit()}
        scores = self.models.scores(text, [self.texts[n] for n in pool]) if pool else []

        def order(item):
            n, score = item
            return not (numbers and numbers <= set(_words(self.texts[n]))), -score, n

        return sorted(zip(pool, scores), key=order)

    def _hits(self, ranked: list[tuple[int, float]], least: float, k: int, words: list[str], skip: set[int]) -> list[Hit]:
        hits, seen = [], set(skip)
        for n, score in ranked:
            if score < least or self.groups[n] in seen:
                continue
            seen.add(self.groups[n])
            hits.append(Hit(self.ids[n], round(float(min(max(score, 0), 1)), 4), _snippet(self.texts[n], words)))
            if len(hits) == k:
                break
        return hits

    def search(self, query: str, k: int = 5) -> list[Hit]:
        words = _words(query)
        return self._hits(self.reranked(query), MIN_SCORE, k, words, set()) if words else []

    def similar(self, report_id: str, k: int = 5) -> list[Hit]:
        """Reports closest in meaning. The score is the cosine between the two texts."""
        me = self.at[report_id]
        scores = self.vectors @ self.vectors[me]
        ranked = [(int(n), float(scores[n])) for n in np.argsort(-scores, kind="stable")]
        return self._hits(ranked, MIN_SIMILAR, k, [], {self.groups[me]})


def load_queries(path: Path = QUERIES) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def recall_at(ranking: list[int], relevant: set[int], k: int) -> float:
    """Share of the top k places that could hold a good match and do."""
    return len(set(ranking[:k]) & relevant) / min(k, len(relevant))


def evaluate_search(index: Index, rows: list[DatasetRow], queries: list[dict], sample: int = 400) -> dict:
    """Compare the methods. A match is good if it fits the pattern written with the search."""
    recall = defaultdict(list)
    answered = {"tuning": {True: [], False: []}, "fresh": {True: [], False: []}}
    for q in queries:
        ranked = index.reranked(q["query"])
        found = bool(ranked) and max(s for _, s in ranked) >= MIN_SCORE
        answered["fresh" if q.get("fresh") else "tuning"][q["relevant"] is not None].append(found)
        if q["relevant"] is None:
            continue
        good = {n for n, text in enumerate(index.texts) if re.search(q["relevant"], text, re.I)}
        for name, ranking in {
            "keyword": index.by_keyword(q["query"]), "meaning": index.by_meaning(index.models.query(q["query"])),
            "combined": index.combined(q["query"]), "reranked": [n for n, _ in ranked],
        }.items():
            recall[name].append(recall_at(ranking, good, 5))

    codes = {r.id: set(r.fda_codes) - {"Other"} for r in rows}
    coded = sorted(i for i, c in codes.items() if c and i in index.at)
    rng = random.Random(SEED)
    shared, chance, empty = [], [], 0
    for i in rng.sample(coded, min(sample, len(coded))):
        hits = index.similar(i)
        empty += not hits
        shared += [bool(codes[h.id] & codes[i]) for h in hits if codes.get(h.id)]
        chance += [bool(codes[rng.choice(coded)] & codes[i]) for _ in range(5)]

    def share(values: list[bool]) -> float | None:
        return round(sum(values) / len(values), 3) if values else None

    return {
        "reports": len(index.ids), "searches": len(next(iter(recall.values()), [])),
        "recall_at_5": {name: round(float(np.mean(v)), 3) for name, v in recall.items()},
        **{part: {"real_answered": f"{sum(a[True])} of {len(a[True])}",
                  "off_topic_rejected": f"{a[False].count(False)} of {len(a[False])}"} for part, a in answered.items()},
        "similar": {"share_a_code": share(shared), "by_chance": share(chance), "reports_with_no_match": empty,
                    "reports_tried": min(sample, len(coded))},
    }
