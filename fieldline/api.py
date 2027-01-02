"""Local web apps. They are meant for this computer only."""

import ipaddress
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fieldline import labels, search
from fieldline.dataset import GOLDEN, DatasetRow, golden_order
from fieldline.export import check_site
from fieldline.extract import build_messages, parse_output
from fieldline.schema import Correction

FIRST_BATCH = 100  # enough test labels to launch stage 1
LOCAL_HOSTS = ["127.0.0.1", "localhost"]
MAX_BODY = 20_000
MIN_TEXT, MAX_TEXT = 20, 4_000
MODEL_TIMEOUT = 80  # the screen gives up after 90 seconds
POLICY = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"


def _new_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)
    return app


def _refuse_other_sites(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403)


async def _json_body(request: Request) -> bytes:
    _refuse_other_sites(request)
    body = b""
    async for piece in request.stream():
        body += piece
        if len(body) > MAX_BODY:
            raise HTTPException(413, "That is too long.")
    return body


def _on_this_computer(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        return False


def _load_corrections(path: Path) -> dict[str, str]:
    """Latest review status per report. A line cut short by a crash is ignored."""
    found = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            entry = json.loads(line)
            found[entry["report_id"]] = "approved" if entry["action"] == "approve" else "corrected"
        except (ValueError, KeyError, TypeError):
            continue
    return found


def create_site_app(site: Path, corrections: Path, ui: Path | None = None, models=None, env=os.environ, transport=None) -> FastAPI:
    """The analyst screen with search, saved corrections and, if a model is set, live extraction."""
    check_site(site)
    local_only = env.get("LOCAL_ONLY") == "1"
    model_url = env.get("MODEL_URL", "").rstrip("/")
    if local_only and model_url and not _on_this_computer(model_url):
        raise ValueError("LOCAL_ONLY is on, so MODEL_URL must be an address on this computer.")
    models = models or search.Models(offline=local_only)

    files = {n: json.loads((site / f"{n}.json").read_text())
             for n in ("config", "meta", "metrics", "reports", "board", "drill") if (site / f"{n}.json").exists()}
    details = {r["id"]: json.loads((site / "reports" / f"{r['id']}.json").read_text()) for r in files["reports"]}
    files["config"] = {
        "mode": "local", "features": {"board": files["config"]["features"]["board"], "live": bool(model_url)},
        "live": {"kind": "api", "url": "./api/extract"} if model_url else {"kind": "none", "url": None},
    }
    status = _load_corrections(corrections)
    index, lock = None, threading.Lock()

    def run_search(query: str) -> list[search.Hit]:
        nonlocal index
        with lock:  # one at a time, so a burst cannot overload a small computer
            if index is None:
                rows = [SimpleNamespace(id=d["id"], narrative=d["narrative"], copy_group=n)
                        for n, d in enumerate(details.values())]
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "search.db"
                    search.build_index(rows, path, models)
                    index = search.Index(path, models, in_memory=True)
            return index.search(query)

    app = _new_app()

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def fresh(data) -> JSONResponse:
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    def with_status(report: dict) -> dict:
        return {**report, "review_status": status.get(report["id"], report["review_status"])}

    @app.get("/data/{name}.json")
    def data_file(name: str):
        if name not in files:
            raise HTTPException(404)
        return fresh([with_status(r) for r in files[name]] if name == "reports" else files[name])

    @app.get("/data/reports/{report_id}.json")
    def report_file(report_id: str):
        if report_id not in details:
            raise HTTPException(404)
        return fresh(with_status(details[report_id]))

    @app.get("/data/{rest:path}")
    def nothing_else(rest: str):
        raise HTTPException(404)

    @app.get("/api/search")
    def find(q: str = Query(max_length=500)):
        try:
            hits = run_search(q)
        except Exception as error:  # the model library raises many kinds when a download is missing
            raise HTTPException(503, "Search is not available: its models could not be loaded.") from error
        return [vars(h) for h in hits]

    @app.post("/api/corrections", status_code=204)
    async def correct(request: Request):
        try:
            correction = Correction.model_validate_json(await _json_body(request))
        except ValidationError as error:
            raise HTTPException(422, error.errors()[0]["msg"]) from error
        report = details.get(correction.report_id)
        if report is None:
            raise HTTPException(404)
        if correction.action == "approve" and report["extraction"] is None:
            raise HTTPException(422, "There is no answer to approve.")
        entry = {**correction.model_dump(exclude_unset=True), "saved_at": labels.now()}
        labels.append_line(corrections, json.dumps(entry))
        status[correction.report_id] = "approved" if correction.action == "approve" else "corrected"
        return Response(status_code=204)

    @app.post("/api/extract")
    async def extract(request: Request):
        body = await _json_body(request)
        if not model_url:
            raise HTTPException(503, "Live extraction is switched off.")
        try:
            text = json.loads(body)["text"]
        except (ValueError, KeyError, TypeError) as error:
            raise HTTPException(422, "Send the report as text.") from error
        if not isinstance(text, str) or len(text.strip()) < MIN_TEXT or len(text) > MAX_TEXT:
            raise HTTPException(422, f"The text must have {MIN_TEXT} to {MAX_TEXT} characters.")
        key = env.get("MODEL_API_KEY")
        try:
            # trust_env=False: a proxy setting must not send reports somewhere else
            async with httpx.AsyncClient(timeout=MODEL_TIMEOUT, trust_env=False, transport=transport) as http:
                reply = await http.post(
                    f"{model_url}/chat/completions",
                    headers={"Authorization": f"Bearer {key}"} if key else {},
                    json={"model": env.get("MODEL_NAME", "qwen3:1.7b"), "messages": build_messages(text),
                          "temperature": 0, "max_tokens": 700},
                )
            if reply.status_code != 200:
                raise ValueError(f"model returned {reply.status_code}")
            raw = reply.json()["choices"][0]["message"]["content"]
            answer = re.sub(r"^\s*<think>.*?</think>", "", raw, flags=re.S)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise HTTPException(503, "The model is not answering.") from error
        result = parse_output(answer, text)
        return {"extraction": result.extraction and result.extraction.model_dump(), "extraction_error": result.error}

    if ui:
        app.mount("/", StaticFiles(directory=ui, html=True))
    return app


def create_app(data: Path, labels_path: Path, drafts_path: Path | None = None) -> FastAPI:
    """The page for labelling reports by hand."""
    app = _new_app()

    rows = [DatasetRow.model_validate_json(x) for x in (data / "dataset.jsonl").open()]
    order = golden_order(rows)
    texts = {r.id: r.narrative for r in rows if r.label_rank is not None}
    sets = {"practice": order[GOLDEN:], "test": order[:FIRST_BATCH], "extra": order[FIRST_BATCH:GOLDEN]}
    saved = labels.load_labels(labels_path)
    drafts = labels.load_drafts(drafts_path)

    def draft_for(report_id: str):
        """The draft still waiting to be checked, if any."""
        return None if report_id in saved else drafts.get(report_id)

    def show(group: str, report_id: str, form: dict, error: str = "", status: int = 200) -> HTMLResponse:
        ids = sets[group]
        at = ids.index(report_id)
        page = labels.label_page(
            group, report_id, texts[report_id], sum(i in saved for i in ids), len(ids), form,
            ids[at - 1] if at else None, error, draft_for(report_id),
        )
        return HTMLResponse(page, status_code=status, headers={"Cache-Control": "no-store"})

    @app.get("/label")
    def get_label(set: str = "test", id: str | None = None):
        if set not in sets or (id and id not in sets[set]):
            raise HTTPException(404)
        ids = sets[set]
        report_id = id or next((i for i in ids if i not in saved), None)
        if report_id is None:
            return HTMLResponse(labels.done_page(set, len(ids), ids[-1] if ids else None))
        known = saved.get(report_id) or draft_for(report_id)
        return show(set, report_id, labels.label_to_form(known) if known else {})

    @app.post("/label")
    async def post_label(request: Request):
        _refuse_other_sites(request)
        form = parse_qs((await request.body()).decode(), keep_blank_values=True)
        group, report_id = form.get("set", [""])[0], form.get("report_id", [""])[0]
        if report_id not in sets.get(group, []):
            raise HTTPException(404)
        try:
            label = labels.form_to_label(form)
        except ValidationError as error:
            return show(group, report_id, form, error.errors()[0]["msg"], 422)
        except ValueError as error:
            return show(group, report_id, form, str(error), 422)
        label.source = saved[report_id].source if report_id in saved else "checked" if draft_for(report_id) else "hand"
        labels.append_label(labels_path, label)
        saved[report_id] = label
        return RedirectResponse(f"/label?set={group}", status_code=303)

    return app
