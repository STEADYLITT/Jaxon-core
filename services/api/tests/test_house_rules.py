"""ADR-160: Steady's house rules for drafts: no hype, no get-rich language, no fake
urgency, no income, profit or win-rate claims; his plain voice; for Steady Trades
University (stock trading education) the right audience and the risk line by code. The
first Track A week, written for the wrong audience, is held and redrafted once."""

import json

import pytest
from conftest import auth
from sqlalchemy import select, update
from test_drafting import pending, start_posts
from test_whop import courses_biz

from jackson_api import house_rules as H
from jackson_api import reality as R
from jackson_api import week_plan
from jackson_api.connectors.claims import check_claims
from jackson_api.drafting import gate
from jackson_api.models import ContentItem, Task, WorkflowRun
from jackson_api.models_ai.base import ModelResponse
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import Worker

BAD = [
    "Learn how I make $500 a day trading the open",
    "Quit your job and trade full time",
    "My students have a 90% win rate",
    "This strategy can't lose",
    "Get rich with options",
    "Only 3 spots left, act now!",
    "Don't miss out on the secret strategy the banks use",
    "Grow your account fast with our system",
    "Financial freedom starts here",
    "Double your account this month",
]
GOOD = [
    "Most traders know where to get in. Fewer know where they're wrong. Mark your stop "
    "before you click buy, then practise it on replay.",
    "In the Replay trainer you're scored on execution, not profit: did you follow the plan?",
    "BLACKFRIDAY ends Dec 01. Join Steady Trades University on Whop before it closes.",
]


@pytest.mark.parametrize("text", BAD)
def test_hype_income_win_rate_and_fake_urgency_are_caught(text):
    assert H.hype(text), text
    assert check_claims(text), text  # every gate and the Post button use check_claims
    assert gate(text, {}, text, []), text  # drafting.write keeps the template instead


@pytest.mark.parametrize("text", GOOD)
def test_plain_trading_lessons_pass(text):
    assert H.hype(text) == [] and check_claims(text) == []


def test_the_risk_line_is_added_once():
    t = H.with_disclaimer("Mark your stop first.")
    assert t.endswith(H.DISCLAIMER) and H.with_disclaimer(t) == t


class TradingClaude:
    """Records the prompt; writes clean posts in two versions."""
    name = "anthropic"

    def __init__(self):
        self.prompts = []

    def available(self):
        return True

    def complete(self, req, model):
        self.prompts.append((req.system, req.user))
        v = {"angle": "plan first", "hook": "Where are you wrong on this trade?",
             "body": "Mark the stop before the entry, then practise it on replay. "
                     "Steady Trades University is where we drill it."}
        w = {**v, "angle": "replay drill", "hook": "One replay drill for tonight"}
        posts = [{"a": v, "b": w, "cta": "Join the lessons here:"} for _ in range(7)]
        return ModelResponse(text=json.dumps({"posts": posts}), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=10,
                             output_tokens=10, cost_usd_micros=100)


def test_track_a_is_written_for_traders_with_the_risk_line(client, world, owner_db, maker,
                                                           drain, make_token, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    stu = courses_biz(owner_db, world, name=R.STU)
    fake = TradingClaude()
    client.post(f"/tenants/{world.tenant_a}/app/reality/start",
                headers=auth(make_token, world.alice))
    w = Worker(maker, retry_base_seconds=0, router=ModelRouter(providers={"anthropic": fake}))
    for _ in range(2):
        w.run_once()
    system, user = next(p for p in fake.prompts if '"posts_wanted": 7' in p[1])
    assert "tradespeople" not in user and "trade lessons" not in user
    assert "stock trading" in user and "execution" in user and "not on profit" in user
    assert H.VOICE in system and "win-rate claims" in system
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert len(posts) == 7
    for p in posts:
        assert p.body.endswith(H.DISCLAIMER)  # after the link, added by code
        assert p.ab["b"]["body"]  # version B is kept too


def test_the_old_wrong_audience_week_is_held_and_redrafted_once(client, world, owner_db, maker,
                                                                drain, make_token):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name=R.STU)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    old = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert len(old) == 7
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    owner_db.expire_all()
    assert all(owner_db.get(ContentItem, c.id).review.get("held") is None for c in old)
    # a week written before ADR-160 (no rules marker): that is what the live app has
    owner_db.execute(update(Task).where(Task.kind == "reality_stu_week").values(input={}))
    owner_db.commit()
    # the deploy after ADR-160: old drafts held, a new week queued, only once
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    owner_db.expire_all()
    keys = owner_db.scalars(select(WorkflowRun.idempotency_key).where(
        WorkflowRun.tenant_id == world.tenant_a,
        WorkflowRun.idempotency_key.like("reality-a%"))).all()
    assert sorted(keys) == [f"reality-a-{stu}", f"reality-a160-{stu}"]
    for c in old:
        owner_db.refresh(c)
        assert c.status == "draft" and "wrong audience" in c.review["held"]
    r = client.post(f"/tenants/{world.tenant_a}/content/{old[0].id}/post", headers=h, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"
    for _ in range(2):
        w.run_once()
    owner_db.expire_all()
    new = owner_db.scalars(select(ContentItem).where(
        ContentItem.business_id == stu, ContentItem.id.notin_([c.id for c in old]))).all()
    assert len(new) == 7 and all(H.DISCLAIMER in c.body for c in new)
    rows = client.get(f"/tenants/{world.tenant_a}/app/posts", headers=h).json()["items"]
    held = [x for x in rows if x["id"] == str(old[0].id)][0]
    assert not held["can_post"] and "wrong audience" in held["blocked"]


class HypeClaude:
    name = "anthropic"

    def available(self):
        return True

    def complete(self, req, model):
        facts = json.loads(req.user)["facts"]
        text = (f"{facts['brand']}: {' and '.join(facts['codes'])} until {facts['codes_end']}. "
                "Hurry, my members make $500 a day!")
        return ModelResponse(text=json.dumps({"text": text, "angle": "x", "variant_b": text,
                                              "angle_b": "y"}), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=10,
                             output_tokens=10, cost_usd_micros=100)


def test_a_hyped_model_draft_is_refused_and_the_plain_one_kept(client, world, owner_db, maker,
                                                               drain, make_token, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    alice = auth(make_token, world.alice)
    start_posts(client, world, alice, owner_db)
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": HypeClaude()}))
    for _ in range(4):
        w.run_once()
    asks = pending(owner_db, world)
    assert len(asks) == 3
    for a in asks:
        draft = a.description.split("---")[0]  # the words to approve (the note says why)
        assert "make $500" not in draft and "Hurry" not in draft
        assert "failed the quality gate" in a.description
        if "(after)" not in a.description:
            assert H.DISCLAIMER in draft  # the weekend posts carry the risk line


def test_week_plan_topics_never_ask_for_trading_wins():
    assert not any("win" in p.lower().split() for p in week_plan.POSTS)
    assert any("price-action" in p for p in week_plan.POSTS)
