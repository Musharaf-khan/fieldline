"""A simple text classifier for problem codes. The language models have to beat it."""

from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import MultiLabelBinarizer

from fieldline.dataset import DatasetRow
from fieldline.ingest import SEED

THRESHOLDS = [round(0.1 + 0.05 * i, 2) for i in range(17)]


@dataclass
class Baseline:
    pipeline: Pipeline
    codes: list[str]
    threshold: float = 0.5

    def chances(self, texts: list[str]) -> np.ndarray:
        return self.pipeline.predict_proba(texts)

    def predict(self, text: str) -> list[str]:
        return [c for c, p in zip(self.codes, self.chances([text])[0]) if p >= self.threshold]


def _micro_f1(truth: np.ndarray, guess: np.ndarray) -> float:
    total = truth.sum() + guess.sum()
    return float(2 * (truth & guess).sum() / total) if total else 1.0


def train_baseline(train: list[DatasetRow], tune: list[tuple[str, list[str]]]) -> Baseline:
    """Learn from FDA codes on training reports. `tune` holds (text, codes) for picking the cut-off."""
    train = [r for r in train if r.fda_codes]
    codes = sorted({c for r in train for c in r.fda_codes})
    encoder = MultiLabelBinarizer(classes=codes)
    pipeline = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=50_000, sublinear_tf=True),
        OneVsRestClassifier(LogisticRegression(solver="liblinear", C=5, random_state=SEED)),
    )
    pipeline.fit([r.narrative for r in train], encoder.fit_transform([r.fda_codes for r in train]))
    model = Baseline(pipeline, codes)
    if tune:
        truth = np.array([[c in wanted for c in codes] for _, wanted in tune])
        chances = model.chances([text for text, _ in tune])
        # ties go to the cut-off nearest 0.5
        model.threshold = max(THRESHOLDS, key=lambda t: (_micro_f1(truth, chances >= t), -abs(t - 0.5)))
    return model
