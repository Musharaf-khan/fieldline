import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from fieldline import extract as x

KAGGLE = Path(__file__).parent.parent / "kaggle"
sys.path.insert(0, str(KAGGLE))
spec = importlib.util.spec_from_file_location("train", KAGGLE / "train.py")
train = importlib.util.module_from_spec(spec)
spec.loader.exec_module(train)
run_extract = train.run_extract

ANSWER = '{"problem_codes": []}'


class Letters:
    """A stand-in tokenizer: one token per character."""

    eos_token = "$"

    def apply_chat_template(self, messages, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and add_generation_prompt and not enable_thinking
        return "|".join(m["content"] for m in messages) + ">"

    def __call__(self, text, add_special_tokens):
        assert not add_special_tokens
        return {"input_ids": [ord(c) for c in text]}


def test_only_the_answer_and_its_end_are_learned():
    row = train.encode(Letters(), "PUMP BROKE", ANSWER, limit=100_000)
    text = "".join(map(chr, row["input_ids"]))
    assert text == run_extract.prompt_text(Letters(), x.build_messages("PUMP BROKE")) + ANSWER + "$"
    start = len(text) - len(ANSWER) - 1
    assert row["labels"][:start] == [-100] * start
    assert row["labels"][start:] == row["input_ids"][start:]
    assert row["answer_tokens"] == len(ANSWER) + 1


def test_a_long_example_is_dropped_not_cut():
    size = len(train.encode(Letters(), "PUMP", ANSWER, limit=100_000)["input_ids"])
    assert train.encode(Letters(), "PUMP", ANSWER, limit=size) is not None
    assert train.encode(Letters(), "PUMP", ANSWER, limit=size - 1) is None


def test_trial_includes_the_longest_examples_to_test_memory():
    rows = [{"id": str(i), "narrative": "x" * i, "answer": ANSWER} for i in range(500)]
    chosen = train.trial_rows(rows)
    assert len(chosen) == 100 and len({r["id"] for r in chosen}) == 100
    assert {str(i) for i in range(484, 500)} <= {r["id"] for r in chosen}
    assert chosen == train.trial_rows(rows)


def test_estimate_counts_training_and_checks():
    # 1,000 tokens a second: 2 epochs of 3.6M tokens is 2 hours; 6 checks of 300 at 2 s is 1 hour
    assert train.estimate_hours(3_600_000, 1_000, 300, 2.0) == pytest.approx(3.0)


def adapter(tmp_path, **changes):
    weights = b"weights"
    small = run_extract.MODELS["small"]
    info = {
        "base_name": small.name, "base_revision": small.revision, "prompt_version": x.PROMPT_VERSION,
        "adapter_sha256": hashlib.sha256(weights).hexdigest(), **changes,
    }
    (tmp_path / "adapter_model.safetensors").write_bytes(weights)
    (tmp_path / "base.json").write_text(json.dumps(info))
    return tmp_path


def test_trained_model_is_identified_by_its_weights(tmp_path):
    model = run_extract.trained_model(adapter(tmp_path))
    small = run_extract.MODELS["small"]
    assert (model.base, model.base_revision) == (small.name, small.revision)
    assert model.revision == hashlib.sha256(b"weights").hexdigest() and model.name != small.name
    assert model.adapter == str(tmp_path) and not model.four_bit


@pytest.mark.parametrize("wrong", ["base_name", "base_revision", "prompt_version", "adapter_sha256"])
def test_an_adapter_that_does_not_match_is_refused(tmp_path, wrong):
    with pytest.raises(ValueError, match=wrong):
        run_extract.trained_model(adapter(tmp_path, **{wrong: "other"}))


def test_answers_from_another_adapter_are_redone(tmp_path):
    rows = [{"id": "1", "narrative": "A"}, {"id": "2", "narrative": "B"}]
    out = tmp_path / "o.jsonl"
    old = {"prompt_version": x.PROMPT_VERSION, "revision": "old adapter"}
    out.write_text(json.dumps({"id": "1", **old}) + "\n")
    model = run_extract.trained_model(adapter(tmp_path))
    run_extract.run(rows, lambda batch: ["x"] * len(batch), out, model, batch_size=2)
    saved = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(saved) == 2 and {r["revision"] for r in saved} == {model.revision}
