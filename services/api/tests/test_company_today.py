"""ADR-089: each company's one-screen daily page in the City: what came in, what went out,
key numbers and what waits on Steady. Real rows only; MOCK stand-ins shown apart."""

from datetime import UTC, datetime

import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api.models import ContentItem, RevenueEntry, User


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_today_is_real_and_mock_is_apart(client, world, alice, owner_db):
    from jackson_api.db import bind_tenant

    bind_tenant(owner_db, world.tenant_a)
    who = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=world.biz_a, kind="actual",
                              amount_cents=4900, currency="USD", period="2026-11",
                              source="whop", reference="whop:p_today"))
    for pid in ("mock-post-1", "real_1"):
        owner_db.add(ContentItem(tenant_id=world.tenant_a, business_id=world.biz_a,
                                 channel="x", kind="post", title="t", body="b",
                                 status="published", external_post_id=pid, approved_by=who,
                                 approved_at=datetime.now(UTC)))
    owner_db.add(ContentItem(tenant_id=world.tenant_a, business_id=world.biz_a, channel="x",
                             kind="post", title="d", body="b", status="draft"))
    owner_db.commit()
    t = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/today",
                   headers=alice).json()
    assert t["came_in"]["sales_usd"] == 49.0
    assert t["went_out"]["posts"] == 1 and t["went_out"]["posts_mock"] == 1
    assert t["went_out"]["drafts_waiting"] == 1
    m = client.get(f"/tenants/{world.tenant_a}/companies-morning", headers=alice).json()
    assert "MOCK, not counted: 1 posts" in m["text"]
    other = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_b}/today",
                       headers=alice)
    assert other.status_code == 404  # another tenant's company


def test_the_city_company_panel_opens_on_today(client, world, make_token, maker, owner_db,
                                              drain):
    from test_city_ui import city, until

    from jackson_api.worker import Worker

    Worker(maker).city_heartbeat()
    with city(client, world, make_token(world.alice)) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'company', id: '{world.biz_a}'}})")
        page.wait_for_selector("[data-panel=company] .today")
        txt = page.text_content("[data-panel=company] .today")
        for f in ("Came in", "Went out", "Numbers", "Waiting on your yes"):
            assert f in txt
        assert problems == [], problems
