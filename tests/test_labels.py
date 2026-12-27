import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from fieldline import labels as lb
from fieldline.api import create_app
from fieldline.dataset import DatasetRow
from fieldline.extract import COMPONENT_HELP

GOOD = {"problem_codes": ["Crack", "Break"], "component": "housing", "outcome": "no_harm", "cause": "no"}


@pytest.fixture
def data(tmp_path):
    rows = [
        DatasetRow(
            id=str(i), report_number=f"SECRETNUM{i}", date_received="2023-01-01", manufacturer="M", brand="B",
            event_type="injury", narrative=f"NARRATIVE {i} <img src=x onerror=alert(1)>", fda_codes=["Corroded"],
            maker="M", maker_group="other", copy_group=i, copy_count=1, label_rank=249 - i,
            split="golden" if 249 - i < 200 else "tune",
        )
        for i in range(250)
    ]
    (tmp_path / "dataset.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in rows))
    return tmp_path


def client(data):
    app = create_app(data, data / "labels.jsonl")
    return TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)


def post(c, report_id, group="test", **changes):
    form = {k: v for k, v in {**GOOD, **changes}.items() if v is not None}
    return c.post("/label", data={"report_id": report_id, "set": group, "action": "save", **form})


def saved(data):
    path = data / "labels.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_page_shows_the_text_safely_and_hides_every_answer(data):
    page = client(data).get("/label?set=test").text
    assert "NARRATIVE 249 &lt;img" in page and "<img" not in page
    for hint in ("SECRETNUM", "injury</", "fda_codes"):
        assert hint not in page
    assert " checked" not in page


def test_sets_follow_the_labelling_order(data):
    c = client(data)
    assert "NARRATIVE 249 " in c.get("/label?set=test").text
    assert "NARRATIVE 149 " in c.get("/label?set=extra").text
    assert "NARRATIVE 49 " in c.get("/label?set=practice").text
    assert c.get("/label?set=nope").status_code == 404


def test_saving_moves_on_and_restarting_resumes(data):
    c = client(data)
    r = post(c, "249")
    assert r.status_code == 303
    assert "NARRATIVE 248 " in c.get(r.headers["location"]).text
    page = client(data).get("/label?set=test").text
    assert "NARRATIVE 248 " in page and "1 of 100" in page


def test_saved_label_has_the_chosen_values(data):
    post(client(data), "249")
    row = saved(data)[0]
    assert row.pop("labelled_at")
    assert row == {
        "report_id": "249", "problem_codes": ["Crack", "Break"], "component": "housing",
        "outcome": "no_harm", "cause_stated": False, "skipped_reason": None, "source": "hand",
    }


def test_no_problem_and_not_stated_are_explicit_choices(data):
    assert post(client(data), "249", problem_codes=["none"], component="not_stated", cause="yes").status_code == 303
    row = saved(data)[0]
    assert (row["problem_codes"], row["component"], row["cause_stated"]) == ([], None, True)


@pytest.mark.parametrize("change,message", [
    ({"problem_codes": None}, "Choose at least one problem"),
    ({"problem_codes": ["none", "Crack"]}, "No device problem"),
    ({"component": None}, "Choose the component"),
    ({"outcome": None}, "Choose what happened"),
    ({"cause": None}, "Say whether"),
    ({"problem_codes": ["Exploded"]}, "not an allowed value"),
])
def test_incomplete_answers_are_refused_and_kept_on_screen(data, change, message):
    r = post(client(data), "249", **change)
    assert r.status_code == 422 and message in r.text and "NARRATIVE 249 " in r.text
    assert saved(data) == []
    if "outcome" not in change:
        assert 'value="no_harm" checked' in r.text


def test_relabelling_keeps_history_and_latest_wins(data):
    c = client(data)
    post(c, "249")
    page = c.get("/label?set=test&id=249").text
    assert 'value="Crack" checked' in page and 'value="housing" checked' in page
    post(c, "249", outcome="injury")
    assert len(saved(data)) == 2
    assert lb.load_labels(data / "labels.jsonl")["249"].outcome == "injury"


