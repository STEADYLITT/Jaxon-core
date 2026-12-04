"""Posted vs only drafted (ADR-125). Approving a weekend post in Approvals used to keep its
text in a task result only: nothing could ever post it. Now it becomes a real post item
that waits for Steady's Post press; "Posted" counts only what Upload-Post confirmed, with
its link, and a MOCK publish is never called posted."""

from datetime import UTC, datetime, timedelta

from conftest import auth, preview_ok
from sqlalchemy import select, update
from test_drafting import ends
from test_offer_push import whop_rows
from test_social import live  # noqa: F401  (fixture)
from test_whop import courses_biz

from jackson_api.models import Approval, ContentItem, Task
from jackson_api.worker import Worker


def approved_weekend_posts(client, world, h, maker, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=h,
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    for a in owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                     Approval.status == "pending")).all():
        r = client.post(f"/tenants/{world.tenant_a}/approvals/{a.id}/decision", headers=h,
                        json={"decision": "approve"})
        assert r.status_code == 200, r.text
    for _ in range(4):
        w.run_once()
    return w


def as_x(owner_db, cid):
    """A text post on X (Upload-Post posts text there)."""
    owner_db.execute(update(ContentItem).where(ContentItem.id == cid).values(channel="x"))
    owner_db.commit()
    owner_db.expire_all()


def due_now(owner_db):
    owner_db.execute(update(Task).where(Task.kind == "content_publish")
                     .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1)))
    owner_db.commit()


def test_an_approved_draft_is_not_posted_until_post_is_pressed(client, world, make_token, maker,
                                                               owner_db, drain, monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    h = auth(make_token, world.alice)
    approved_weekend_posts(client, world, h, maker, owner_db)
    items = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a)).all()
    assert len(items) == 3 and {c.status for c in items} == {"in_review"}
    p = client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()
    assert p["total"]["posted"] == 0 and p["total"]["drafts"] == 3
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    assert "Nothing has been posted yet" in home["posts"]["line"]
    assert "approving a draft does NOT post it" in home["posts"]["line"]
    # Instagram can't take a text-only post: Post says so now, nothing is half-done
    r = client.post(f"/tenants/{world.tenant_a}/content/{items[0].id}/post", headers=h,
                    json={})
    assert r.status_code == 409 and "needs an image or a video" in r.text
    assert owner_db.get(ContentItem, items[0].id).status == "in_review"
    assert client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()[
        "items"][0]["blocked"]
    as_x(owner_db, items[0].id)
    # Post without Upload-Post: it runs, but it is MOCK and never counted as posted
    preview_ok(client, world.tenant_a, items[0].id, h)
    r = client.post(f"/tenants/{world.tenant_a}/content/{items[0].id}/post", headers=h,
                    json={})
    assert r.status_code == 202 and r.json()["mock"] is True
    due_now(owner_db)
    Worker(maker, retry_base_seconds=0).run_once()
    p = client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()
    assert p["total"]["posted"] == 0 and p["total"]["mock_posted"] == 1
    again = client.post(f"/tenants/{world.tenant_a}/content/{items[0].id}/post", headers=h,
                        json={})
    assert again.status_code == 409 and "already" in again.text


def test_post_goes_out_through_upload_post_and_is_counted_with_its_link(
        client, world, make_token, maker, owner_db, drain, live):  # noqa: F811
    h = auth(make_token, world.alice)
    approved_weekend_posts(client, world, h, maker, owner_db)
    c = owner_db.scalars(select(ContentItem).where(ContentItem.tenant_id == world.tenant_a)
                         ).first()
    as_x(owner_db, c.id)
    preview_ok(client, world.tenant_a, c.id, h)
    r = client.post(f"/tenants/{world.tenant_a}/content/{c.id}/post", headers=h, json={})
    assert r.status_code == 202 and r.json()["mock"] is False
    due_now(owner_db)
    Worker(maker, retry_base_seconds=0).run_once()
    p = client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()
    by = {x["channel"]: x for x in p["channels"]}
    assert by["x"]["posted"] == 1 and by["instagram"]["drafts"] == 2
    assert by["x"]["links"][0]["url"] == "https://x.example/p/123"
    assert len(live.calls) == 1  # exactly one real post, only after the press


def test_schedule_waits_for_its_time(client, world, make_token, maker, owner_db, drain,
                                     live):  # noqa: F811
    h = auth(make_token, world.alice)
    approved_weekend_posts(client, world, h, maker, owner_db)
    c = owner_db.scalars(select(ContentItem).where(ContentItem.tenant_id == world.tenant_a)
                         ).first()
    as_x(owner_db, c.id)
    when = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    preview_ok(client, world.tenant_a, c.id, h)
    assert client.post(f"/tenants/{world.tenant_a}/content/{c.id}/post", headers=h,
                       json={"when": when}).status_code == 202
    Worker(maker, retry_base_seconds=0).run_once()
    p = client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()
    assert p["total"]["scheduled"] == 1 and p["total"]["posted"] == 0 and live.calls == []
