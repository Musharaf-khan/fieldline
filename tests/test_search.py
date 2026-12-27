import re
import zlib

import numpy as np
import pytest

from fieldline import search as se
from fieldline.dataset import DatasetRow


class FakeModels:
    """Counts shared words, so tests need no download."""

    name = "fake"

    def _vector(self, text):
        v = np.zeros(256, dtype=np.float32)
        for w in re.findall(r"\w+", text.lower()):
            v[zlib.crc32(w.encode()) % 256] += 1
        return v / (np.linalg.norm(v) or 1)

    def passages(self, texts):
        return np.array([self._vector(t) for t in texts])

    def query(self, text):
        return self._vector(text)

    def scores(self, query, texts):
        words = set(re.findall(r"\w+", query.lower()))
        return [len(words & set(re.findall(r"\w+", t.lower()))) / max(len(words), 1) for t in texts]


TEXTS = {
    "1": "THE PUMP SHOWED SYSTEM ERROR 345 DURING SETUP",
    "2": "THE PUMP SHOWED SYSTEM ERROR 322 DURING SETUP",
    "3": "THE BATTERY WOULD NOT HOLD A CHARGE",
    "4": "THE BATTERY WOULD NOT HOLD ANY CHARGE AT ALL",
    "5": "THE BATTERY WOULD NOT HOLD ANY CHARGE AT ALL TODAY",
    "6": "FLUID LEAKED FROM THE CASSETTE ONTO THE FLOOR",
}
GROUPS = {"5": 4}


def rows():
    return [
        DatasetRow(id=i, report_number="R", date_received="2020-01-01", manufacturer="M", brand="B",
                   event_type="malfunction", narrative=t, fda_codes=[], maker="M", maker_group="other",
                   copy_group=GROUPS.get(i, int(i)), copy_count=1, split="demo")
        for i, t in TEXTS.items()
    ]


@pytest.fixture
def index(tmp_path, monkeypatch):
    monkeypatch.setattr(se, "MIN_SIMILAR", 0.3)  # the real cut-off only suits the real model
    path = tmp_path / "search.db"
    se.build_index(rows(), path, FakeModels())
    return se.Index(path, FakeModels())


def ids(hits):
    return [h.id for h in hits]


def test_exact_error_number_comes_first(index):
    assert ids(index.search("system error 345"))[0] == "1"
    assert ids(index.search("system error 322"))[0] == "2"


def test_number_match_beats_a_better_reranker_score(index, monkeypatch):
    monkeypatch.setattr(index.models, "scores", lambda q, texts: [0.9 if "322" in t else 0.8 for t in texts])
    assert ids(index.search("error 345"))[0] == "1"


def test_a_report_is_never_similar_to_itself(index):
    for i in TEXTS:
        assert i not in ids(index.similar(i))


def test_near_copies_are_returned_once(index):
    assert len({"4", "5"} & set(ids(index.search("battery would not hold any charge")))) == 1
    assert len({"4", "5"} & set(ids(index.similar("3")))) == 1
    assert "5" not in ids(index.similar("4"))


@pytest.mark.parametrize("query", ['"battery', "battery*", "NEAR(battery", "battery AND", "col:battery", "-battery", "battery'; DROP"])
def test_special_characters_are_harmless(index, query):
    assert set(ids(index.search(query))) <= set(TEXTS)
    assert index.search("battery hold charge")


@pytest.mark.parametrize("query", ["", "   ", "***", "zxqv blorptang", "😀"])
def test_nonsense_finds_nothing(index, query):
    assert index.search(query) == []


def test_scores_are_sorted_between_zero_and_one_and_k_is_respected(index):
    for hits in (index.search("battery charge", k=2), index.similar("3", k=2)):
        scores = [h.score for h in hits]
        assert 0 < len(hits) <= 2 and scores == sorted(scores, reverse=True)
        assert all(0 <= s <= 1 for s in scores)


def test_snippet_shows_the_matching_part(tmp_path):
    long = [r.model_copy(update={"narrative": "FILLER WORDS " * 100 + "THE CASSETTE LEAKED"}) for r in rows()[:1]]
    se.build_index(long, tmp_path / "s.db", FakeModels())
    hit = se.Index(tmp_path / "s.db", FakeModels()).search("cassette leaked")[0]
    assert "CASSETTE" in hit.snippet and len(hit.snippet) <= 220


def test_weak_matches_are_hidden(index, monkeypatch):
    monkeypatch.setattr(se, "MIN_SIMILAR", 0.99)
    assert index.similar("6") == []
    monkeypatch.setattr(se, "MIN_SCORE", 1.1)
    assert index.search("battery hold charge") == []


def test_unknown_report_is_an_error(index):
    with pytest.raises(KeyError):
        index.similar("999")


def test_an_index_from_another_model_is_refused(tmp_path):
    se.build_index(rows(), tmp_path / "s.db", FakeModels())
    other = FakeModels()
    other.name = "different"
    with pytest.raises(ValueError, match="Build the search index again"):
        se.Index(tmp_path / "s.db", other)


def test_rebuilding_replaces_the_old_index(tmp_path):
    path = tmp_path / "s.db"
    se.build_index(rows(), path, FakeModels())
    se.build_index(rows()[:1], path, FakeModels())
    assert ids(se.Index(path, FakeModels()).search("battery hold charge")) == []
    assert [p.name for p in tmp_path.iterdir()] == ["s.db"]


def test_fuse_rewards_agreement():
    assert se.fuse([[1, 2, 3], [2, 4, 1]])[:2] == [2, 1]


def test_recall_at_five():
    assert se.recall_at([1, 9, 2], {1, 2}, 5) == 1
    assert se.recall_at([1, 9, 8, 7, 6], set(range(100, 200)) | {1}, 5) == pytest.approx(0.2)


def test_evaluation_reports_every_method(index):
    queries = [{"query": "battery hold charge", "relevant": "BATTERY"}, {"query": "zxqv", "relevant": None, "fresh": True}]
    result = se.evaluate_search(index, rows(), queries)
    assert set(result["recall_at_5"]) == {"keyword", "meaning", "combined", "reranked"}
    assert result["recall_at_5"]["reranked"] == 1
    assert result["fresh"] == {"real_answered": "0 of 0", "off_topic_rejected": "1 of 1"}
    assert result["tuning"] == {"real_answered": "1 of 1", "off_topic_rejected": "0 of 0"}


def test_queries_file_is_usable():
    queries = se.load_queries()
    assert len(queries) == len({q["query"] for q in queries}) == 40
    assert sum(q.get("fresh", False) for q in queries) == 10
    for q in queries:
        re.compile(q["relevant"] or "")


def test_an_empty_index_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no reports"):
        se.build_index([], tmp_path / "s.db", FakeModels())
    assert not (tmp_path / "s.db").exists()
