"""ADR-147: stronger post drafts (hook, offer, one call to action, the REAL checkout link
added by code) with an A/B variant per draft, a rule-only quality list, and one tap to swap
versions (which clears any approval, like any edit)."""

import json

import pytest
from conftest import auth
from sqlalchemy import select
from test_reality import idea, live_hands  # noqa: F401
from test_whop import courses_biz, whop  # noqa: F401

from jackson_api import copywriting as W
from jackson_api import reality as R
from jackson_api.db import bind_tenant
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import ContentItem, User
from jackson_api.models_ai import ModelRouter
from jackson_api.models_ai.base import ModelResponse
from jackson_api.worker import Worker

LINK = "https://whop.com/checkout/plan_49"


def post(n=1, price=None):
    p = f" It's ${price:g}." if price else ""
    return {"cta": "Join the lessons here:",
            "a": {"angle": "quick tip", "hook": f"Tip {n}: measure twice before cutting PEX",
                  "body": "One habit saves a callback. Steady Trades University shows "
                          f"the rest.{p}"},
            "b": {"angle": "the problem", "hook": f"Callbacks eat your weekend (tip {n})",
                  "body": "Most come from one rushed cut. Steady Trades University fixes "
                          f"the habit.{p}"}}


class Fake:
    """A LIVE-mode stand-in for Claude: posts in A/B shape for POST_SCHEMA, else copy."""
    name = "anthropic"

    def __init__(self, link_in_text=False):
        self.calls, self.link = [], link_in_text

    def available(self):
        return True

    def complete(self, req, model):
        self.calls.append(req)
        if req.json_schema is W.POST_SCHEMA:
            n = json.loads(req.user).get("posts_wanted", 3)
            out = {"posts": [post(i + 1) for i in range(n)]}
        else:
            out = {"headline": "Clip pack", "subhead": "For new clippers", "bullets": ["x"],
                   "offer": "A $19 clip pack", "posts": ["p1", "p2", "p3"]}
        return ModelResponse(text=json.dumps(out), provider="anthropic", model="claude-opus-5-5",
                             mode="live", input_tokens=10, output_tokens=10,
                             cost_usd_micros=100)


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def test_a_post_is_hook_body_cta_and_the_real_link_last():
    got = W.posts([post(1, 49), {"a": None, "b": post(2)["b"], "cta": ""}, "junk"], LINK)
    assert len(got) == 2
    a = got[0]["a"]["text"]
    assert a.startswith("Tip 1: measure twice") and a.endswith(f"Join the lessons here: {LINK}")
    assert got[0]["b"]["text"].startswith("Callbacks eat your weekend")
    assert got[1]["b"] is None and got[1]["a"]["angle"] == "the problem"  # B moved up to A
    assert got[1]["a"]["text"].endswith(f"Get it here: {LINK}")  # a default call to action
    ok = {c["key"]: c for c in W.checks(a, LINK, R.PLACEHOLDER, ["steady trades"], 49)}
    assert all(c["ok"] for c in ok.values()), ok
    assert ok["link"]["words"] == "Checkout link: the real link"
    held = W.posts([post(1)], R.PLACEHOLDER)[0]["a"]["text"]
    bad = {c["key"]: c for c in W.checks(held, R.PLACEHOLDER, R.PLACEHOLDER)}
    assert not bad["link"]["ok"] and "PLACEHOLDER" in bad["link"]["words"]
    weak = {c["key"]: c for c in W.checks("Check this out\n\nstuff\n\nmore " + LINK, LINK,
                                          R.PLACEHOLDER, ["course"], 19)}
    assert not weak["hook"]["ok"] and not weak["offer"]["ok"] and not weak["cta"]["ok"]
    claims = {c["key"]: c for c in W.checks("Guaranteed results\n\nx\n\nGet it " + LINK, LINK,
                                            R.PLACEHOLDER)}
    assert not claims["claims"]["ok"]


def test_swapping_twice_gives_back_the_exact_words():
    p = W.posts([post(1)], LINK)[0]
    ab = W.ab_record(p, LINK, R.PLACEHOLDER)
    body, ab2 = W.swap(ab, p["a"]["text"])
    assert body == p["b"]["text"] and ab2["chosen"] == "B" and ab2["a"]["angle"] == "the problem"
    back, ab3 = W.swap(ab2, body)
    assert back == p["a"]["text"] and ab3["chosen"] == "A"
    with pytest.raises(ValueError):
        W.swap({"a": {}, "b": None}, "x")


