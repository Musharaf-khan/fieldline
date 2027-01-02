import json
import shutil
import socket
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from test_evaluate import answer
from test_search import FakeModels

from fieldline.api import create_site_app

SAMPLE = Path(__file__).parent.parent / "sample-data"
GOOD = {"report_id": "2393516", "action": "correct", "changes": {"component": "display"}, "note": ""}
TEXT = "THE KEYPAD DID NOT RESPOND WHEN PRESSED"


def client(tmp_path, env=None, transport=None, site=SAMPLE, ui=None):
    app = create_site_app(site, tmp_path / "corrections.jsonl", ui=ui, models=FakeModels(), env=env or {}, transport=transport)
    return TestClient(app, base_url="http://127.0.0.1")


def test_data_files_are_served(tmp_path):
    c = client(tmp_path)
    for name in ("meta.json", "metrics.json", "board.json", "drill.json"):
        assert c.get(f"/data/{name}").json() == json.loads((SAMPLE / name).read_text())
    assert len(c.get("/data/reports.json").json()) == 9
    assert c.get("/data/reports/2393516.json").json()["report_number"] == "6000001-2011-43043"


def test_config_says_local_and_live_only_with_a_model(tmp_path):
    assert client(tmp_path).get("/data/config.json").json() == {
        "mode": "local", "features": {"board": True, "live": False}, "live": {"kind": "none", "url": None}}
    config = client(tmp_path, {"MODEL_URL": "http://127.0.0.1:1/v1"}).get("/data/config.json").json()
    assert config["live"] == {"kind": "api", "url": "./api/extract"} and config["features"]["live"]


@pytest.mark.parametrize("path", [
    "/data/../pyproject.toml", "/data/..%2fpyproject.toml", "/data/%2e%2e/pyproject.toml",
    "/data/reports/../meta.json/x", "/data/reports/..%2f..%2fpyproject.toml", "/data/nope.json", "/data/reports/1.json",
])
def test_other_paths_are_not_found(tmp_path, path):
    assert client(tmp_path).get(path).status_code == 404


