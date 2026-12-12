"""ADR-200: seller email through Resend. Every traced owner passes the compliance gate or is
left out with the reason; one campaign of prepared messages waits for Steady's Approve and
send; the daily cap holds; the gate runs again at send time; each sent email is a 'sent'
outcome on the lead; replies are logged, and an opt-out reply suppresses everywhere.
Without the Resend key the send is a labelled MOCK."""

from pathlib import Path

import pytest
from conftest import auth, run_state
from test_console_ui import console

from jackson_api import booking, re_gate, re_hub, re_pipeline, re_skip
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "200-re-email"
LIST = "45 Pine Rd, York, PA 17401, $60,000\n9 Elm St, York, PA 17403, $150,000\n"
OWNERS = {"45 Pine": {"name": "J SMITH", "email": "js@example.test",
                      "source": "York County assessment"},
          "9 Elm": {"name": "A JONES", "email": "aj@example.test",
                    "source": "York County deed"}}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


@pytest.fixture()
def ready(monkeypatch):
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_FROM", raising=False)


def setup(db, tenant, address=True, owners=OWNERS):
    re_hub.import_rows(db, tenant, None, LIST, "absentee")
    out = {}
    for ld in re_hub.hub(db, tenant)["leads"]:
        key = next(k for k in owners if ld["address"].startswith(k))
        re_skip.queue(db, tenant, None, ld["id"])
        t = re_skip.update(db, tenant, None, ld["id"], {"contact": owners[key]})
        out[key] = (ld, t["contacts"][0])
    if address:
        booking.save_address(db, tenant, None, "123 Main St, York, PA 17401")
    return out


BODY = {"sender_name": "Steady", "sender_email": "steady@example.test", "daily_cap": 5}


def prepared(client, world, h, maker, body=None):
    r = client.post(u(world, "/email/campaign"), headers=h, json=body or BODY)
    assert r.status_code == 200, r.text
    Worker(maker, retry_base_seconds=0).run_once()  # the prepare task renders each message
    return r.json(), client.get(u(world, "/email"), headers=h).json()["campaigns"][0]


def test_prepare_sends_nothing_and_leaves_out_with_the_reason(client, world, make_token,
                                                               maker, owner_db, drain, ready):
    setup(owner_db, world.tenant_a, address=False)
    owner_db.commit()
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/email/campaign"), headers=h, json=BODY).json()
    assert r["campaign"] is None and len(r["left_out"]) == 2
    assert "mailing address" in " ".join(r["left_out"][0]["why"])
    booking.save_address(owner_db, world.tenant_a, None, "123 Main St, York, PA 17401")
    owner_db.commit()
    r = client.post(u(world, "/email/campaign"), headers=h,
                    json={**BODY, "subject": "RE: your house"}).json()
    assert r["campaign"] is None and "reply" in " ".join(r["left_out"][0]["why"])
    first, k = prepared(client, world, h, maker)
    assert first["campaign"]["status"] == "preparing" and first["campaign"]["owners"] == 2
    assert k["status"] == "prepared" and k["counts"] == {"queued": 2} and not k["approved"]
    m = next(x for x in k["messages"] if x["to"] == "js@example.test")
    assert m["subject"] == "About 45 Pine Rd, York, PA 17401"
    assert "Hi J," in m["body"] and "your property at 45 Pine Rd" in m["body"]
    assert "123 Main St, York, PA 17401" in m["body"] and m["lead_id"] and m["contact_id"]
    assert "https://example.test/u/" in m["body"] and m["sent_at"] is None
    n = {s["key"]: s["n"] for s in re_pipeline.board(owner_db, world.tenant_a)["stages"]}
    assert n["queued"] == 2 and n["approved"] == 0 and n["sent"] == 0


def test_caps_and_who_may(client, world, make_token, maker, owner_db, drain, ready):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    for bad in ({**BODY, "daily_cap": 0}, {**BODY, "daily_cap": 101},
                {**BODY, "max_total": 500}, {**BODY, "sender_name": ""},
                {**BODY, "sender_email": ""}):
        r = client.post(u(world, "/email/campaign"), headers=h, json=bad)
        assert r.status_code == 422, (bad, r.text)
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/email/campaign"), headers=carol,
                       json=BODY).status_code == 403
    assert client.get(u(world, "/email"), headers=carol).json()["mode"] == "MOCK"
    _, k = prepared(client, world, h, maker, {**BODY, "max_total": 1})
    assert k["counts"] == {"queued": 1}  # the campaign's own cap