def test_skipping_needs_a_reason(data):
    c = client(data)
    form = {"report_id": "249", "set": "test", "action": "skip"}
    assert c.post("/label", data={**form, "skipped_reason": " "}).status_code == 422
    assert c.post("/label", data={**form, "skipped_reason": "Unreadable"}).status_code == 303
    assert saved(data)[0]["skipped_reason"] == "Unreadable"
    assert "NARRATIVE 248 " in c.get("/label?set=test").text


def test_finished_set_says_so(data):
    c = client(data)
    for i in range(150, 250):
        post(c, str(i))
    page = c.get("/label?set=test").text
    assert "All 100" in page and "NARRATIVE" not in page


def test_reports_outside_the_set_cannot_be_labelled(data):
    assert post(client(data), "49").status_code == 404
    assert post(client(data), "99999").status_code == 404


def test_other_websites_cannot_post_or_read(data):
    c = client(data)
    assert c.get("/label", headers={"host": "evil.example"}).status_code == 400
    r = c.post("/label", data={"report_id": "249", "set": "test", "action": "save", **GOOD},
               headers={"origin": "https://evil.example"})
    assert r.status_code == 403 and saved(data) == []


def test_a_half_written_line_does_not_damage_the_next_label(data):
    c = client(data)
    post(c, "249")
    with (data / "labels.jsonl").open("a") as f:
        f.write('{"report_id": "248", "prob')
    post(client(data), "247")
    assert set(lb.load_labels(data / "labels.jsonl")) == {"249", "247"}


def test_label_rules():
    base = dict(report_id="1", problem_codes=[], component=None, outcome="no_harm", cause_stated=False)
    lb.Label(**base)
    with pytest.raises(ValidationError):
        lb.Label(**{**base, "problem_codes": ["Crack", "Crack"]})
    with pytest.raises(ValidationError):
        lb.Label(**{**base, "skipped_reason": ""})


def test_page_explains_the_parts_like_the_prompt(data):
    page = client(data).get("/label?set=test").text
    for text in COMPONENT_HELP.values():
        assert text in page
    assert "or only says" in page


@pytest.fixture
def drafted(data):
    draft = {"report_id": "249", "problem_codes": ["Crack"], "component": None, "outcome": "no_harm",
             "cause_stated": False, "note": "Is <it> a crack?"}
    (data / "drafts.jsonl").write_text(json.dumps(draft) + "\n")
    return TestClient(create_app(data, data / "labels.jsonl", data / "drafts.jsonl"), base_url="http://127.0.0.1")


def test_a_draft_is_shown_filled_in_and_clearly_marked(drafted, data):
    page = drafted.get("/label?id=249").text
    assert 'value="Crack" checked' in page and 'value="no_harm" checked' in page
    assert "drafted by AI" in page and "Is &lt;it&gt; a crack?" in page
    assert not (data / "labels.jsonl").exists()  # a draft alone is never a label


def test_a_checked_draft_is_recorded_as_checked_not_by_hand(drafted, data):
    post(drafted, "249", source="hand")  # the browser can't claim otherwise
    post(drafted, "248")
    found = lb.load_labels(data / "labels.jsonl")
    assert (found["249"].source, found["248"].source) == ("checked", "hand")


def test_a_saved_label_is_shown_instead_of_its_draft(drafted):
    post(drafted, "249", problem_codes="Break")
    page = drafted.get("/label?id=249").text
    assert 'value="Break" checked' in page and 'value="Crack" checked' not in page


def test_an_existing_hand_label_stays_by_hand_when_edited(drafted, data):
    lb.append_label(data / "labels.jsonl", lb.Label(
        report_id="249", problem_codes=[], component=None, outcome="no_harm", cause_stated=False))
    client = TestClient(create_app(data, data / "labels.jsonl", data / "drafts.jsonl"), base_url="http://127.0.0.1")
    assert "drafted by AI" not in client.get("/label?id=249").text
    post(client, "249")
    assert lb.load_labels(data / "labels.jsonl")["249"].source == "hand"
