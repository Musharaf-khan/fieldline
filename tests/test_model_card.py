"""The model card is published on its own, so its numbers must match the measured ones."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
CARD = (ROOT / "docs" / "model-card.md").read_text()


def load(name):
    return json.loads((ROOT / "results" / name).read_text())


def test_scores_match_the_results():
    rows = {"small": "| Qwen3-1.7B, untrained |", "trained": "| **This model** |", "reference": "| Qwen3-8B, 4-bit |"}
    fields = ("problem_codes", "component", "outcome", "quote_exact", "valid_output")
    systems = {s["id"]: s["scores"] for s in load("metrics.json")["systems"]}
    for key, start in rows.items():
        cells = [f"{x['value']:.0%} ({x['low'] * 100:.0f} to {x['high'] * 100:.0f})" for x in (systems[key][f] for f in fields)]
        assert f"{start} {' | '.join(cells)} |" in CARD


def test_counts_and_settings_match():
    systems = load("details.json")["systems"]
    passed = [systems[k]["hard_cases_passed"] for k in ("trained", "reference", "small")]
    assert "passes {}, Qwen3-8B passes {} and the untrained model {}.".format(*passed) in CARD
    causes, made = systems["trained"]["causes"], load("trained-model.json")
    assert f"Only {causes['stated']} of the 100" in CARD
    assert f"found {causes['found']} of the {causes['stated']} and invented {causes['invented']}" in CARD
    assert made["adapter_sha256"] == systems["trained"]["revision"] and made["adapter_sha256"] in CARD
    assert made["base_revision"] in CARD and f"{made['steps']} steps" in CARD
    assert f"{made['examples']:,} to train on and {made['held_out']} held out" in CARD
    assert f"{made['loss_before']:.3f} before, {made['loss_after']:.3f} after" in CARD


def test_labels_are_described_the_same_way_as_the_scores():
    labels = load("details.json")["labels"]
    assert labels["ai_only"] == 100, "People have checked labels now: update the model card"
    assert "wrote all 100 test labels" in CARD and "include no human check" in CARD
