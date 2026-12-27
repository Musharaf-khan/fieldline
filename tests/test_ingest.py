import json
from datetime import date

import httpx
import pytest

from fieldline import ingest as g

DESC = "Description of Event or Problem"
LONG = "THE PUMP STOPPED DURING AN INFUSION AND SHOWED AN ERROR MESSAGE."


def raw(key="1", text=LONG, problems=("Crack",), **extra):
    return {
        "mdr_report_key": key,
        "report_number": f"R-{key}",
        "date_received": "20200427",
        "event_type": "Malfunction",
        "product_problems": list(problems),
        "mdr_text": [{"text_type_code": DESC, "text": text}],
        "device": [
            {"brand_name": " PUMP ", "manufacturer_d_name": "ACME ", "device_report_product_code": "FRN"}
        ],
        **extra,
    }


def test_clean_keeps_needed_fields():
    r = g.clean(raw())
    assert r == g.CleanReport(
        id="1", report_number="R-1", date_received=date(2020, 4, 27), manufacturer="ACME",
        brand="PUMP", event_type="malfunction", narrative=LONG, fda_codes=["Crack"],
    )


def test_clean_joins_only_descriptions_and_collapses_whitespace():
    r = g.clean(raw(mdr_text=[
        {"text_type_code": DESC, "text": "THE PUMP  STOPPED\nDURING AN INFUSION."},
        {"text_type_code": "Additional Manufacturer Narrative", "text": "EVALUATION PENDING."},
        {"text_type_code": DESC, "text": "NO PATIENT WAS HARMED."},
    ]))
    assert r.narrative == "THE PUMP STOPPED DURING AN INFUSION. NO PATIENT WAS HARMED."


def test_clean_maps_codes():
    r = g.clean(raw(problems=[
        "False Alarm", "Crack", "False Alarm", "Device Inoperable", "Naturally Worn",
        "Insufficient Device Problem Information", "No Apparent Adverse Event",
        "Appropriate Device Problem Term/Code Not Available",
    ]))
    assert r.fda_codes == ["False Alarm", "Crack", "Other"]


def test_clean_uses_the_infusion_pump_device():
    r = g.clean(raw(device=[
        {"brand_name": "TUBING", "manufacturer_d_name": "X", "device_report_product_code": "FPA"},
        {"brand_name": "PUMP", "manufacturer_d_name": "Y", "device_report_product_code": "FRN"},
    ]))
    assert (r.brand, r.manufacturer) == ("PUMP", "Y")


def test_clean_handles_missing_names():
    r = g.clean(raw(device=[{"device_report_product_code": "FRN"}]))
    assert (r.brand, r.manufacturer) == ("Unknown", "Unknown")


@pytest.mark.parametrize("change,reason", [
    ({"mdr_text": [{"text_type_code": "Additional Manufacturer Narrative", "text": LONG}]}, "no_description"),
    ({"mdr_text": None}, "no_description"),
    ({"mdr_text": [{"text_type_code": DESC, "text": "BROKEN."}]}, "too_short"),
    ({"date_received": ""}, "bad_date"),
    ({"mdr_report_key": None}, "no_id"),
])
def test_clean_rejects_with_reason(change, reason):
    result = g.clean({**raw(), **change})
    assert isinstance(result, g.Rejected) and result.reason == reason


class FakeApi:
    """Serves `total` rows per query and records requests."""

    def __init__(self, total=250, script=()):
        self.total, self.script, self.calls = total, list(script), []

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        p = request.url.params
        self.calls.append(p)
        if self.script and (status := self.script.pop(0)) != 200:
            return httpx.Response(status, json={"error": {}})
        if not self.total:
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        skip, limit = int(p.get("skip", 0)), int(p["limit"])
        rows = [raw(str(i)) for i in range(skip, min(skip + limit, self.total))]
        return httpx.Response(200, json={"meta": {"results": {"total": self.total}}, "results": rows})


CELLS = [("2020Q1", "baxter")]


def fetch(api, out, cells=CELLS):
    with api.client() as c:
        return g.fetch_sample(out, c, cells=cells, sleep=lambda s: None)


def test_there_are_280_cells_with_right_dates():
    cells = g.all_cells()
    assert len(cells) == len(set(cells)) == 280
    q = g.build_query("2025Q4", "other")
    assert "[20251001 TO 20251231]" in q
    assert "NOT device.manufacturer_d_name:medtronic" in q
    assert "NOT device.manufacturer_d_name:baxter" in q


def test_fetch_saves_one_page_and_resumes_without_requests(tmp_path):
    api = FakeApi()
    stats = fetch(api, tmp_path)
    assert (stats.rows, stats.requests) == (100, 2)
    again = FakeApi()
    assert fetch(again, tmp_path).rows == 100
    assert again.calls == []


def test_fetch_offset_is_repeatable_and_within_limits(tmp_path):
    offsets = []
    for name in ("a", "b"):
        api = FakeApi(total=900_000)
        fetch(api, tmp_path / name)
        offsets.append(int(api.calls[-1]["skip"]))
    assert offsets[0] == offsets[1] and 0 < offsets[0] <= 25_000


def test_fetch_retries_429_and_500(tmp_path):
    assert fetch(FakeApi(script=[429, 500, 200]), tmp_path).rows == 100


def test_fetch_gives_up_after_four_tries_and_leaves_no_file(tmp_path):
    api = FakeApi(script=[429] * 9)
    with pytest.raises(httpx.HTTPStatusError):
        fetch(api, tmp_path)
    assert len(api.calls) == 4
    assert list(tmp_path.rglob("*.json")) == []


def test_fetch_treats_404_as_empty(tmp_path):
    api = FakeApi(total=0)
    assert fetch(api, tmp_path).rows == 0
    assert len(api.calls) == 1


def test_clean_all_removes_duplicate_ids_and_counts(tmp_path):
    fetch(FakeApi(total=3), tmp_path, cells=[("2020Q1", "baxter"), ("2020Q1", "other")])
    summary = g.clean_all(tmp_path)
    assert summary.kept == 3 and summary.rejected == {"duplicate_id": 3}
    kept = [json.loads(x) for x in (tmp_path / "clean.jsonl").read_text().splitlines()]
    assert [r["id"] for r in kept] == ["0", "1", "2"]
    assert len((tmp_path / "rejected.jsonl").read_text().splitlines()) == 3


def test_clean_ignores_blank_codes():
    assert g.clean(raw(problems=[None, "", "Crack"])).fda_codes == ["Crack"]
    assert g.clean(raw(problems=[None])).fda_codes == []


def test_clean_drops_a_repeated_description():
    section = {"text_type_code": DESC, "text": LONG}
    assert g.clean(raw(mdr_text=[section, section])).narrative == LONG
