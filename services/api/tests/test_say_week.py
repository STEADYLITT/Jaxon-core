"""ADR-157: once a week, STU's 'what to say' set: 3 posts, 2 DMs and 1 email, each with
version A and B and the REAL checkout link, from real Whop and lead rows. Posts wait for
Post; the DMs and the email wait in Approvals (words only, never sent)."""

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz, whop  # noqa: F401

from jackson_api import say_week as S
from jackson_api.db import bind_tenant
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import Approval, Contact, ContentItem, Task, User
from jackson_api.models_ai import ModelRouter
from jackson_api.models_ai.base import ModelResponse
from jackson_api.reality import PLACEHOLDER
from jackson_api.worker import Worker

LINK = "https://whop.com/checkout/plan_49"
STU = "Steady Trades University"


def _v(angle, text, subject=None):
    return {"angle": angle, "text": text, **({"subject": subject} if subject else {})}


class Fake:
    """A LIVE-mode stand-in for Claude that answers the weekly-set schema."""
    name = "anthropic"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def complete(self, req, model):
        self.calls.append(req)
        post = {"cta": "Join the lessons here:",
                "a": {"angle": "quick tip", "hook": "Measure twice before cutting PEX",
                      "body": "One habit saves a callback. Steady Trades University shows "
                              "the rest."},
                "b": {"angle": "the problem", "hook": "Callbacks eat your weekend",
                      "body": "Most come from one rushed cut. Steady Trades University "
                              "fixes the habit."}}
        dm = {"cta": "Here's where to join:",
              "a": _v("helpful nudge", "Hi, thanks for asking about Steady Trades University."
                                       " The first lesson covers the cuts most people rush."),
              "b": _v("one question", "Hi, what trade are you starting in? Steady Trades "
                                      "University has a lesson for it.")}
        email = {"cta": "Join here:",
                 "a": _v("what's inside", "Steady Trades University is short video lessons "
                                          "for people learning a trade.", "Inside STU"),
                 "b": _v("the problem", "Most callbacks come from one rushed habit. Steady "
                                        "Trades University fixes it.", "One habit")}
        out = {"posts": [post] * 3, "dms": [dm, dm], "email": email}
        return ModelResponse(text=json.dumps(out), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=10,
                             output_tokens=10, cost_usd_micros=100)


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def _uid(owner_db, world):
    return owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))


def _lead(owner_db, world, biz, name="Pat Rivera", email="pat@example.com"):
    owner_db.add(Contact(tenant_id=world.tenant_a, business_id=biz, name=name,
                         email=email, source_type="inbound", source_ref="whop waitlist form",
                         lawful_basis="consent", dedupe_key=f"l-{uuid.uuid4().hex[:8]}"))
    owner_db.commit()


def _synced(owner_db, world, maker):
    """STU with its real Whop rows (one active, one lapsed member) and its checkout."""
    from jackson_api import whop_sync as WS

    biz = courses_biz(owner_db, world, name=STU)
    WS.ensure(owner_db, world.tenant_a, _uid(owner_db, world), {"WHOP_API_KEY": "k"})
    Worker(maker, retry_base_seconds=0).run_once()
    return biz


def _run(maker, fake=None, n=6):
    w = Worker(maker, retry_base_seconds=0,
               **({"router": ModelRouter(providers={"anthropic": fake})} if fake else {}))
    for _ in range(n):
        w.run_once()


def test_audiences_come_from_real_rows(world, owner_db, maker, drain, whop):  # noqa: F811
    biz = courses_biz(owner_db, world, name=STU)
    bind_tenant(owner_db, world.tenant_a)
    none = S.audiences(owner_db, world.tenant_a, biz)
    assert [a["key"] for a in none] == ["replies", "replies"]
    assert all(a["count"] == 0 and "no real person" in a["why"] for a in none)
    assert S.email_audience(owner_db, world.tenant_a, biz)["count"] == 0
    _lead(owner_db, world, biz)
    aud = S.audiences(owner_db, world.tenant_a, biz)
    assert aud[0]["key"] == "leads" and aud[0]["count"] == 1
    assert aud[0]["names"] == ["Pat Rivera"]
    em = S.email_audience(owner_db, world.tenant_a, biz)
    assert em["key"] == "leads_email" and em["count"] == 1


