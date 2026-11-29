"""ADR-082: Rule Zero audit fixes. MOCK stand-in posts and emails never count as real posts
or emails; a client's share view doesn't claim agents are online; model estimates say so."""

import pytest
from conftest import auth

from jackson_api import company as CO
from jackson_api.models import ContentItem


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_mock_posts_are_not_counted_as_published(owner_db, world):
    from datetime import UTC, datetime

    from sqlalchemy import select

    from jackson_api.db import bind_tenant
    from jackson_api.models import User

    bind_tenant(owner_db, world.tenant_a)
    who = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    for pid in ("mock-post-abc", "1789_real"):
        owner_db.add(ContentItem(tenant_id=world.tenant_a, business_id=world.biz_a,
                                 channel="x", kind="post", title="t", body="b",
                                 status="published", external_post_id=pid,
                                 approved_by=who, approved_at=datetime.now(UTC)))
    owner_db.commit()
    k = CO.kpis(owner_db, world.tenant_a, world.biz_a, ["content_published_7d"])
    assert k["content_published_7d"]["value"] == 1


def test_share_view_does_not_claim_online(client, world, alice, monkeypatch):
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    r = client.post(f"/tenants/{world.tenant_a}/city/shares", headers=alice,
                    json={"business_id": str(world.biz_a), "days": 7})
    s = client.get(f"/city/share/{r.json()['token']}/state").json()
    assert all(a["online"] is False for a in s["agents"])  # nothing running: not online