def test_approve_then_jackson_sends_inside_the_cap(client, world, make_token, maker, owner_db,
                                                   drain, ready):
    got = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    _, k = prepared(client, world, h, maker, {**BODY, "daily_cap": 5})
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    assert client.get(u(world, "/email"), headers=h).json()["campaigns"][0]["counts"] == {
        "queued": 2}  # nothing goes without the yes
    # Elm's owner opts out after the campaign was prepared, before it is approved
    elm_lead, elm_c = got["9 Elm"]
    client.post(u(world, "/gate/opt-out"), headers=h,
                json={"lead_id": elm_lead["id"], "contact_id": elm_c["id"]})
    r = client.post(f"/tenants/{world.tenant_a}/campaigns/{k['id']}/approve", headers=h,
                    json={"idempotency_key": f"re-email-{k['id']}"})
    assert r.status_code == 202, r.text
    w.run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    o = tasks[0].output
    assert o["connector"] == "mock" and o["sent"] + o.get("gate_blocked", 0) + o[
        "suppressed"] + o["deferred_daily_limit"] == 2
    assert o["sent"] == 1
    c = client.get(u(world, "/email"), headers=h).json()["campaigns"][0]
    by_to = {m["to"]: m for m in c["messages"]}
    assert by_to["js@example.test"]["status"] == "sent"
    assert by_to["aj@example.test"]["status"] == "skipped"
    assert "opted out" in by_to["aj@example.test"]["skipped"]
    b = re_pipeline.board(owner_db, world.tenant_a)
    n = {s["key"]: s["n"] for s in b["stages"]}
    assert n["sent"] == 1 and n["queued"] == 0
    ev = [e for e in re_pipeline.outcomes(owner_db, world.tenant_a) if e["kind"] == "sent"]
    assert len(ev) == 1 and ev[0]["channel"] == "email" and "mock" in ev[0]["note"]


def test_daily_cap_holds(client, world, make_token, maker, owner_db, drain, ready):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    _, k = prepared(client, world, h, maker, {**BODY, "daily_cap": 1, "max_total": 5})
    r = client.post(f"/tenants/{world.tenant_a}/campaigns/{k['id']}/approve", headers=h,
                    json={"idempotency_key": f"re-email-{k['id']}"})
    Worker(maker, retry_base_seconds=0).run_once()
    _, tasks = run_state(owner_db, r.json()["run_id"])
    assert tasks[0].output["sent"] == 1 and tasks[0].output["deferred_daily_limit"] == 1


def test_replies_logged_and_opt_out_replies_suppress(client, world, make_token, owner_db,
                                                     ready):
    got = setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    lead, c = got["45 Pine"]
    ids = {"lead_id": lead["id"], "contact_id": c["id"]}
    r = client.post(u(world, "/email/reply"), headers=h,
                    json={**ids, "text": "What would you offer? Roof is old."})
    assert r.status_code == 201 and r.json()["kind"] == "replied"
    n = {s["key"]: s["n"] for s in re_pipeline.board(owner_db, world.tenant_a)["stages"]}
    assert n["replied"] == 1
    r = client.post(u(world, "/email/reply"), headers=h, json={**ids, "text": "STOP emailing"})
    assert r.json()["kind"] == "opted_out" and r.json()["suppressed"] == 1
    assert not re_gate.evaluate(owner_db, world.tenant_a, lead, c, "mail")["ok"]
    assert client.post(u(world, "/email/reply"), headers=h,
                       json={**ids, "text": ""}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/email/reply"), headers=carol,
                       json={**ids, "text": "hi"}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_seller_email_on_home(client, world, make_token, owner_db, maker, drain, where,
                              ready):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-emode[data-mode=MOCK]")
        page.fill("#rehub192 .re-em-name", "Steady")
        page.fill("#rehub192 .re-em-from", "steady@example.test")
        page.fill("#rehub192 .re-em-cap", "5")
        page.click("#rehub192 .re-em-prep")
        page.wait_for_selector("#rehub192 .re-emc[data-status=preparing]")
        Worker(maker, retry_base_seconds=0).run_once()
        page.click("#rehub192 .re-em-refresh")
        page.wait_for_selector("#rehub192 .re-em-approve")
        assert "Approve and send 2" in page.inner_text("#rehub192 .re-em-approve")
        page.click("#rehub192 .re-em >> nth=0")
        assert "/u/" in page.inner_text("#rehub192 .re-em >> nth=0")
        page.click("#rehub192 .re-em-approve")
        page.wait_for_selector("#rehub192 .re-emc[data-status=approved]")
        page.locator("#rehub192 .re-email").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
