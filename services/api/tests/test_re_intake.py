"""ADR-206: address + upload intake. Free public records or pasted comps only (MOCK says
comps are manual); ARV with confidence; uploads with real-type checks; a rehab scope from
photos only when a model really looked (MOCK has no numbers); sellers with several
properties; the report; Deal Desk; manual deal entry."""

import base64
import json
from datetime import date
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip_research, re_intake
from jackson_api.models_ai.base import ModelResponse
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "206-re-intake"
YORK = "45 Pine Rd, York, PA 17401"
COMPS = ("address,sale price,sale date,sqft,source\n"
         "1 Elm St York PA,210000,2026-10-01,1400,MLS 1001\n"
         "3 Elm St York PA,230000,2026-09-15,1500,MLS 1002\n"
         "5 Elm St York PA,220000,2026-08-20,1450,https://example.test/county/5-elm\n")
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def b64(x: bytes) -> str:
    return base64.b64encode(x).decode()


def test_parse_comps_refuses_what_it_cannot_source():
    comps, bad = re_intake.parse_comps(COMPS + "7 Elm,abc,2026-01-01,MLS 9\n"
                                       "9 Elm,200000,2027-01-01,MLS 9\n"
                                       "11 Elm,200000,2026-01-01,1500\n",
                                       today=date(2026, 12, 7))
    assert len(comps) == 3 and comps[2]["link"].startswith("https://")
    assert comps[0]["per_sqft"] == 150 and comps[0]["source"] == "MLS 1001"
    assert len(bad) == 3
    assert "isn't a sale price" in bad[0] and "past sale date" in bad[1]
    assert "no source" in bad[2]


def test_arv_confidence_needs_real_comps():
    comps, _ = re_intake.parse_comps(COMPS, today=date(2026, 12, 7))
    assert re_intake.arv_range(comps[:2], 1450) is None  # 2 comps: no ARV
    r = re_intake.arv_range(comps, 1450, date(2026, 12, 7))
    assert r["confidence"] == "low" and r["low"] <= r["base"] <= r["high"]
    no_size = re_intake.arv_range([{**c, "per_sqft": None} for c in comps], None,
                                  date(2026, 12, 7))
    assert "NOT adjusted for size" in no_size["method"] and no_size["base"] == 220_000


