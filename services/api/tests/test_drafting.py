"""ADR-090: when Claude is LIVE it writes the drafts (weekend posts, offer emails,
thank-you / welcome emails) from the real facts; the template is kept only when the model
is MOCK, the budget is used up, or Claude's version drops a required fact. The approved
words are recorded once per task, so a re-run after the yes never rewrites them. /system
shows proof: live calls, last call, cost and drafts by Claude vs template."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.models import Approval, RunEvent, Task
from jackson_api.models_ai.base import ModelResponse
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import Worker


class FakeClaude:
    name = "anthropic"

    def __init__(self, drop_codes=False):
        self.calls, self.drop = 0, drop_codes

    def available(self):
        return True

    def complete(self, req, model):
        self.calls += 1
        body = json.loads(req.user)
        facts = body["facts"]
        text = (f"Claude here for {facts['brand']}: "
                + ("join this week" if self.drop else " and ".join(facts["codes"]))
                + f" until {facts['codes_end']}. Real members: "
                  f"{facts['real_whop']['members_active']}.")
        return ModelResponse(text=json.dumps({"text": text}), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=100,
                             output_tokens=40, cost_usd_micros=1500)


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def ends(hours=30):
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def start_posts(client, world, alice, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    r = client.post(f"/tenants/{world.tenant_a}/money/posts", headers=alice,
                    json={"codes": ["BLACKFRIDAY", "REPLAY1"], "ends_at": ends()})
    assert r.status_code == 202


def pending(owner_db, world):
    return owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()


def test_live_claude_writes_the_drafts_and_the_approved_words_stay(
        client, world, alice, maker, owner_db, drain, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    start_posts(client, world, alice, owner_db)
    fake = FakeClaude()
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": fake}))
    for _ in range(4):
        w.run_once()
    asks = pending(owner_db, world)
    assert len(asks) == 3
    countdown = next(a for a in asks if "(countdown)" in a.description)
    assert "Claude here for Steady Trades University: BLACKFRIDAY and REPLAY1" in \
        countdown.description
    assert "Written by Claude (claude-opus-5-5) from the real numbers" in countdown.description
    calls = fake.calls
    client.post(f"/tenants/{world.tenant_a}/approvals/{countdown.id}/decision",
                headers=alice, json={"decision": "approve"})
    for _ in range(3):
        w.run_once()
    assert fake.calls == calls  # the re-run reused the approved words: no new call
    t = owner_db.scalar(select(Task).where(Task.id == countdown.task_id))
    owner_db.refresh(t)
    assert t.status == "succeeded", t.error
    assert t.output["written_by"] == "claude" and t.output["text"].startswith("Claude here")
    s = client.get(f"/tenants/{world.tenant_a}/system", headers=alice).json()["claude"]
    assert s["key_set"] and s["live_calls_24h"] == 3 and s["problem"] == ""
    assert s["drafts_by_claude_24h"] == 3 and s["cost_usd_24h"] == 0.0045
    assert s["last_live_call_at"]


def test_claude_dropping_a_code_keeps_the_template(client, world, alice, maker, owner_db,
                                                   drain, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    start_posts(client, world, alice, owner_db)
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": FakeClaude(drop_codes=True)}))
    for _ in range(4):
        w.run_once()
    countdown = next(a for a in pending(owner_db, world) if "(countdown)" in a.description)
    assert "BLACKFRIDAY / REPLAY1 ends" in countdown.description  # the template
    assert "Template draft: Claude's version failed the quality gate (dropped 'BLACKFRIDAY'" in \
        countdown.description


def test_mock_model_says_so(client, world, alice, maker, owner_db, drain, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    start_posts(client, world, alice, owner_db)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    a = pending(owner_db, world)[0]
    assert "Template draft: Claude not connected (MOCK)" in a.description
    ev = owner_db.scalars(select(RunEvent).where(RunEvent.tenant_id == world.tenant_a,
                                                 RunEvent.type == "draft.written")).all()
    assert len(ev) == 3 and {e.data["by"] for e in ev} == {"template"}
    s = client.get(f"/tenants/{world.tenant_a}/system", headers=alice).json()["claude"]
    assert "not set" in s["problem"] and s["drafts_by_template_24h"] == 3


def test_quality_gate_rules():
    """ADR-101: numbers and links must come from the real facts; no shouting; emails keep
    the opt-out."""
    from jackson_api.drafting import quality

    facts = {"brand": "STU", "members_active": 12, "codes_end": "Dec 02"}
    ok = "STU has 12 members. BLACKFRIDAY ends Dec 02."
    assert quality(ok, facts, "BLACKFRIDAY ends Dec 02") == []
    bad = "Join 500 happy members at https://made-up.example! ACT NOW TODAY FOLKS!!!"
    issues = quality(bad, facts, "Join STU")
    assert "number '500' isn't in the real facts" in issues
    assert any(i.startswith("link 'https://made-up.example") for i in issues)
    assert "shouting (several words in capitals)" in issues
    assert "more than two exclamation marks" in issues
    assert quality("Come back to STU.", facts, "Reply STOP to stop.", email=True) == [
        "the opt-out (reply STOP) was dropped"]
