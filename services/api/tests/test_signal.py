"""ADR-068: the Signal server. Tickets, invoices and refund requests; the six interrupts
are raised once each, from real rows only, and are the only things that reach Steady."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select, update
from test_telephony import FROM, SID, _sign, twilio  # noqa: F401 - the faked Twilio

from jackson_api import signal as S
from jackson_api.models import (
    Approval,
    Contact,
    Interrupt,
    ModelUsage,
    RefundRequest,
    RevenueEntry,
    Task,
    Ticket,
    WorkflowRun,
)
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_mood_is_read_from_the_words_written():
    assert S.mood("Thanks, quick question about lesson 3")[0] == "calm"
    m, why = S.mood("This is a SCAM, I'm calling my lawyer")
    assert m == "angry" and "SCAM" in why and "lawyer" in why
    assert S.mood("I'd like a refund please")[0] == "upset"
    assert S.mood("WHERE IS MY ACCESS RIGHT NOW")[0] == "angry"
    assert S.route_to("can I get a refund") == "refund_desk"
    assert S.route_to("my invoice is wrong") == "billing_manager"


def _scan(client, world, alice, maker):
    r = client.post(f"/tenants/{world.tenant_a}/signal/scan", headers=alice,
                    json={"enabled": True})
    assert r.status_code == 200, r.text
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    return w


def _interrupts(owner_db, tenant):
    owner_db.expire_all()
    return {i.kind: i for i in owner_db.scalars(select(Interrupt).where(
        Interrupt.tenant_id == tenant))}


def test_the_six_interrupts_come_only_from_real_rows(client, world, alice, maker, owner_db,
                                                     drain, monkeypatch, make_token):
    from conftest import new_run

    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "1")
    t = world.tenant_a
    run = uuid.UUID(new_run(client, world, make_token))
    owner_db.execute(update(WorkflowRun).where(WorkflowRun.id == run).values(paused=True))
    owner_db.add(Contact(tenant_id=t, business_id=world.biz_a, name="Pat", company="Acme",
                         email="pat@acme.example", source_type="inbound", source_ref="contact form",
                         lawful_basis="consent", stage="replied",
                         dedupe_key=f"pat-{uuid.uuid4().hex[:6]}"))
    for i in range(5):  # this company's usual sale
        owner_db.add(RevenueEntry(tenant_id=t, business_id=world.biz_a, kind="actual",
                                  amount_cents=4900, period="2026-11", source="manual",
                                  reference=f"s{i}",
                                  created_at=datetime.now(UTC) - timedelta(days=10 + i)))
    owner_db.add(RevenueEntry(tenant_id=t, business_id=world.biz_a, kind="actual",
                              amount_cents=50000, period="2026-11", source="manual",
                              reference="big"))
    owner_db.add(ModelUsage(tenant_id=t, run_id=run, provider="anthropic", model="m", mode="live",
                            profile="standard", input_tokens=1, output_tokens=1,
                            cost_usd_micros=900_000))
    owner_db.commit()
    tk = client.post(f"/tenants/{t}/tickets", headers=alice, json={
        "channel": "email", "from_address": "pat@acme.example", "subject": "Access",
        "body": "This is a scam. I want my money back or I'm calling my lawyer."}).json()
    assert tk["mood"] == "angry"
    inv = client.post(f"/tenants/{t}/invoices", headers=alice, json={
        "business_id": str(world.biz_a), "customer": "Acme", "email": "ap@acme.example",
        "amount_cents": 120000}).json()
    client.post(f"/tenants/{t}/invoices/{inv['id']}/sent", headers=alice, json={
        "due_days": 14, "issued_at": (datetime.now(UTC) - timedelta(days=50)).isoformat()})
    rr = client.post(f"/tenants/{t}/refunds", headers=alice, json={
        "business_id": str(world.biz_a), "customer": "Sam", "amount_cents": 9900,
        "reason": "didn't use it"}).json()
    _scan(client, world, alice, maker)
    got = _interrupts(owner_db, t)
    assert set(got) == set(S_KINDS)
    assert "Pat (Acme) replied" in got["hot_lead"].summary
    assert got["angry_customer"].facts["words"]
    assert "36 days late" in got["invoice_late_30"].summary
    assert "over 3x" in got["weird_payment"].summary
    assert "$99.00" in got["refund_over_limit"].summary
    assert "$0.90 of $1.00" in got["ai_credits_low"].summary
    # the ticket was routed to Pat's company and to the right agent
    tick = owner_db.get(Ticket, uuid.UUID(tk["id"]))
    assert tick.business_id == world.biz_a and tick.routed_to == "support_manager"
    # once per subject: a second scan raises nothing new
    owner_db.execute(update(Task).where(Task.tenant_id == t, Task.kind == "signal_scan",
                                        Task.status == "queued").values(next_attempt_at=None))
    owner_db.commit()
    Worker(maker, retry_base_seconds=0, handlers={"signal_scan": S.scan_handler}).run_once()
    owner_db.expire_all()
    assert owner_db.query(Interrupt).filter(Interrupt.tenant_id == t).count() == 6
    # the Reminder and the Refund Desk were queued
    kinds = set(owner_db.scalars(select(Task.kind).where(Task.tenant_id == t)))
    assert {"invoice_remind", "refund_prepare"} <= kinds
    # the yes counter includes them
    h = client.get(f"/tenants/{t}/companies", headers=alice).json()
    assert h["holding"]["waiting_on_yes"] >= 6
    # only Steady resolves
    iid = got["hot_lead"].id
    r = client.post(f"/tenants/{t}/interrupts/{iid}/resolve", headers=alice,
                    json={"note": "called them"})
    assert r.status_code == 200
    assert client.post(f"/tenants/{t}/interrupts/{iid}/resolve", headers=alice,
                       json={}).status_code == 409
    _ = rr


S_KINDS = ("hot_lead", "angry_customer", "invoice_late_30", "weird_payment",
           "refund_over_limit", "ai_credits_low")


REASON = "Charged twice for the same course. " + "I have the two bank lines to show it. " * 6


def test_a_refund_always_asks_steady_then_is_marked_approved(client, world, alice, maker,
                                                            owner_db, drain):
    t = world.tenant_a
    rr = client.post(f"/tenants/{t}/refunds", headers=alice, json={
        "business_id": str(world.biz_a), "customer": "Sam", "amount_cents": 1500,
        "reason": REASON}).json()
    w = _scan(client, world, alice, maker)
    w.run_once()  # the Refund Desk
    owner_db.expire_all()
    ap = owner_db.scalar(select(Approval).where(Approval.tenant_id == t,
                                                Approval.category == "payment"))
    assert ap is not None and ap.status == "pending" and "refund $15.00 to Sam" in ap.description
    assert f"Reason:\n{REASON}" in ap.description  # ADR-170: every word of the reason
    assert "refund_over_limit" not in _interrupts(owner_db, t)  # under the limit
    d = client.post(f"/tenants/{t}/approvals/{ap.id}/decision", headers=alice,
                    json={"decision": "approve"})
    assert d.status_code == 200, d.text
    for _ in range(3):
        w.run_once()
    owner_db.expire_all()
    assert owner_db.get(RefundRequest, uuid.UUID(rr["id"])).status == "approved"
    assert client.post(f"/tenants/{t}/refunds/{rr['id']}/refunded",
                       headers=alice).status_code == 200


def test_paid_invoice_records_the_sale(client, world, alice, owner_db):
    t = world.tenant_a
    inv = client.post(f"/tenants/{t}/invoices", headers=alice, json={
        "business_id": str(world.biz_a), "customer": "Acme", "amount_cents": 25000}).json()
    assert client.post(f"/tenants/{t}/invoices/{inv['id']}/paid",
                       headers=alice).status_code == 409  # a draft isn't paid
    client.post(f"/tenants/{t}/invoices/{inv['id']}/sent", headers=alice, json={})
    assert client.post(f"/tenants/{t}/invoices/{inv['id']}/paid",
                       headers=alice).status_code == 200
    assert owner_db.scalar(select(RevenueEntry.amount_cents).where(
        RevenueEntry.reference == f"invoice {inv['number']}")) == 25000


def test_an_inbound_text_opens_a_ticket(client, world, owner_db, twilio,  # noqa: F811
                                        monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://jackson.example.com")
    url = f"https://jackson.example.com/webhooks/twilio/{world.tenant_a}"
    form = {"AccountSid": SID, "From": "+12175550111", "Body": "Is the course still open?",
            "To": FROM}
    r = client.post(f"/webhooks/twilio/{world.tenant_a}", data=form,
                    headers={"X-Twilio-Signature": _sign(url, form)})
    assert r.status_code == 200
    t = owner_db.scalar(select(Ticket).where(Ticket.tenant_id == world.tenant_a,
                                             Ticket.channel == "sms"))
    assert t.from_address == "+12175550111" and t.mood == "calm"


def test_console_shows_interrupts_and_the_company_signal(client, world, alice, make_token,
                                                         maker, owner_db, drain):
    from test_console_ui import console

    t = world.tenant_a
    client.post(f"/tenants/{t}/tickets", headers=alice, json={
        "business_id": str(world.biz_a), "channel": "email", "from_address": "x@y.example",
        "subject": "Furious", "body": "Worst course ever, this is a scam!!!"})
    client.post(f"/tenants/{t}/invoices", headers=alice, json={
        "business_id": str(world.biz_a), "customer": "Acme", "amount_cents": 5000})
    _scan(client, world, alice, maker)
    with console(client, world, make_token(world.alice)) as (page, errors):
        row = page.wait_for_selector(".sg-int.sg-angry_customer")
        assert "Angry customer" in row.text_content()
        assert page.is_checked("#sg-scan")
        page.click(f".co-card[data-company='{world.biz_a}']")
        page.wait_for_selector("#co-tickets .mood-angry")
        inv = page.wait_for_selector("#co-invoices li:has-text('draft')")
        inv.query_selector("button").click()
        page.wait_for_selector("#co-invoices li:has-text('sent')")
        page.click("#co-close")
        page.click(".sg-int.sg-angry_customer button")
        page.wait_for_selector(".sg-int.sg-angry_customer", state="detached")
        assert errors == []


def test_an_invoice_reminder_asks_with_the_exact_email(monkeypatch):
    """ADR-166: the yes for a reminder shows the address, subject and every word, and it
    always asks (no autonomy level or Launch sends it on its own). Nothing is sent before."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from jackson_api.connectors import email as E
    from jackson_api.policy import Category

    sent, asked = [], []
    backend = SimpleNamespace(default_from="me@x.test",
                              send=lambda **k: sent.append(k) or "msg-1")
    monkeypatch.setattr(E, "email_backend", lambda: backend)
    inv = SimpleNamespace(tenant_id="t", status="sent", email="pat@acme.test", number="INV-7",
                          customer="Pat", amount_cents=12000, reminders_sent=0,
                          due_at=datetime.now(UTC) - timedelta(days=31))

    class Stop(Exception):
        pass

    @contextmanager
    def db_session():
        yield SimpleNamespace(get=lambda *a: inv, rollback=lambda: None, commit=lambda: None)

    def authorize(action):
        asked.append(action)
        raise Stop  # the task waits for Steady here

    ctx = SimpleNamespace(input={"invoice_id": str(uuid.uuid4())}, tenant_id="t",
                          db_session=db_session, authorize=authorize)
    with pytest.raises(Stop):
        S.remind_handler(ctx)
    a = asked[0]
    assert a.category == Category.OUTBOUND_CAMPAIGN and a.always_ask is True
    assert "pat@acme.test" in a.description and "Subject: Reminder: invoice INV-7" in \
        a.description
    assert "A friendly reminder that invoice INV-7 for $120.00 was due 31 day(s) ago" in \
        a.description
    assert sent == []
