import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fieldline import cli
from fieldline import schema as s

SAMPLE = Path(__file__).parent.parent / "sample-data"
DETAILS = sorted((SAMPLE / "reports").glob("*.json"))


def load(path):
    return json.loads(path.read_text())


@pytest.mark.parametrize(
    "name,model",
    [("config", s.Config), ("meta", s.Meta), ("metrics", s.Metrics), ("board", s.Board)],
)
def test_sample_file_parses(name, model):
    model.model_validate(load(SAMPLE / f"{name}.json"))


def test_rows_match_details():
    rows = [s.ReportRow.model_validate(r) for r in load(SAMPLE / "reports.json")]
    assert {r.id for r in rows} == {p.stem for p in DETAILS}
    assert load(SAMPLE / "meta.json")["report_count"] == len(rows)


@pytest.mark.parametrize("path", DETAILS, ids=lambda p: p.stem)
def test_detail_parses_and_quotes_match(path):
    d = s.ReportDetail.model_validate(load(path))
    if d.extraction is None:
        assert d.extraction_error
        return
    for q in d.extraction.quotes():
        assert s.utf16_slice(d.narrative, q.start, q.end) == q.text


def test_utf16_slice_counts_like_javascript():
    assert s.utf16_slice("😀AB", 2, 3) == "A"


def test_wrong_quote_position_is_rejected():
    raw = load(SAMPLE / "reports" / "10001074.json")
    raw["extraction"]["cause"]["quote"]["start"] += 1
    with pytest.raises(ValidationError, match="quote"):
        s.ReportDetail.model_validate(raw)


def test_unknown_code_component_and_field_are_rejected():
    good = load(SAMPLE / "reports" / "10001074.json")["extraction"]
    for change in (
        lambda e: e["problem_codes"][0].update(code="Exploded"),
        lambda e: e["component"].update(value="flux_capacitor"),
        lambda e: e["outcome"].update(value=None),
        lambda e: e.update(confidence=0.9),
    ):
        bad = copy.deepcopy(good)
        change(bad)
        with pytest.raises(ValidationError):
            s.Extraction.model_validate(bad)


def test_constants_match_meta():
    meta = load(SAMPLE / "meta.json")
    assert list(s.CODES) == meta["code_list"]
    assert list(s.COMPONENTS) == meta["components"]
    assert list(s.OUTCOMES) == meta["outcomes"]


def test_correction_rules():
    s.Correction(report_id="1", action="approve", changes={}, note="")
    s.Correction(report_id="1", action="correct", changes={"component": None}, note="")
    with pytest.raises(ValidationError):
        s.Correction(report_id="1", action="approve", changes={"cause": "x"}, note="")
    with pytest.raises(ValidationError):
        s.Correction(report_id="1", action="correct", changes={"problem_codes": ["Exploded"]}, note="")


def test_cli_checks_a_site_folder(tmp_path, capsys):
    assert cli.main(["check", str(SAMPLE)]) == 0
    assert "9 reports" in capsys.readouterr().out
    assert cli.main(["check", str(tmp_path)]) == 1
