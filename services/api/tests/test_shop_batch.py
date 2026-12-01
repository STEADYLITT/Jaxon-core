"""ADR-094: Shopify drafts ready to approve. STU's real Whop offers (products and real
prices from paid sales) are staged as one batch; ONE approval creates every product as a
verified Shopify DRAFT; nothing is published or made active. No paid sale, no draft."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_drafting import FakeClaude
from test_whop import courses_biz

from jackson_api.connectors import whop as W
from jackson_api.models import Approval, ShopProduct, Task
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import Worker

PAYMENTS = [
    {"id": "p1", "status": "paid", "total": {"amount": "49.00"}, "product": {"id": "prod_a",
                                                            "title": "Trades Blueprint"}},
    {"id": "p2", "status": "paid", "total": {"amount": "49.00"}, "product": {"id": "prod_a",
                                                            "title": "Trades Blueprint"}},
    {"id": "p3", "status": "paid", "total": {"amount": "99.00"}, "product": {"id": "prod_b",
                                                            "title": "Inner Circle"}},
    {"id": "p4", "status": "refunded", "total": {"amount": "19.00"}, "product": {"id": "prod_c",
                                                                "title": "Never sold"}},
]


class FakeWhop:
    def __init__(self, rows):
        self.rows = rows

    def payments(self):
        return iter(self.rows)


class Writer(FakeClaude):
    def complete(self, req, model):
        import json

        from jackson_api.models_ai.base import ModelResponse

        self.calls += 1
        f = json.loads(req.user)["facts"]
        return ModelResponse(text=json.dumps({"text": f"{f['product']}: learn the trade "
                                              f"with {f['brand']}.\nStart today."}),
                             provider="anthropic", model="claude-opus-5-5", mode="live",
                             cost_usd_micros=1000)


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def stage(client, world, alice, owner_db, monkeypatch, rows):
    monkeypatch.setenv("WHOP_API_KEY", "whop-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(W, "client", lambda: FakeWhop(rows))
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    g = client.post(f"/tenants/{world.tenant_a}/tool-grants", headers=alice,
                    json={"tool_name": "shopify.drafts", "business_id": str(stu)})
    assert g.status_code == 201, g.text
    r = client.post(f"/tenants/{world.tenant_a}/shop/batch", headers=alice, json={})
    assert r.status_code == 202, r.text
    assert r.json()["published"] is False
    return stu


def test_one_yes_creates_verified_drafts_from_real_offers(client, world, alice, maker,
                                                          owner_db, drain, monkeypatch):
    stage(client, world, alice, owner_db, monkeypatch, PAYMENTS)
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": Writer()}))
    for _ in range(3):
        w.run_once()
    asks = owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()
    assert len(asks) == 1  # ONE approval for the whole batch
    a = asks[0]
    assert a.category == "sandbox_change" and "Create 2 Shopify DRAFT product(s)" in \
        a.description
    assert "Trades Blueprint · $49.00 (real Whop price, 2 paid sale(s))" in a.description
    assert "Inner Circle · $99.00" in a.description and "Never sold" not in a.description
    assert "Written by Claude" in a.description
    assert owner_db.scalar(select(ShopProduct.id).where(
        ShopProduct.tenant_id == world.tenant_a)) is None  # nothing before the yes
    client.post(f"/tenants/{world.tenant_a}/approvals/{a.id}/decision", headers=alice,
                json={"decision": "approve"})
    for _ in range(3):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.id == a.task_id))
    owner_db.refresh(t)
    assert t.status == "succeeded", t.error
    assert t.output["staged"] == 2 and t.output["published"] is False
    rows = owner_db.scalars(select(ShopProduct).where(
        ShopProduct.tenant_id == world.tenant_a)).all()
    assert sorted((p.title, p.price_cents, p.status, p.verified) for p in rows) == [
        ("Inner Circle", 9900, "DRAFT", True), ("Trades Blueprint", 4900, "DRAFT", True)]
    assert owner_db.scalar(select(Approval.id).where(
        Approval.tenant_id == world.tenant_a, Approval.status == "pending")) is None


def test_no_paid_sales_no_drafts(client, world, alice, maker, owner_db, drain, monkeypatch):
    stage(client, world, alice, owner_db, monkeypatch, PAYMENTS[3:])
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                           Task.kind == "shopify_batch"))
    owner_db.refresh(t)
    assert t.status == "succeeded" and t.output["staged"] == 0
    assert "Rule Zero" in t.output["summary"]


def test_only_the_owner_stages(client, world, make_token):
    viewer = auth(make_token, world.carol)  # a viewer of A can't stage drafts
    r = client.post(f"/tenants/{world.tenant_a}/shop/batch", headers=viewer, json={})
    assert r.status_code == 403