def test_the_weekly_set_is_3_posts_2_dms_1_email_with_a_b_and_the_real_link(
        client, world, h, owner_db, maker, drain, whop, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    biz = _synced(owner_db, world, maker)
    _lead(owner_db, world, biz)
    assert S.start(owner_db, world.tenant_a, _uid(owner_db, world))
    owner_db.commit()
    assert S.start(owner_db, world.tenant_a, _uid(owner_db, world)) is None  # one at a time
    fake = Fake()
    _run(maker, fake)
    call = next(r for r in fake.calls if r.json_schema is S.SCHEMA)
    sent = json.loads(call.user)
    assert [a["who"] for a in sent["dm_audiences"]] == ["newest leads", "lapsed members"]
    assert sent["facts"]["real_checkout_link"] is True and "No links" in call.system

    owner_db.expire_all()
    bind_tenant(owner_db, world.tenant_a)
    posts = owner_db.scalars(select(ContentItem).where(
        ContentItem.business_id == biz, ContentItem.title.like("%say today%"))
        .order_by(ContentItem.title)).all()
    assert len(posts) == 3
    for p in posts:
        assert p.body.endswith(f"Join the lessons here: {LINK}\n\n{DISCLAIMER}")  # ADR-160
        assert p.ab["b"]["body"].endswith(f"{LINK}\n\n{DISCLAIMER}") and p.ab["b"]["body"] != p.body
        assert p.status in ("in_review", "draft") and p.approved_by is None  # not posted

    assert not owner_db.scalars(select(Approval).where(
        Approval.tenant_id == world.tenant_a, Approval.status == "pending")).all()

    # next week's set is already queued, 7 days out, and nothing holds it
    nxt = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a,
                                              Task.kind == S.KIND,
                                              Task.status == "queued")).all()
    assert len(nxt) == 1
    assert nxt[0].next_attempt_at - datetime.now(UTC) > timedelta(days=6)

    # Home's card: today's post and the 2 DMs + 1 email, each A and B, waiting for a yes
    say = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()["say"]
    s = say["set"]
    assert s["link_real"] and not s["mock"] and s["waiting"] == 3 and say["next_at"]
    assert s["today_post"]["today"] and s["today_post"]["angle_b"] == "the problem"
    m = {x["key"]: x for x in s["messages"]}
    assert list(m) == ["dm1", "dm2", "email1"]
    assert m["dm1"]["to"]["who"] == "newest leads" and m["dm1"]["to"]["count"] == 1
    assert m["dm1"]["to"]["names"] == ["Pat Rivera"]  # the owner sees who, as they gave it
    assert m["dm2"]["to"]["who"] == "lapsed members" and m["dm2"]["to"]["count"] == 1
    assert m["email1"]["to"]["who"] == "leads with an email address"
    for x in m.values():
        assert x["status"] == "waiting"
        assert x["a"]["text"].endswith(LINK) or x["a"]["text"].endswith(
            "Reply STOP and we won't email you again.")
        assert LINK in x["b"]["text"] and x["a"]["angle"] != x["b"]["angle"]
        assert {c["key"]: c["ok"] for c in x["a"]["checks"]}["link"] is True
    assert m["dm1"]["a"]["text"].startswith("Hi, thanks for asking")
    assert m["email1"]["a"]["subject"] == "Inside STU" and m["email1"]["b"]["subject"]
    assert "Reply STOP" in m["email1"]["b"]["text"]

    # approving B approves the words only: saved, audited, nothing sent
    r = client.post(f"/tenants/{world.tenant_a}/app/say/decide", headers=h,
                    json={"run_id": s["run_id"], "key": "dm1", "choice": "B"})
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False and r.json()["text"] == m["dm1"]["b"]["text"]
    assert r.json()["job"]["label"] == "Queued"  # ADR-217
    client.post(f"/tenants/{world.tenant_a}/app/say/decide", headers=h,
                json={"run_id": s["run_id"], "key": "email1", "choice": "reject"})
    s2 = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()["say"]["set"]
    st = {x["key"]: x["status"] for x in s2["messages"]}
    assert st == {"dm1": "approved_B", "dm2": "waiting", "email1": "rejected"}
    assert s2["waiting"] == 1
    bad = client.post(f"/tenants/{world.tenant_a}/app/say/decide", headers=h,
                      json={"run_id": s["run_id"], "key": "dm9", "choice": "A"})
    assert bad.status_code == 422
    owner_db.expire_all()
    from jackson_api.models import AuditEvent

    assert owner_db.scalar(select(AuditEvent).where(AuditEvent.tenant_id == world.tenant_a,
                                                    AuditEvent.action == "say.decided"))
    assert not owner_db.scalars(select(Task).where(
        Task.tenant_id == world.tenant_a,
        Task.kind.in_(("outreach_send", "content_publish")))).all()


