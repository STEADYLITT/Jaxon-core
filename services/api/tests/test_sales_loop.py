"""ADR-079: the Whop sales loop. A verified Whop payment shows up in the City and console
within seconds, updates revenue once, and starts the CFO's receipt check and the CRO's
thank-you and welcome drafts, which wait for Steady's approval. MOCK until the secret."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz, signed, whop  # noqa: F401

from jackson_api.models import Approval, Event, Interrupt, RevenueEntry, Task
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def pay_event(biz, pid="pay_loop", total="49.00"):
    return {"type": "payment.succeeded", "data": {
        "id": pid, "status": "paid", "currency": "usd",
        "total": {"amount": total, "currency": "usd", "decimals": 2, "display_decimals": 2},
        "refunded_amount": {"amount": "0.00", "currency": "usd", "decimals": 2,
                            "display_decimals": 2},
        "created_at": "2026-11-29T10:00:00Z",
        "product": {"id": "prod_R", "title": "Replay Trainer"},
        "user": {"name": "Sam Rivera", "email": "sam@example.test"},
        "metadata": {"jackson_business_id": str(biz)}}}


def test_without_the_secret_it_is_mock_and_named(client, world, alice, monkeypatch):
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    rows = {r["id"]: r for r in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=alice).json()}
    assert rows["whop_loop"]["mode"] == "MOCK"
    assert rows["whop_loop"]["missing"] == ["WHOP_WEBHOOK_SECRET"]
    raw, h = signed(pay_event(world.biz_a))
    r = client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=h)
    assert r.status_code == 503 and "WHOP_WEBHOOK_SECRET" in r.text


def test_a_sale_lights_the_city_and_cfo_cro_draft_for_approval(
        client, world, alice, maker, owner_db, drain, whop, monkeypatch):  # noqa: F811
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    biz = courses_biz(owner_db, world)
    rows = {r["id"]: r for r in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=alice).json()}
    assert rows["whop_loop"]["mode"] == "LIVE"
    raw, h = signed(pay_event(biz))
    assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                       headers=h).json()["recorded"] == "sale"
    # revenue once, and the City / console event right away (before any worker runs)
    assert owner_db.scalar(select(RevenueEntry.amount_cents).where(
        RevenueEntry.reference == "whop:pay_loop")) == 4900
    ev = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                             Event.type == "revenue.recorded"))
    assert ev.payload["source"] == "whop" and ev.payload["amount_cents"] == 4900
    home = client.get(f"/tenants/{world.tenant_a}/jackson/home", headers=alice).json()
    assert any("Revenue $49.00 (Whop)" in a["text"] for a in home["activity"])
    # a replayed event starts nothing new
    raw2, h2 = signed(pay_event(biz))
    client.post(f"/webhooks/whop/{world.tenant_a}", content=raw2, headers=h2)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    kinds = {t.kind: t.status for t in owner_db.scalars(select(Task).where(
        Task.tenant_id == world.tenant_a, Task.kind.in_(
            ("receipt_check", "sale_thanks", "sale_onboard")))).all()}
    assert kinds["receipt_check"] == "succeeded"
    assert kinds["sale_thanks"] == "waiting_approval" == kinds["sale_onboard"]
    asks = owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()
    text = "\n".join(a.description for a in asks)
    assert len(asks) == 2 and "Thank you for buying Replay Trainer" in text
    assert "$49.00" in text and "Welcome to Replay Trainer" in text and "Sam" in text
    # Steady says yes to the thank-you: email is MOCK, so nothing is sent; it says why
    thanks = next(a for a in asks if "thank-you" in a.description)
    r = client.post(f"/tenants/{world.tenant_a}/approvals/{thanks.id}/decision", headers=alice,
                    json={"decision": "approve"})
    assert r.status_code == 200, r.text
    for _ in range(2):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                           Task.kind == "sale_thanks"))
    owner_db.refresh(t)
    assert t.status == "succeeded" and t.output["sent"] is False
    assert "RESEND_API_KEY" in t.output["reason"]


def test_an_odd_payment_raises_the_interrupt(client, world, alice, maker, owner_db, drain,
                                             whop):  # noqa: F811
    """The CFO checks the recorded sale against what Whop reported; a mismatch reaches
    Steady as the weird-payment interrupt (nothing is changed by hand)."""
    from jackson_api import sales_loop

    biz = courses_biz(owner_db, world)
    raw, h = signed(pay_event(biz, pid="pay_odd"))
    client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=h)
    owner_db.execute(RevenueEntry.__table__.update().where(
        RevenueEntry.reference == "whop:pay_odd").values(amount_cents=100))  # tampered row
    owner_db.commit()
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    i = owner_db.scalar(select(Interrupt).where(Interrupt.tenant_id == world.tenant_a,
                                                Interrupt.kind == "weird_payment"))
    assert i is not None and "amount differs" in i.summary
    assert sales_loop.loop_stats(owner_db, world.tenant_a)["runs"] == 3
