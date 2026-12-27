"""Local web app. It is meant for this computer only."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fieldline import labels
from fieldline.dataset import GOLDEN, DatasetRow, golden_order

FIRST_BATCH = 100  # enough test labels to launch stage 1
LOCAL_HOSTS = ["127.0.0.1", "localhost"]


def create_app(data: Path, labels_path: Path) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)

    rows = [DatasetRow.model_validate_json(x) for x in (data / "dataset.jsonl").open()]
    order = golden_order(rows)
    texts = {r.id: r.narrative for r in rows if r.label_rank is not None}
    sets = {"practice": order[GOLDEN:], "test": order[:FIRST_BATCH], "extra": order[FIRST_BATCH:GOLDEN]}
    saved = labels.load_labels(labels_path)

    def show(group: str, report_id: str, form: dict, error: str = "", status: int = 200) -> HTMLResponse:
        ids = sets[group]
        at = ids.index(report_id)
        page = labels.label_page(
            group, report_id, texts[report_id], sum(i in saved for i in ids), len(ids), form,
            ids[at - 1] if at else None, error,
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
        return show(set, report_id, labels.label_to_form(saved[report_id]) if report_id in saved else {})

    @app.post("/label")
    async def post_label(request: Request):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            raise HTTPException(403)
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
        labels.append_label(labels_path, label)
        saved[report_id] = label
        return RedirectResponse(f"/label?set={group}", status_code=303)

    return app