def test_stu_week_drafts_carry_a_b_and_the_real_whop_link(client, world, h, owner_db, maker,
                                                         drain, whop, monkeypatch):  # noqa: F811
    from jackson_api import whop_sync as WS

    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    WS.ensure(owner_db, world.tenant_a, uid, {"WHOP_API_KEY": "k"})
    fake = Fake()
    w = Worker(maker, retry_base_seconds=0, router=ModelRouter(providers={"anthropic": fake}))
    for _ in range(3):
        w.run_once()
    stu_call = next(r for r in fake.calls if r.json_schema is W.POST_SCHEMA)
    assert "No links" in stu_call.system and "hook" in stu_call.system  # links come from code
    owner_db.expire_all()
    bind_tenant(owner_db, world.tenant_a)
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)
                             .order_by(ContentItem.title)).all()
    assert len(posts) == 7
    for p in posts:
        # ADR-160: the risk line comes after the link, added by code
        assert p.body.endswith(f"Join the lessons here: {LINK}\n\n{DISCLAIMER}")
        assert p.ab["b"]["body"].endswith(f"{LINK}\n\n{DISCLAIMER}") and p.ab["b"]["body"] != p.body
        assert p.ab["a"]["angle"] == "quick tip" and p.ab["b"]["angle"] == "the problem"
        assert {c["key"]: c["ok"] for c in p.ab["a"]["checks"]}["link"] is True

    # the post card shows A/B with the checks; one tap swaps and clears the approval
    items = {x["id"]: x for x in client.get(f"/tenants/{world.tenant_a}/app/posts",
                                            headers=h).json()["items"]}
    card = items[str(posts[0].id)]["ab"]
    assert card["chosen"] == "A" and card["other_angle"] == "the problem"
    assert any("Hook" in c["words"] for c in card["checks"])
    assert client.post(f"/tenants/{world.tenant_a}/content/{posts[0].id}/approve",
                       headers=h).status_code == 200
    r = client.post(f"/tenants/{world.tenant_a}/content/{posts[0].id}/use-variant", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["body"].startswith("Callbacks eat your weekend") and out["approved_by"] is None
    assert out["status"] in ("in_review", "draft") and out["ab"]["chosen"] == "B"
    back = client.post(f"/tenants/{world.tenant_a}/content/{posts[0].id}/use-variant",
                       headers=h).json()
    assert back["body"] == posts[0].body and back["ab"]["chosen"] == "A"


def test_placeholder_is_replaced_in_both_versions(client, world, h, owner_db, maker, drain,
                                                  monkeypatch):
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0, router=ModelRouter(providers={"anthropic": Fake()}))
    for _ in range(2):
        w.run_once()
    bind_tenant(owner_db, world.tenant_a)
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert posts and all(R.PLACEHOLDER in p.ab["b"]["body"] for p in posts)
    assert all(not {c["key"]: c["ok"] for c in p.ab["a"]["checks"]}["link"] for p in posts)
    ok = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                     json={"business_id": str(stu), "url": "https://steady.example/enroll"})
    assert ok.json()["drafts_updated"] == 7
    owner_db.expire_all()
    for p in owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)):
        assert "https://steady.example/enroll" in p.ab["b"]["body"]
        assert R.PLACEHOLDER not in p.ab["b"]["body"]
        assert {c["key"]: c["ok"] for c in p.ab["a"]["checks"]}["link"] is True


def test_no_second_version_means_no_swap(client, world, h, owner_db):
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, channel="facebook", kind="post", title="t",
                    body="one version", hashtags=[], assets=[], status="draft", review={})
    owner_db.add(c)
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/content/{c.id}/use-variant", headers=h)
    assert r.status_code == 409 and "no second version" in r.text


def test_drafting_gates_version_b_too():
    """A weekend post / offer email: version B passes the same gate or isn't offered."""
    from jackson_api import drafting as D

    facts = {"brand": "STU", "codes": ["BLACKFRIDAY"]}
    assert D.gate("STU: BLACKFRIDAY ends soon. Join here.", facts, "", ["STU", "BLACKFRIDAY"]) \
        == []
    assert "dropped 'BLACKFRIDAY'" in D.gate("STU: join here", facts, "", ["STU", "BLACKFRIDAY"])
    assert D.gate("STU BLACKFRIDAY: 70% off", facts, "", ["STU"])  # an invented number
    assert D.ab_text({"text": "a"}) == ""
    t = D.ab_text({"variant_b": "B words", "angle_b": "the problem", "angle": "quick tip"})
    assert "Version B to test (the problem; version A above is quick tip)" in t


def ab_post(owner_db, world, n=1, link=LINK):
    p = W.posts([post(n, 49)], link)[0]
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, channel="facebook", kind="post",
                    title=f"Steady Trades University: day {n}", body=p["a"]["text"],
                    hashtags=[], assets=[], status="in_review", review={"passed": True},
                    ab=W.ab_record(p, link, R.PLACEHOLDER, ["steady trades"], 49))
    owner_db.add(c)
    owner_db.commit()
    return str(c.id)


def test_console_post_card_shows_ab_and_swaps(client, world, make_token, owner_db):
    from test_console_ui import console

    cid = ab_post(owner_db, world)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'home'")
        box = page.locator(f"[data-post='{cid}'] .ab47")
        box.wait_for(timeout=15_000)
        text = box.inner_text()
        assert "Version A (quick tip)" in text and "✓ Checkout link: the real link" in text
        box.locator(".ab-other summary").click()
        assert "Callbacks eat your weekend" in box.inner_text()
        box.locator(".ab-use").click()
        page.wait_for_selector(f"[data-post='{cid}'] .ab47[data-chosen='B']")
        assert not errors, errors
