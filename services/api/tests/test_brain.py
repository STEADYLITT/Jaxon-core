"""ADR-110: the Second Brain graph: real memories, businesses and customers; customer names
and owner-only memories for the owner only; nothing invented."""

import pytest
from conftest import auth
from test_whop import courses_biz

from jackson_api.db import bind_tenant
from jackson_api.models import WhopMember


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def remember(client, world, h, content, key=None, scope="tenant", biz=None):
    r = client.post(f"/tenants/{world.tenant_a}/memory", headers=h, json={
        "kind": "business_fact", "epistemic": "fact", "content": content, "key": key,
        "access_scope": scope, "business_id": biz})
    assert r.status_code == 201, r.text


def test_brain_graph_and_name_privacy(client, world, alice, owner_db, make_token):
    empty = client.get(f"/tenants/{world.tenant_a}/city/brain", headers=alice).json()
    assert {n["type"] for n in empty["nodes"]} <= {"core", "business"}
    nb = empty["counts"]["business"]
    biz = str(courses_biz(owner_db, world, name="Steady Trades University"))
    remember(client, world, alice, "Course price is $49", key="stu.price", biz=biz)
    remember(client, world, alice, "Buyers ask for a refund window", key="stu.refunds", biz=biz)
    remember(client, world, alice, "Steady's private margin target", scope="owner_only")
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add_all([
        WhopMember(tenant_id=world.tenant_a, membership_id="m1", business_id=biz,
                   status="active", name="Dana Real", purchases=[{"amount": "49.00"}]),
        WhopMember(tenant_id=world.tenant_a, membership_id="m2", business_id=biz,
                   status="active")])  # no name: never shown, never invented
    owner_db.commit()
    g = client.get(f"/tenants/{world.tenant_a}/city/brain", headers=alice).json()
    assert g["counts"] == {"business": nb + 1, "hub": 1, "memory": 3, "customer": 1}
    labels = {n["label"] for n in g["nodes"]}
    assert "Dana Real" in labels and "Business facts" in labels
    mems = [n["id"] for n in g["nodes"] if n["type"] == "memory" and n["label"].startswith("stu.")]
    assert len(mems) == 2 and all([m, f"b:{biz}"] in g["edges"] for m in mems)
    viewer = client.get(f"/tenants/{world.tenant_a}/city/brain",
                        headers=auth(make_token, world.carol)).json()
    text = str(viewer)
    assert "Dana Real" not in text and "private margin" not in text
    assert viewer["counts"]["memory"] == 2 and viewer["names_shown"] is False
    agg = next(n for n in viewer["nodes"] if n["type"] == "customers")
    assert agg["label"] == "2 customers" and "owner only" in agg["note"]
    assert client.get(f"/tenants/{world.tenant_b}/city/brain", headers=alice).status_code in (
        403, 404)
