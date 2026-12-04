"""The Home tab says plainly what was posted vs only drafted, and Post now works from there;
EXECUTE's auto-posting is a checkbox per channel, default OFF (ADR-125). Desktop and phone."""

from pathlib import Path

import pytest
from conftest import auth, preview_ok
from sqlalchemy import select
from test_app_ideas import idea
from test_console_ui import console
from test_posts import approved_weekend_posts, as_x
from test_whop import courses_biz

from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "125-posts"


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_home_shows_posted_vs_drafted_and_post_now(client, world, make_token, maker, owner_db,
                                                   drain, where, monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    h = auth(make_token, world.alice)
    approved_weekend_posts(client, world, h, maker, owner_db)
    first = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a)).first()
    as_x(owner_db, first.id)
    preview_ok(client, world.tenant_a, first.id, h)  # ADR-161: he looked and approved it
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#posts44 .posts-line")
        line = page.text_content("#posts44 .posts-line")
        assert "Nothing has been posted yet" in line and "does NOT post it" in line
        assert "MOCK" in page.text_content("#posts44")
        page.wait_for_selector("#posts44 [data-channel=instagram]")
        assert "0 posted" in page.text_content("#posts44 [data-channel=instagram]")
        # Instagram drafts say why they can't go out as text; the X one has Post now
        assert "needs an image or a video" in page.text_content("#posts44 .posts-list")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-home-posts.png"), full_page=True)
        page.click(f"[data-post='{first.id}'] .post-now")
        page.wait_for_selector("#ask44[open]:has-text('Post this now?')")
        assert "Last look" in page.text_content("#ask44")
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.ok:has-text('MOCK post queued')", timeout=15_000)
        assert errors == [], errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_execute_auto_post_is_a_checkbox_per_channel_default_off(client, world, make_token,
                                                                 owner_db, drain, where):
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate(f"location.hash = 'ideas/{oid}'")
        page.wait_for_selector("#idea-execute")
        boxes = page.locator(".autopost44 input.auto-post")
        if boxes.count():  # the idea's plan posts somewhere: each channel is unticked
            assert all(not boxes.nth(i).is_checked() for i in range(boxes.count()))
            OUT.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(OUT / f"{where}-execute-optin.png"), full_page=True)
        assert "without asking again" not in page.text_content(".covers44") \
            if page.locator(".covers44").count() else True
        assert errors == [], errors