def test_address_intake_mock_comps_then_pasted(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/intake"), headers=h, json={"address": YORK, "county": "York"})
    assert r.status_code == 201, r.text
    p = r.json()["properties"][0]
    a = p["analysis"]
    assert p["stage"] == "lead" and p["source"] == "jackson"
    assert a["comp_mode"] == "MOCK" and a["comps"] == [] and a["arv"] is None
    # ADR-227: York's county records are tried; the faked geocoder is down, so it says why
    assert "couldn't place this address" in p["research"]["note"]
    assert a["mao_70"] is None and any("3 sold comps" in n for n in a["need"])
    assert a["public"]["assessment"]  # York has an official county page in the guides
    # the same address again is not a duplicate
    again = client.post(u(world, "/intake"), headers=h, json={"address": "45 PINE RD, York, "
                                                              "PA 17401"}).json()
    assert again["properties"][0]["id"] == p["id"]
    # pasted comps + sqft: ARV, max offer, stage moves to analyzed
    r = client.put(u(world, f"/intake/{p['id']}"), headers=h,
                   json={"comps_text": COMPS, "sqft": 1450, "asking_price": 90000})
    assert r.status_code == 200, r.text
    v = r.json()
    a = v["analysis"]
    assert len(a["comps"]) == 3 and all(c["source"] for c in a["comps"])
    assert a["comp_mode"].startswith("MANUAL")
    assert a["arv"]["from"] == "comps" and a["mao_70"]["base"] > 0
    assert v["stage"] == "analyzed" and a["deal"]["verdict"]
    bad = client.put(u(world, f"/intake/{p['id']}"), headers=h,
                     json={"comps_text": "1 X St,200000,2026-01-01,1000\n"})
    assert bad.status_code == 422 and "no source" in bad.text


def test_philadelphia_uses_public_records(client, world, make_token, monkeypatch):
    def opa(address, sqft, client=None, today=None):
        return {"source": "Philadelphia Office of Property Assessment (public records)",
                "subject": {"address": "100 MAIN ST", "sqft": 1200, "link": "https://x"},
                "comps": [{"address": f"{i} MAIN ST", "sale_price": 200000 + i * 1000,
                           "sale_date": "2026-11-01", "sqft": 1200,
                           "per_sqft": round((200000 + i * 1000) / 1200),
                           "link": f"https://property.phila.gov/?p={i}"}
                          for i in range(1, 9)], "note": "", "sqft": 1200}
    monkeypatch.setattr(flip_research, "philly_comps", opa)
    h = auth(make_token, world.alice)
    p = client.post(u(world, "/intake"), headers=h,
                    json={"address": "100 Main St, Philadelphia, PA 19125"}).json()[
        "properties"][0]
    assert p["research"]["mode"].startswith("LIVE: Philadelphia")
    assert p["facts"]["sqft"] == 1200 and p["facts_src"]["sqft"].startswith("Philadelphia")
    a = p["analysis"]
    assert len(a["comps"]) == 8 and a["arv"]["confidence"] in ("high", "medium")
    assert p["stage"] == "analyzed"


def test_list_intake_and_sellers_group_properties(client, world, make_token):
    h = auth(make_token, world.alice)
    s = client.post(u(world, "/intake/sellers"), headers=h, json={"name": "Pat Owner"}).json()
    r = client.post(u(world, "/intake"), headers=h, json={
        "addresses": "12 Oak Ave, York, PA\n14 Oak Ave, York, PA\n12 oak ave, york, pa",
        "seller_id": s["id"]})
    assert len(r.json()["properties"]) == 2
    b = client.get(u(world, "/intake"), headers=h).json()
    seller = next(x for x in b["sellers"] if x["id"] == s["id"])
    assert len(seller["properties"]) == 2
    assert all(p["seller"] == "Pat Owner" for p in b["properties"])
    assert client.post(u(world, "/intake"), headers=h, json={
        "address": "1 X St, York, PA", "seller_id": "nope"}).status_code == 422


def test_uploads_check_the_real_type(client, world, make_token):
    h = auth(make_token, world.alice)
    pid = client.post(u(world, "/intake"), headers=h, json={"address": YORK}).json()[
        "properties"][0]["id"]
    url = u(world, f"/intake/{pid}/files")
    assert client.post(url, headers=h, json={"name": "a.jpg", "media_type": "image/jpeg",
                                             "data": b64(PDF)}).status_code == 422
    assert client.post(url, headers=h, json={"name": "x.exe", "media_type":
                                             "application/x-msdownload",
                                             "data": b64(b"MZ")}).status_code == 422
    r = client.post(url, headers=h, json={"name": "kitchen.jpg", "media_type": "image/jpeg",
                                          "data": b64(JPEG)})
    assert r.status_code == 201 and r.json()["kind"] == "photo"
    fid = r.json()["id"]
    assert client.post(url, headers=h, json={"name": "inspection.pdf", "media_type":
                                             "application/pdf", "data": b64(PDF)}
                       ).status_code == 201
    got = client.get(u(world, f"/intake/{pid}/files/{fid}"), headers=h)
    assert got.status_code == 200 and got.content == JPEG
    assert got.headers["content-type"] == "image/jpeg"
    # another tenant can't read it
    bob = auth(make_token, world.bob)
    assert client.get(f"/tenants/{world.tenant_b}/app/re/intake/{pid}/files/{fid}",
                      headers=bob).status_code == 404
    v = client.get(u(world, f"/intake/{pid}"), headers=h).json()
    assert {f["kind"] for f in v["files"]} == {"photo", "pdf"}
    assert any("Draft the rehab scope" in n for n in v["analysis"]["need"])
    client.delete(u(world, f"/intake/{pid}/files/{fid}"), headers=h)
    assert client.get(u(world, f"/intake/{pid}/files/{fid}"), headers=h).status_code == 404


class FakeVision:
    name = "anthropic"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def complete(self, req, model):
        self.calls.append(req)
        out = {"summary": "Dated kitchen, worn floors.", "scope": "mid",
               "rooms": [{"room": "Kitchen", "seen_in": "kitchen.jpg",
                          "items": [{"work": "Cabinets and counters", "low": 9000,
                                     "high": 14000},
                                    {"work": "Flooring", "low": 2000, "high": 3500}]}],
               "verify": ["Water stain on ceiling: roof or plumbing leak?"]}
        return ModelResponse(text=json.dumps(out), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=10,
                             output_tokens=10, cost_usd_micros=100)


def _with_photo(client, world, h):
    pid = client.post(u(world, "/intake"), headers=h, json={"address": YORK}).json()[
        "properties"][0]["id"]
    client.post(u(world, f"/intake/{pid}/files"), headers=h,
                json={"name": "kitchen.jpg", "media_type": "image/jpeg", "data": b64(JPEG)})
    return pid


def test_photo_scope_mock_has_no_numbers(client, world, make_token, maker, drain):
    h = auth(make_token, world.alice)
    pid = client.post(u(world, "/intake"), headers=h, json={"address": YORK}).json()[
        "properties"][0]["id"]
    assert client.post(u(world, f"/intake/{pid}/scope"), headers=h).status_code == 409
    pid = _with_photo(client, world, h)
    r = client.post(u(world, f"/intake/{pid}/scope"), headers=h)
    assert r.status_code == 202, r.text
    Worker(maker, retry_base_seconds=0).run_once()
    sc = client.get(u(world, f"/intake/{pid}"), headers=h).json()["analysis"]["photo_scope"]
    assert sc["mode"] == "MOCK" and sc["rooms"] == [] and sc["total"] is None
    assert "no numbers were made up" in sc["summary"]


def test_photo_scope_live_is_labelled_and_used(client, world, make_token, maker, drain):
    h = auth(make_token, world.alice)
    pid = _with_photo(client, world, h)
    client.put(u(world, f"/intake/{pid}"), headers=h, json={"sqft": 1450})
    client.post(u(world, f"/intake/{pid}/scope"), headers=h)
    fake = FakeVision()
    Worker(maker, retry_base_seconds=0,
           router=ModelRouter(providers={"anthropic": fake})).run_once()
    req = fake.calls[0]
    assert req.attachments and req.attachments[0]["media_type"] == "image/jpeg"
    assert base64.b64decode(req.attachments[0]["data"]) == JPEG
    v = client.get(u(world, f"/intake/{pid}"), headers=h).json()
    a = v["analysis"]
    sc = a["photo_scope"]
    assert sc["mode"] == "live" and sc["total"] == {"low": 11000, "high": 17500}
    assert "ESTIMATE FROM PHOTOS ONLY" in sc["label"]
    assert a["rehab"]["low"] == 11000 and "photo scope" in a["rehab"]["from"]
    assert a["inspect"][0].startswith("From the photos: Water stain")
    md = client.get(u(world, f"/intake/{pid}/report.md"), headers=h).text
    assert "ESTIMATE FROM PHOTOS ONLY" in md and "Kitchen" in md
    assert "What we still need" in md and "Inspector and contractor checklist" in md


def test_text_only_lane_refuses_photos():
    from jackson_api.models_ai.base import ModelRequest, ModelRequestInvalid
    from jackson_api.models_ai.openai_provider import OpenAICompatibleProvider

    p = OpenAICompatibleProvider.__new__(OpenAICompatibleProvider)
    with pytest.raises(ModelRequestInvalid):
        p.complete(ModelRequest(system="s", user="u", attachments=(
            {"media_type": "image/jpeg", "data": "x"},)), "m")


def test_to_deal_desk_and_manual_entry(client, world, make_token):
    h = auth(make_token, world.alice)
    pid = client.post(u(world, "/intake"), headers=h, json={"address": YORK}).json()[
        "properties"][0]["id"]
    r = client.post(u(world, f"/intake/{pid}/deal"), headers=h)
    assert r.status_code == 422 and "ARV" in r.text
    client.put(u(world, f"/intake/{pid}"), headers=h,
               json={"comps_text": COMPS, "sqft": 1450, "asking_price": 90000})
    r = client.post(u(world, f"/intake/{pid}/deal"), headers=h)
    assert r.status_code == 200, r.text
    deal = r.json()["deal"]
    assert r.json()["property"]["deal_id"] == deal["id"]
    assert deal["inputs"]["source"] == "Found by Jackson"
    # manual: Steady types the numbers; same analysis, same Deal Desk, source manual
    r = client.post(u(world, "/intake/manual"), headers=h, json={
        "address": "77 Cherry St, Lancaster, PA", "asking_price": 100000, "arv": 240000,
        "rehab": 40000, "county": "Lancaster"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["property"]["source"] == "manual" and o["property"]["stage"] == "analyzed"
    assert o["property"]["analysis"]["arv"]["from"] == "your number"
    assert o["deal"]["inputs"]["source"].startswith("Entered by hand")
    assert o["deal"]["analysis"]["mao_70"] == 128_000
    # ADR-227: just an address is enough; Jackson finds the ARV and rehab, no deal yet
    r = client.post(u(world, "/intake/manual"), headers=h, json={"address": "1 X St, York, PA"})
    assert r.status_code == 201 and r.json()["deal"] is None
    assert client.post(u(world, "/intake/manual"), headers=h,
                       json={"address": "1 X"}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/intake"), headers=carol).status_code == 200


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_intake_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    pid = _with_photo(client, world, h)
    client.put(u(world, f"/intake/{pid}"), headers=h,
               json={"comps_text": COMPS, "sqft": 1450, "asking_price": 90000})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#intake206 .in-prop")
        page.click("#intake206 .in-open")
        page.wait_for_selector("#intake206 .in-detail [data-k=mao] .v")
        assert page.inner_text("#intake206 [data-k=mao] .v").startswith("$")
        assert page.locator("#intake206 .in-clist li").count() == 3
        # A CSS wait runs in Playwright's own script, so the console's CSP
        # (no 'unsafe-eval') can't turn a slow photo load into an EvalError.
        page.wait_for_selector("#intake206 .in-file img[src^='blob:']")
        page.fill("#intake206 .in-addr", "9 Elm St, York, PA 17403")
        page.click("#intake206 .in-go")
        page.wait_for_selector("#intake206 .in-detail h4 >> text=9 Elm St")
        assert "MOCK" in page.inner_text("#intake206 .in-comps summary")
        page.click("#intake206 .in-prop:has-text('45 Pine') .in-open")
        page.wait_for_selector("#intake206 .in-detail h4 >> text=45 Pine")
        page.locator("#intake206").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"), full_page=False)
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
