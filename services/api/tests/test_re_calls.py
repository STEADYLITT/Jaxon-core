"""ADR-201: the call sheet (people dial and log), and texts and AI-voice calls through Twilio:
off until the owner switches them on with a per-day cap, gated when asked for and again
right before they go, each one waiting for Steady's yes. Twilio is MOCK without its keys."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth, run_state
from sqlalchemy import select
from test_console_ui import console

from jackson_api import re_calls, re_gate, re_hub, re_pipeline, re_skip
from jackson_api.models import Approval
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "201-re-calls"
NOON_NY = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
LIST = ("Address\tPrice\tARV\tRehab\n"
        "45 Pine Rd, York, PA 17401\t60000\t230000\t40000\n"
        "9 Elm St, York, PA 17403\t150000\t\t\n")
PINE = {"name": "J SMITH", "phone": "717-555-0100", "source": "York County assessment",
        "dnc": "clear", "dnc_checked": "2026-12-01", "consent": "written",
        "consent_at": "2026-12-01", "consent_how": "seller form on our site"}
ELM = {"name": "A JONES", "phone": "717-555-0200", "source": "York County deed"}
TEXT = "Hi, this is Steady with Steady Ventures about 45 Pine Rd. Reply STOP to opt out."


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


@pytest.fixture()
def noon(monkeypatch):
    monkeypatch.setattr(re_gate, "_now", lambda: NOON_NY)
    monkeypatch.setattr(re_calls, "_now", lambda: NOON_NY)
    for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"):
        monkeypatch.delenv(v, raising=False)


def setup(db, tenant):
    re_hub.import_rows(db, tenant, None, LIST, "absentee")
    out = {}
    for ld in re_hub.hub(db, tenant)["leads"]:
        who = PINE if ld["address"].startswith("45") else ELM
        re_skip.queue(db, tenant, None, ld["id"])
        t = re_skip.update(db, tenant, None, ld["id"], {"contact": who})
        out[ld["address"][:2].strip()] = (ld, t["contacts"][0])
    return out["45"], out["9"]


def ids(pair):
    return {"lead_id": pair[0]["id"], "contact_id": pair[1]["id"]}


def test_sheet_ranks_and_shows_the_gate(owner_db, world, noon):
    pine, elm = setup(owner_db, world.tenant_a)
    rows = re_calls.sheet(owner_db, world.tenant_a, NOON_NY)
    assert [r["name"] for r in rows] == ["J SMITH", "A JONES"]
    assert rows[0]["gate"]["ok"] and "45 Pine Rd" in rows[0]["script"]
    assert any(f.startswith("ARV 230,000") for f in rows[0]["facts"])
    assert not rows[1]["gate"]["ok"] and "Do-Not-Call" in " ".join(
        rows[1]["gate"]["blocked_by"])
    late = re_calls.sheet(owner_db, world.tenant_a, datetime(2026, 12, 8, 3, 0, tzinfo=UTC))
    assert not late[0]["gate"]["ok"] or not late[1]["gate"]["ok"]
    assert all(not r["gate"]["ok"] for r in late)  # 10 p.m. in York: nobody
    owner_db.rollback()


def test_logging_calls(client, world, make_token, owner_db, noon):
    pine, elm = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/calls/log"), headers=h,
                    json={**ids(elm), "disposition": "interested"})
    assert r.status_code == 422 and "may not be called" in r.text  # no DNC check yet
    r = client.post(u(world, "/calls/log"), headers=h,
                    json={**ids(elm), "disposition": "wrong_number"})
    assert r.status_code == 201
    r = client.post(u(world, "/calls/log"), headers=h,
                    json={**ids(pine), "disposition": "callback"})
    assert r.status_code == 422 and "callback time" in r.text
    r = client.post(u(world, "/calls/log"), headers=h,
                    json={**ids(pine), "disposition": "callback", "note": "after work",
                          "callback_at": "2026-12-07T09:00"})
    assert r.status_code == 201
    o = client.get(u(world, "/calls"), headers=h).json()
    assert [x["name"] for x in o["sheet"]] == ["J SMITH"]  # wrong number drops off
    assert o["sheet"][0]["callback_due"] and o["sheet"][0]["tries"] == 1
    client.post(u(world, "/calls/log"), headers=h,
                json={**ids(pine), "disposition": "appointment", "note": "Sat 10am"})
    n = {s["key"]: s["n"] for s in re_pipeline.board(owner_db, world.tenant_a)["stages"]}
    assert n["sent"] == 1 and n["appointment"] == 1
    r = client.post(u(world, "/calls/log"), headers=h,
                    json={**ids(pine), "disposition": "do_not_call"})
    assert r.status_code == 201
    assert client.get(u(world, "/calls"), headers=h).json()["sheet"] == []
    assert not re_gate.evaluate(owner_db, world.tenant_a, pine[0], pine[1], "mail")["ok"]
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/calls/log"), headers=carol,
                       json={**ids(pine), "disposition": "no_answer"}).status_code == 403


def test_kill_switch_and_caps_are_the_owners(client, world, make_token, noon):
    h = auth(make_token, world.alice)
    o = client.get(u(world, "/calls"), headers=h).json()
    assert o["settings"] == re_calls.DEFAULTS and o["mode"] == "MOCK"
    for bad in ({"texts_on": True}, {"texts_per_day": 500}, {"ai_calls_per_day": "x"}):
        assert client.put(u(world, "/calls/settings"), headers=h,
                          json=bad).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/calls/settings"), headers=carol,
                      json={"texts_per_day": 5}).status_code == 403
    r = client.put(u(world, "/calls/settings"), headers=h,
                   json={"texts_on": True, "texts_per_day": 5})
    assert r.json()["settings"]["texts_on"] and r.json()["settings"]["texts_per_day"] == 5


def test_a_text_waits_for_the_yes_and_the_cap(client, world, make_token, maker, owner_db,
                                              drain, noon):
    pine, elm = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": TEXT})
    assert r.status_code == 409 and "switched off" in r.text
    client.put(u(world, "/calls/settings"), headers=h, json={"texts_on": True,
                                                            "texts_per_day": 1})
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": TEXT})
    assert r.status_code == 409 and "A2P" in r.text  # the gate, when asked for
    client.put(u(world, "/gate/settings"), headers=h,
               json={"a2p_registered": True, "a2p_campaign": "C1234567"})
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": "Want to sell?"})
    assert r.status_code == 409 and "STOP" in r.text
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": TEXT})
    assert r.status_code == 202, r.text
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    owner_db.expire_all()
    ap = owner_db.scalar(select(Approval).where(
        Approval.run_id == uuid.UUID(r.json()["run_id"]), Approval.status == "pending"))
    assert ap is not None and ap.category == "outbound_campaign"
    for bit in ("Text message to J SMITH", "…0100", "45 Pine Rd", "Reply STOP"):
        assert bit in ap.description, ap.description
    assert re_calls.dialed(owner_db, world.tenant_a) == []  # nothing before the yes
    client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=h,
                json={"decision": "approve"})
    w.run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    assert tasks[0].output == {"channel": "text", "sent": True, "connector": "mock"}
    owner_db.expire_all()
    sent = re_calls.dialed(owner_db, world.tenant_a)
    assert len(sent) == 1 and sent[0]["ref"].startswith("mock-text-")
    n = {s["key"]: s["n"] for s in re_pipeline.board(owner_db, world.tenant_a)["stages"]}
    assert n["sent"] == 1
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": TEXT})
    assert r.status_code == 409 and "cap of 1" in r.text


def test_opt_out_after_the_ask_stops_it(client, world, make_token, maker, owner_db, drain,
                                         noon):
    pine, _ = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    client.put(u(world, "/calls/settings"), headers=h, json={"texts_on": True,
                                                            "texts_per_day": 5})
    client.put(u(world, "/gate/settings"), headers=h,
               json={"a2p_registered": True, "a2p_campaign": "C1234567"})
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "text", "body": TEXT})
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    client.post(u(world, "/gate/opt-out"), headers=h, json=ids(pine))
    owner_db.expire_all()
    ap = owner_db.scalar(select(Approval).where(
        Approval.run_id == uuid.UUID(r.json()["run_id"]), Approval.status == "pending"))
    client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=h,
                json={"decision": "approve"})
    w.run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "failed" and "opted out" in tasks[0].error
    assert re_calls.dialed(owner_db, world.tenant_a) == []


def test_ai_calls_need_consent_and_a_lawyer(client, world, make_token, owner_db, noon):
    pine, elm = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    client.put(u(world, "/calls/settings"), headers=h, json={"ai_calls_on": True,
                                                            "ai_calls_per_day": 2})
    words = ("Hi, this is Steady with Steady Ventures. This call uses an artificial voice. "
             "Say STOP to opt out.")
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "ai_call", "body": words})
    assert r.status_code == 409 and "lawyer" in r.text
    client.put(u(world, "/gate/settings"), headers=h,
               json={"ai_voice_lawyer_ok": True, "ai_voice_note": "J. Doe, Esq., 2026-12-06"})
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(elm), "channel": "ai_call", "body": words})
    assert r.status_code == 409 and "consent" in r.text  # a cold consumer: never an AI call
    r = client.post(u(world, "/calls/send"), headers=h,
                    json={**ids(pine), "channel": "ai_call", "body": words})
    assert r.status_code == 202, r.text


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_call_sheet_on_home(client, world, make_token, owner_db, where, noon):
    pine, elm = setup(owner_db, world.tenant_a)
    owner_db.commit()
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-cmode[data-mode=MOCK]")
        row = f"#rehub192 .re-crow[data-contact='{pine[1]['id']}']"
        assert page.get_attribute(f"{row} .re-c-dial", "href") == "tel:+17175550100"
        other = f"#rehub192 .re-crow[data-contact='{elm[1]['id']}']"
        page.click(f"{other} > summary")
        assert "Don't dial" in page.inner_text(other)
        page.fill(f"{row} .re-c-note", "Wants a number by Friday")
        page.click(f"{row} .re-c-d-interested")
        page.wait_for_selector(f"{row} summary >> text=last: interested")
        page.locator(row).scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
