"""ADR-199: the compliance gate every Real Estate outbound passes. Blocked shows why; opt-outs
are immediate and permanent; texts need consent and A2P; AI calls need consent and a
lawyer's review; email needs CAN-SPAM; calls need a fresh DNC check and 8am-9pm their time;
every decision is audited."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import booking, re_gate, re_hub, re_pipeline, re_skip

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "199-re-gate"
NOON_NY = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
TEN_PM_NY = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
LIST = "45 Pine Rd, York, PA 17401, $60,000\n"
CONTACT = {"name": "J SMITH", "phone": "717-555-0100", "email": "js@example.test",
           "mail": "45 Pine Rd, York, PA 17401", "source": "York County assessment",
           "dnc": "clear", "dnc_checked": "2026-12-01"}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def setup(db, tenant, contact=None):
    re_hub.import_rows(db, tenant, None, LIST, "absentee")
    lead = re_hub.hub(db, tenant)["leads"][0]
    re_skip.queue(db, tenant, None, lead["id"])
    t = re_skip.update(db, tenant, None, lead["id"], {"contact": contact or CONTACT})
    return lead, t["contacts"][0]


def blocked(out):
    return {x["key"] for x in out["checks"] if not x["ok"]}


def test_opt_out_words():
    for t in ("STOP", "stop.", "Please stop", "Don't call me again", "remove me from your "
              "list", "UNSUBSCRIBE", "do not contact", "take me off", "Don’t text me"):
        assert re_gate.is_opt_out(t), t
    for t in ("maybe later", "what's your offer?", "call me after 5", "the end of the month"):
        assert not re_gate.is_opt_out(t), t


def test_call_needs_fresh_dnc_and_their_hours(owner_db, world):
    lead, c = setup(owner_db, world.tenant_a)
    ev = re_gate.evaluate
    assert ev(owner_db, world.tenant_a, lead, c, "call", now=NOON_NY)["ok"]
    out = ev(owner_db, world.tenant_a, lead, c, "call", now=TEN_PM_NY)
    assert blocked(out) == {"hours"} and "outside 8 a.m. to 9 p.m." in out["blocked_by"][0]
    stale = {**c, "dnc_checked": "2026-10-01"}
    assert "dnc" in blocked(ev(owner_db, world.tenant_a, lead, stale, "call", now=NOON_NY))
    listed = {**c, "dnc": "listed"}
    out = ev(owner_db, world.tenant_a, lead, listed, "call", now=NOON_NY)
    assert "never call or text" in " ".join(out["blocked_by"])
    out = ev(owner_db, world.tenant_a, lead, c, "call", body="Hello, want to sell?",
             now=NOON_NY)
    assert blocked(out) == {"identity"}
    assert ev(owner_db, world.tenant_a, lead, c, "call", now=NOON_NY,
              body="Hi, this is Steady with Steady Ventures about 45 Pine Rd.")["ok"]
    owner_db.rollback()


def test_text_needs_consent_record_and_a2p(owner_db, world):
    lead, c = setup(owner_db, world.tenant_a)
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c, "text", now=NOON_NY)
    assert blocked(out) == {"consent", "a2p"}
    c2 = {**c, "consent": "written"}
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c2, "text", now=NOON_NY)
    assert "consent needs its record" in " ".join(out["blocked_by"])
    c3 = {**c2, "consent_at": "2026-12-01", "consent_how": "seller form on our site"}
    with pytest.raises(Exception, match="campaign ID"):
        re_gate.set_settings(owner_db, world.tenant_a, None, {"a2p_registered": True})
    re_gate.set_settings(owner_db, world.tenant_a, None, {"a2p_registered": True,
                                                          "a2p_campaign": "C1234567"})
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c3, "text", now=NOON_NY,
                           body="Hi, this is Steady with Steady Ventures.")
    assert blocked(out) == {"stop_words"}
    assert re_gate.evaluate(owner_db, world.tenant_a, lead, c3, "text", now=NOON_NY,
                            body="Hi, this is Steady with Steady Ventures. Reply STOP to "
                                 "opt out.")["ok"]
    owner_db.rollback()


def test_ai_call_needs_consent_and_a_lawyer(owner_db, world):
    lead, c = setup(owner_db, world.tenant_a)
    c = {**c, "consent": "written", "consent_at": "2026-12-01",
         "consent_how": "signed note"}
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c, "ai_call", now=NOON_NY)
    assert blocked(out) == {"lawyer"} and "FCC" in next(
        x["label"] for x in out["checks"] if x["key"] == "lawyer")
    re_gate.set_settings(owner_db, world.tenant_a, None, {
        "ai_voice_lawyer_ok": True, "ai_voice_note": "J. Doe, Esq., 2026-12-06"})
    assert re_gate.evaluate(owner_db, world.tenant_a, lead, c, "ai_call", now=NOON_NY)["ok"]
    cold = {**c, "consent": "none"}
    assert "consent" in blocked(re_gate.evaluate(owner_db, world.tenant_a, lead, cold,
                                                 "ai_call", now=NOON_NY))
    owner_db.rollback()


def test_email_needs_can_spam_and_mail_needs_an_address(owner_db, world, monkeypatch):
    lead, c = setup(owner_db, world.tenant_a)
    monkeypatch.delenv("UNSUBSCRIBE_SECRET", raising=False)
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c, "email", subject="RE: house")
    assert {"postal", "unsubscribe", "subject"} <= blocked(out)
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")
    booking.save_address(owner_db, world.tenant_a, None, "123 Main St, York, PA 17401")
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c, "email", subject="45 Pine Rd",
                           body="Hi, this is Steady.\n{postal_address}\n{unsubscribe_url}")
    assert out["ok"], out["blocked_by"]
    assert re_gate.evaluate(owner_db, world.tenant_a, lead, c, "mail")["ok"]
    nomail = {**c, "mail": ""}
    assert "address" in blocked(re_gate.evaluate(owner_db, world.tenant_a, lead, nomail,
                                                 "mail"))
    re_gate.set_settings(owner_db, world.tenant_a, None, {"wholesaling": True})
    out = re_gate.evaluate(owner_db, world.tenant_a, lead, c, "mail",
                           body="From [COMPANY NAME]. [OPT-OUT: write and we stop]")
    assert blocked(out) == {"act52"}
    owner_db.rollback()


def test_opt_out_is_immediate_permanent_and_audited(client, world, make_token, owner_db):
    lead, c = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    ids = {"lead_id": lead["id"], "contact_id": c["id"]}
    r = client.post(u(world, "/gate/opt-out"), headers=h, json={**ids, "text": "maybe later"})
    assert r.json()["opted_out"] is False
    r = client.post(u(world, "/gate/opt-out"), headers=h,
                    json={**ids, "text": "Please don't call me", "how": "reply"})
    # phone, email and (ADR-202) the mailing address
    assert r.json() == {"opted_out": True, "suppressed": 3, "address": lead["address"]}
    for ch in ("call", "text", "email", "mail"):
        r = client.post(u(world, "/gate/check"), headers=h, json={**ids, "channel": ch})
        assert r.status_code == 200 and not r.json()["ok"]
        assert "opted out" in " ".join(r.json()["blocked_by"])
    b = re_pipeline.board(owner_db, world.tenant_a)
    assert {s["key"]: s["n"] for s in b["stages"]}["cleared"] == 0  # every channel, mail too
    assert b["extra"]["dead"] == 1
    g = client.get(u(world, "/gate"), headers=h).json()
    acts = [x["action"] for x in g["log"]]
    assert acts.count("re.gate_checked") == 4 and "re.opt_out" in acts
    assert all("717" not in str(x) for x in g["log"])  # who and what, never the number
    assert client.post(u(world, "/gate/check"), headers=h,
                       json={**ids, "channel": "fax"}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/gate/settings"), headers=carol,
                      json={"wholesaling": True}).status_code == 403
    assert client.post(u(world, "/gate/opt-out"), headers=carol, json=ids).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_gate_on_home(client, world, make_token, owner_db, where):
    lead, c = setup(owner_db, world.tenant_a, {**CONTACT, "dnc": "unknown",
                                                 "dnc_checked": ""})
    owner_db.commit()
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-gate h4")
        page.click(f"#rehub192 .re-ti[data-lead='{lead['id']}'] summary")
        page.click(f"#rehub192 .re-ti[data-lead='{lead['id']}'] .re-g-call")
        page.wait_for_selector("#rehub192 .re-gate-out li.re-block >> text=BLOCKED: call")
        assert "Do-Not-Call" in page.inner_text("#rehub192 .re-gate-out")
        page.locator(f"#rehub192 .re-ti[data-lead='{lead['id']}'] .re-gate-out"
                     ).scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
