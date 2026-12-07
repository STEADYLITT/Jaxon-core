"""ADR-183: organic post drafts for custom builds and the AI sales coach. Four each, in
Preview, refused while the booking link is a placeholder."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_marketing import sv

from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}


def test_posts_wait_in_preview_and_need_the_real_link(client, world, make_token, owner_db,
                                                      monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/marketing/posts/prepare"
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    sv(owner_db, world)
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 8
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%(ADR-183)"))).all()
    assert len(rows) == 8 and not any("Missed" in r.title for r in rows)
    assert not any((r.review or {}).get("held") for r in rows)
    no = client.post(f"/tenants/{world.tenant_a}/content/{rows[0].id}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "checkout_placeholder"
    assert client.post(u, headers=auth(make_token, world.carol), json={}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_posts_button_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-posts-prepare")
        page.click("#kt175 .kt-posts-prepare")
        page.wait_for_selector("text=8 post drafts in Preview")
        assert errors == [], errors