def test_a_member_who_is_not_the_owner_sees_no_names_and_cannot_approve(
        client, world, make_token, owner_db, maker, drain, whop, monkeypatch):  # noqa: F811
    from jackson_api.models import Membership

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    biz = _synced(owner_db, world, maker)
    _lead(owner_db, world, biz)
    S.start(owner_db, world.tenant_a, _uid(owner_db, world))
    owner_db.commit()
    _run(maker, Fake())
    bob = owner_db.scalar(select(User.id).where(User.auth_subject == world.bob))
    has = owner_db.scalar(select(Membership).where(Membership.tenant_id == world.tenant_a,
                                                   Membership.user_id == bob))
    if has is None:
        owner_db.add(Membership(tenant_id=world.tenant_a, user_id=bob, role="admin"))
    else:
        has.role = "admin"
    owner_db.commit()
    hb = auth(make_token, world.bob)
    s = client.get(f"/tenants/{world.tenant_a}/app/home", headers=hb).json()["say"]["set"]
    assert all("names" not in m["to"] for m in s["messages"])
    r = client.post(f"/tenants/{world.tenant_a}/app/say/decide", headers=hb,
                    json={"run_id": s["run_id"], "key": "dm1", "choice": "A"})
    assert r.status_code == 403


def test_without_a_real_link_every_draft_carries_the_placeholder(
        world, owner_db, maker, drain, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.delenv("WHOP_API_KEY", raising=False)
    biz = courses_biz(owner_db, world, name=STU)
    S.start(owner_db, world.tenant_a, _uid(owner_db, world))
    owner_db.commit()
    _run(maker, Fake(), 4)
    owner_db.expire_all()
    bind_tenant(owner_db, world.tenant_a)
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == biz)).all()
    assert len(posts) == 3 and all(p.body.endswith(f"{PLACEHOLDER}\n\n{DISCLAIMER}") for p in posts)
    s = S.latest(owner_db, world.tenant_a)["set"]
    assert not s["link_real"]
    dms = [m for m in s["messages"] if m["kind"] == "dm"]
    assert [m["to"]["who"] for m in dms] == ["anyone who replies to a post"] * 2
    assert all("no real person matched yet" in m["to"]["why"] for m in dms)
    for m in s["messages"]:
        assert PLACEHOLDER in m["a"]["text"]
        assert {c["key"]: c["ok"] for c in m["a"]["checks"]}["link"] is False


def test_with_no_claude_key_the_set_is_marked_mock(client, world, h, owner_db, maker, drain,
                                                   monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    courses_biz(owner_db, world, name=STU)
    r = client.post(f"/tenants/{world.tenant_a}/app/say/start", headers=h)
    assert r.status_code == 200 and "queued" in r.json()["queued"]
    _run(maker, None, 4)
    s = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()["say"]["set"]
    assert s["mock"] is True
    assert all(m["a"]["text"].startswith("[MOCK]") and m["b"] is None
               for m in s["messages"])


def test_no_stu_no_set(client, world, h):
    r = client.post(f"/tenants/{world.tenant_a}/app/say/start", headers=h)
    assert r.status_code == 409 and "isn't set up" in r.json()["detail"]
    assert client.get(f"/tenants/{world.tenant_a}/app/home",
                      headers=h).json()["say"] == {"set": None, "next_at": None}


def test_on_deploy_the_set_is_queued_once(world, owner_db):
    courses_biz(owner_db, world, name=STU)
    uid = _uid(owner_db, world)
    assert S.ensure(owner_db, world.tenant_a, uid)
    assert S.ensure(owner_db, world.tenant_a, uid) == []


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_home_shows_what_to_say_today(client, world, make_token, owner_db, maker, drain,
                                      whop, monkeypatch, where):  # noqa: F811
    from test_console_ui import console

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    biz = _synced(owner_db, world, maker)
    _lead(owner_db, world, biz)
    S.start(owner_db, world.tenant_a, _uid(owner_db, world))
    owner_db.commit()
    _run(maker, Fake())
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    shots = os.environ.get("CONSOLE_SHOTS")
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#say57 .say-msgs li")
        head = page.inner_text("#say57 .say-head")
        assert "3 posts, 2 DMs, 1 email" in head and "3 waiting for your yes" in head
        assert "Today's post" in page.inner_text("#say57 .say-today")
        items = page.locator("#say57 .say-msgs > li")
        assert items.count() == 3
        first = items.nth(0).inner_text()
        assert "DM 1 to newest leads (1 real)" in first and "Pat Rivera" in first
        assert "Email to leads with an email address" in items.nth(2).inner_text()
        page.click("#say57 li[data-key=dm1] details.say-b summary")
        assert LINK in page.inner_text("#say57 li[data-key=dm1] details.say-b pre")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if shots:
            page.locator("#say57").screenshot(path=f"{shots}/{where}-say-today.png")
        page.click("#say57 li[data-key=dm1] button.say-yb")
        page.wait_for_selector("#say57 li[data-key=dm1].say-approved_B")
        assert "2 waiting for your yes" in page.inner_text("#say57 .say-head")
        page.click("#say57 a.say-go")
        y = None
        for _ in range(25):  # the page keeps pulling the section up while Home loads
            page.wait_for_timeout(200)
            box = page.locator("#posts44").bounding_box()
            y = box and box["y"]
            if y is not None and abs(y) < 200:
                break
        assert y is not None and abs(y) < 200, y
        assert errors == [], errors