def test_a_broken_site_folder_is_refused_at_startup(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(SAMPLE, site)
    (site / "meta.json").write_text("{}")
    with pytest.raises(ValueError):
        client(tmp_path, site=site)


def test_corrections_are_saved_apart_and_change_the_status(tmp_path):
    c = client(tmp_path)
    before = c.get("/data/reports/2393516.json").json()
    assert c.post("/api/corrections", json=GOOD).status_code == 204
    c.post("/api/corrections", json={"report_id": "2393569", "action": "approve", "changes": {}, "note": ""})
    saved = [json.loads(x) for x in (tmp_path / "corrections.jsonl").read_text().splitlines()]
    assert saved[0].pop("saved_at")
    assert saved[0] == GOOD  # only the changed field, not the defaults
    for again in (c, client(tmp_path)):
        assert again.get("/data/reports/2393516.json").json() == {**before, "review_status": "corrected"}
        status = {r["id"]: r["review_status"] for r in again.get("/data/reports.json").json()}
        assert status["2393516"] == "corrected" and status["2393569"] == "approved"


@pytest.mark.parametrize("change,code", [
    ({"changes": {"problem_codes": ["Exploded"]}}, 422),
    ({"changes": {"component": "wheel"}}, 422),
    ({"changes": {"surprise": 1}}, 422),
    ({"action": "approve"}, 422),
    ({"report_id": "1"}, 404),
    ({"report_id": "18423574", "action": "approve", "changes": {}}, 422),  # there is no answer to approve
    ({"note": "x" * 25_000}, 413),
])
def test_bad_corrections_are_refused(tmp_path, change, code):
    assert client(tmp_path).post("/api/corrections", json={**GOOD, **change}).status_code == code
    assert not (tmp_path / "corrections.jsonl").exists()


def test_large_bodies_are_refused_without_a_stated_length(tmp_path):
    def chunks():
        for _ in range(100):
            yield b"x" * 1000

    assert client(tmp_path).post("/api/corrections", content=chunks()).status_code == 413


@pytest.mark.parametrize("path", ["/api/corrections", "/api/extract"])
def test_other_websites_are_refused(tmp_path, path):
    c = client(tmp_path)
    assert c.post(path, json=GOOD, headers={"origin": "https://evil.example"}).status_code == 403
    assert c.get("/data/meta.json", headers={"host": "evil.example"}).status_code == 400


def model(reply, seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        return reply(request)

    return httpx.MockTransport(handle)


def said(text):
    return lambda _: httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


URL = {"MODEL_URL": "http://127.0.0.1:9/v1", "MODEL_NAME": "qwen3:1.7b"}


def test_extract_without_a_model_is_unavailable(tmp_path):
    assert client(tmp_path).post("/api/extract", json={"text": TEXT}).status_code == 503


def test_extract_returns_a_checked_answer(tmp_path):
    seen = []
    c = client(tmp_path, URL, model(said(answer([], "keypad", quote="KEYPAD")), seen))
    body = c.post("/api/extract", json={"text": TEXT}).json()
    assert body["extraction"]["component"]["value"] == "keypad" and body["extraction_error"] is None
    sent = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://127.0.0.1:9/v1/chat/completions"
    assert sent["model"] == "qwen3:1.7b" and sent["temperature"] == 0 and TEXT in sent["messages"][-1]["content"]


def test_extract_reports_an_unusable_answer(tmp_path):
    body = client(tmp_path, URL, model(said("no idea"))).post("/api/extract", json={"text": TEXT}).json()
    assert body == {"extraction": None, "extraction_error": "invalid_json"}


def test_thinking_text_is_ignored(tmp_path):
    reply = "<think>maybe {this}</think>" + answer([], "keypad")
    assert client(tmp_path, URL, model(said(reply))).post("/api/extract", json={"text": TEXT}).json()["extraction"]


@pytest.mark.parametrize("reply", [
    lambda _: httpx.Response(500), lambda _: httpx.Response(200, text="hi"), lambda _: httpx.Response(200, json={"choices": []}),
    lambda _: httpx.Response(302, headers={"location": "https://outside.example"}),
])
def test_a_failing_model_is_unavailable_and_redirects_are_not_followed(tmp_path, reply):
    seen = []
    assert client(tmp_path, URL, model(reply, seen)).post("/api/extract", json={"text": TEXT}).status_code == 503
    assert len(seen) == 1


@pytest.mark.parametrize("text,code", [("short", 422), ("x" * 4001, 422), (" " * 50, 422), (7, 422), ("x" * 30_000, 413)])
def test_extract_checks_the_text(tmp_path, text, code):
    assert client(tmp_path, URL, model(said("{}"))).post("/api/extract", json={"text": text}).status_code == code


@pytest.mark.parametrize("url", ["https://api.example.com/v1", "http://10.0.0.5/v1", "http://localhost.evil.example/v1", "http://127.0.0.1@evil.example/v1", "ftp://127.0.0.1"])
def test_local_only_refuses_outside_models(tmp_path, url):
    with pytest.raises(ValueError, match="LOCAL_ONLY"):
        client(tmp_path, {"LOCAL_ONLY": "1", "MODEL_URL": url})


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434/v1", "http://localhost:11434/v1", "http://[::1]:11434/v1"])
def test_local_only_allows_this_computer(tmp_path, url):
    client(tmp_path, {"LOCAL_ONLY": "1", "MODEL_URL": url})


def test_local_only_works_with_the_network_blocked(tmp_path, monkeypatch):
    def blocked(*_a, **_k):
        raise AssertionError("tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    c = client(tmp_path, {"LOCAL_ONLY": "1"})
    assert c.get("/data/meta.json").status_code == 200
    assert c.get("/api/search", params={"q": "damaged pole clamp"}).json()[0]["id"] == "2393516"
    assert c.post("/api/corrections", json=GOOD).status_code == 204


def test_search_limits_and_missing_models(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/search", params={"q": "zxqv"}).json() == []
    assert c.get("/api/search", params={"q": "x" * 501}).status_code == 422
    assert c.get("/api/search").status_code == 422


def test_search_says_when_its_models_are_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeModels, "passages", lambda *_: (_ for _ in ()).throw(OSError("no model")))
    assert client(tmp_path).get("/api/search", params={"q": "pole clamp"}).status_code == 503


def test_screen_is_served_when_built(tmp_path):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<p>screen</p>")
    c = client(tmp_path, ui=ui)
    assert "screen" in c.get("/").text and c.get("/data/meta.json").json()["sample"]
    assert "default-src 'self'" in c.get("/").headers["content-security-policy"]
    assert client(tmp_path).get("/").status_code == 404
