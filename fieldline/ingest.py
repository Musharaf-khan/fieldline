"""Download a balanced sample of FDA infusion pump reports and clean it."""

import calendar
import json
import random
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel

from fieldline.schema import CODES

URL = "https://api.fda.gov/device/event.json"
SEED = 20261227
PRODUCT_CODE = "FRN"
PAGE = 100
MAX_SKIP = 25_000  # openFDA refuses larger offsets
TRIES = 4
PAUSE = 0.3  # stays under openFDA's 240 requests a minute
MIN_CHARS = 40
DESCRIPTION = "Description of Event or Problem"

MAKERS = {
    "carefusion": ("carefusion",),
    "baxter": ("baxter",),
    "smiths": ("smiths",),
    "hospira_icu": ("hospira", "icu"),
}
GROUPS = (*MAKERS, "other")

# These say nothing about what went wrong, so they are not useful labels.
UNINFORMATIVE = {
    "Insufficient Device Problem Information",
    "No Apparent Adverse Event",
    "Appropriate Device Problem Term/Code Not Available",
}


class CleanReport(BaseModel):
    id: str
    report_number: str
    date_received: date
    manufacturer: str
    brand: str
    event_type: str
    narrative: str
    fda_codes: list[str]


class Rejected(BaseModel):
    id: str | None
    reason: str


@dataclass
class FetchStats:
    rows: int = 0
    requests: int = 0


@dataclass
class CleanSummary:
    kept: int = 0
    rejected: Counter = field(default_factory=Counter)


def all_cells() -> list[tuple[str, str]]:
    return [(f"{y}Q{q}", g) for y in range(2012, 2026) for q in range(1, 5) for g in GROUPS]


def build_query(quarter: str, group: str) -> str:
    year, last = int(quarter[:4]), int(quarter[-1]) * 3
    name = "device.manufacturer_d_name:"
    parts = [
        f"device.device_report_product_code:{PRODUCT_CODE}",
        f"date_received:[{year}{last - 2:02}01 TO {year}{last:02}{calendar.monthrange(year, last)[1]}]",
    ]
    excluded = ["medtronic"]
    if group == "other":
        excluded += [w for words in MAKERS.values() for w in words]
    else:
        parts.append("(" + " OR ".join(name + w for w in MAKERS[group]) + ")")
    return " AND ".join(parts) + "".join(f" AND NOT {name}{w}" for w in excluded)


def _get(client: httpx.Client, params: dict, stats: FetchStats, sleep) -> dict | None:
    """Return the response, or None when nothing matches."""
    for attempt in range(TRIES):
        sleep(PAUSE if attempt == 0 else 5 * 2**attempt)
        stats.requests += 1
        try:
            response = client.get(URL, params=params)
        except httpx.TransportError:
            if attempt == TRIES - 1:
                raise
            continue
        if response.status_code == 404:
            return None
        retryable = response.status_code == 429 or response.status_code >= 500
        if not retryable or attempt == TRIES - 1:
            response.raise_for_status()
            return response.json()


def _slim(row: dict) -> dict:
    """Keep only what cleaning needs; full rows are several times larger."""
    keys = ("mdr_report_key", "report_number", "date_received", "event_type", "product_problems")
    device = ("brand_name", "manufacturer_d_name", "device_report_product_code")
    return {
        **{k: row.get(k) for k in keys},
        "mdr_text": [
            {k: t.get(k) for k in ("text_type_code", "text")} for t in row.get("mdr_text") or []
        ],
        "device": [{k: d.get(k) for k in device} for d in row.get("device") or []],
    }


def fetch_sample(out: Path, client: httpx.Client, cells=None, sleep=time.sleep) -> FetchStats:
    """Save one page per quarter and maker group. Finished pages are not fetched again."""
    stats = FetchStats()
    folder = out / "raw"
    folder.mkdir(parents=True, exist_ok=True)
    for quarter, group in cells or all_cells():
        path = folder / f"{quarter}_{group}.json"
        if path.exists():
            stats.rows += len(json.loads(path.read_text())["rows"])
            continue
        query = build_query(quarter, group)
        first = _get(client, {"search": query, "limit": 1}, stats, sleep)
        total = first["meta"]["results"]["total"] if first else 0
        offset, rows = 0, []
        if total:
            rng = random.Random(f"{SEED}-{quarter}-{group}")
            offset = rng.randint(0, max(0, min(total - PAGE, MAX_SKIP)))
            page = _get(client, {"search": query, "limit": PAGE, "skip": offset}, stats, sleep)
            rows = [_slim(r) for r in page["results"]] if page else []
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps({"total": total, "offset": offset, "rows": rows}))
        partial.rename(path)
        stats.rows += len(rows)
    return stats


def clean(raw: dict) -> CleanReport | Rejected:
    key = raw.get("mdr_report_key")
    if not key:
        return Rejected(id=None, reason="no_id")
    try:
        received = datetime.strptime(raw.get("date_received") or "", "%Y%m%d").date()
    except ValueError:
        return Rejected(id=key, reason="bad_date")
    texts = [t.get("text") or "" for t in raw.get("mdr_text") or [] if t.get("text_type_code") == DESCRIPTION]
    narrative = " ".join(dict.fromkeys(" ".join(t.split()) for t in texts)).strip()
    if not narrative:
        return Rejected(id=key, reason="no_description")
    if len(narrative) < MIN_CHARS:
        return Rejected(id=key, reason="too_short")
    devices = raw.get("device") or [{}]
    device = next((d for d in devices if d.get("device_report_product_code") == PRODUCT_CODE), devices[0])
    problems = [p for p in raw.get("product_problems") or [] if p and p not in UNINFORMATIVE]
    return CleanReport(
        id=key,
        report_number=raw.get("report_number") or "",
        date_received=received,
        manufacturer=(device.get("manufacturer_d_name") or "").strip() or "Unknown",
        brand=(device.get("brand_name") or "").strip() or "Unknown",
        event_type=(raw.get("event_type") or "unknown").strip().lower(),
        narrative=narrative,
        fda_codes=list(dict.fromkeys(p if p in CODES else "Other" for p in problems)),
    )


def clean_all(out: Path) -> CleanSummary:
    summary, seen = CleanSummary(), set()
    with (out / "clean.jsonl").open("w") as good, (out / "rejected.jsonl").open("w") as bad:
        for path in sorted((out / "raw").glob("*.json")):
            for row in json.loads(path.read_text())["rows"]:
                result = clean(row)
                if isinstance(result, CleanReport) and result.id in seen:
                    result = Rejected(id=result.id, reason="duplicate_id")
                if isinstance(result, Rejected):
                    summary.rejected[result.reason] += 1
                    bad.write(result.model_dump_json() + "\n")
                else:
                    seen.add(result.id)
                    summary.kept += 1
                    good.write(result.model_dump_json() + "\n")
    return summary
