"""ADR-193: skip trace, manual first. A paid provider is MOCK without a key and never runs
from here; every contact is typed from a public record with its source; DNC and consent
decide what is allowed. Nothing is looked up about a person, called, texted or mailed."""

from datetime import date
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import re_hub, re_skip

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "193-skip-trace"
PROBATE = ("Property Address\tOwner Name\tCounty\n"
           "77 Oak Ave, Lancaster 17602\tESTATE OF J DOE\tLancaster\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_checklist_puts_the_right_record_first():
    c = re_skip.checklist("Lancaster", ["probate"])
    assert c[0]["key"] == "wills" and c[0]["priority"]
    assert all(r["url"] is None or r["url"].startswith("https://") for r in c)
    f = re_skip.checklist("Philadelphia County", ["foreclosure"])
    assert f[0]["key"] == "dockets" and f[0]["url"] == "https://fjdefile.phila.gov/"
    unknown = re_skip.checklist("Potter", [])
    assert next(r for r in unknown if r["key"] == "dockets")["url"] == re_skip.UJS
    assert "county's own site" in next(r for r in unknown if r["key"] == "assessment")["hint"]


def test_contact_rules():
    today = date(2026, 12, 7)
    ok = {"phone": "717-555-0100", "dnc": "clear", "dnc_checked": "2026-12-01",
          "consent": "none", "mail": "1 Main St"}
    a = re_skip.contactable(ok, today)
    assert (a["mail"], a["call"], a["text"]) == (True, True, False)
    assert re_skip.contactable({**ok, "consent": "written"}, today)["text"]
    stale = re_skip.contactable({**ok, "dnc_checked": "2026-10-01"}, today)
    assert not stale["call"] and "Do-Not-Call" in stale["why"][0]
    listed = re_skip.contactable({**ok, "dnc": "listed"}, today)
    assert not listed["call"] and not listed["text"] and "do not call" in listed["why"][0]


def test_batchdata_is_mock_without_a_key(monkeypatch):
    monkeypatch.delenv("BATCHDATA_API_TOKEN", raising=False)
    p = {x["key"]: x for x in re_skip.providers()}
    assert p["batchdata"]["status"] == "MOCK: no key" and p["manual"]["cost"].startswith("$0")
    out = re_skip.PROVIDERS["batchdata"].trace({"address": "1 Main St"})
    assert out["mock"] and out["people"] == [] and "MOCK" in out["note"]
    monkeypatch.setenv("BATCHDATA_API_TOKEN", "x" * 32)
    out = re_skip.PROVIDERS["batchdata"].trace({"address": "1 Main St"})
    assert out["needs_yes"] and out["people"] == []  # never runs from here


def test_queue_trace_and_record_contacts(client, world, make_token, monkeypatch):
    monkeypatch.delenv("BATCHDATA_API_TOKEN", raising=False)
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/hub/import"), headers=h,
                    json={"text": PROBATE, "list_type": "probate"}).json()
    lead = r["hub"]["leads"][0]["id"]
    r = client.post(u(world, "/skip/queue"), headers=h, json={"lead_id": lead})
    assert r.status_code == 200 and r.json()["queued"]
    t = r.json()["board"]["queue"][0]
    assert t["owner_on_list"] == "ESTATE OF J DOE" and t["checklist"][0]["key"] == "wills"
    assert client.post(u(world, "/skip/queue"), headers=h,
                       json={"lead_id": lead}).json()["already"]
    # a finding needs a source
    bad = client.put(u(world, f"/skip/{lead}"), headers=h,
                     json={"steps": {"wills": {"done": True, "found": "Executor: Ann Doe"}}})
    assert bad.status_code == 422
    b = client.put(u(world, f"/skip/{lead}"), headers=h, json={"steps": {"wills": {
        "done": True, "found": "Executor: Ann Doe",
        "where": "Lancaster Register of Wills, file 36-2026-0001"}}}).json()
    assert b["queue"][0]["status"] == "tracing" and b["queue"][0]["steps"]["wills"]["done"]
    # contacts need a name and a source; DNC clear needs the check date
    c = {"name": "Ann Doe", "role": "executor", "phone": "717-555-0100", "dnc": "clear",
         "mail": "1 Main St, Lancaster PA", "source": "Estate notice, Lancaster Law Review"}
    assert client.put(u(world, f"/skip/{lead}"), headers=h,
                      json={"contact": c}).status_code == 422
    assert client.put(u(world, f"/skip/{lead}"), headers=h,
                      json={"contact": {**c, "source": ""}}).status_code == 422
    b = client.put(u(world, f"/skip/{lead}"), headers=h,
                   json={"contact": {**c, "dnc_checked": "12/5/2026"}}).json()
    got = b["queue"][0]
    assert got["status"] == "found" and got["contacts"][0]["dnc_checked"] == "2026-12-05"
    assert got["contacts"][0]["allowed"]["mail"]
    # the paid provider answers MOCK and shows no one
    m = client.post(u(world, f"/skip/{lead}/provider/batchdata"), headers=h).json()
    assert m["mock"] and m["people"] == []
    assert client.post(u(world, f"/skip/{lead}/provider/spokeo"),
                       headers=h).status_code == 404
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/skip"), headers=carol).status_code == 200
    assert client.post(u(world, "/skip/queue"), headers=carol,
                       json={"lead_id": lead}).status_code == 403


def test_queue_unknown_lead(owner_db, world):
    with pytest.raises(KeyError):
        re_skip.queue(owner_db, world.tenant_a, None, "nope")
    re_hub.import_rows(owner_db, world.tenant_a, None, PROBATE, "probate")
    owner_db.rollback()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_skip_trace_on_home(client, world, make_token, monkeypatch, where):
    monkeypatch.delenv("BATCHDATA_API_TOKEN", raising=False)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-import")
        page.select_option("#rehub192 .re-type", "probate")
        page.fill("#rehub192 .re-text", PROBATE)
        page.click("#rehub192 .re-import")
        page.wait_for_selector("#rehub192 .re-best .re-trace")
        page.click("#rehub192 .re-best .re-trace >> nth=0")
        page.wait_for_selector("#rehub192 .re-ti[open] .re-step")
        item = page.locator("#rehub192 .re-ti").first
        step = item.locator(".re-step[data-step=wills]")
        step.locator(".re-s-done").check()
        step.locator(".re-s-found").fill("Executor: Ann Doe")
        step.locator(".re-s-where").fill("Register of Wills file 36-2026-0001")
        step.locator(".re-s-save").click()
        page.wait_for_selector("#rehub192 .re-ti[open] .re-step.done")
        item = page.locator("#rehub192 .re-ti").first
        item.locator(".re-c-name").fill("Ann Doe")
        item.locator(".re-c-mail").fill("1 Main St, Lancaster PA")
        item.locator(".re-c-src").fill("Estate notice, Lancaster Law Review")
        item.locator(".re-c-add").click()
        page.wait_for_selector("#rehub192 .re-contact >> text=Mail OK")
        page.click("#rehub192 .re-ti[open] .re-bd")
        page.wait_for_selector("text=MOCK: BatchData isn't connected")
        page.locator("#rehub192 .re-skip").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
