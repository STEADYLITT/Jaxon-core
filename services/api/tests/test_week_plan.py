"""ADR-096: STU's week plan from real Whop rows: who to contact (renewing, new, lapsed),
what to post, what to offer, for 7 days; "Draft today's actions" puts one draft per
action in Approvals. Nothing is sent or posted."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_drafting import FakeClaude
from test_whop import courses_biz

from jackson_api.db import bind_tenant
from jackson_api.models import Approval, Task, WhopMember
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


class Claude(FakeClaude):
    def complete(self, req, model):
        import json

        from jackson_api.models_ai.base import ModelResponse

        self.calls += 1
        f = json.loads(req.user)["facts"]
        return ModelResponse(text=json.dumps({"text": f"Claude for {f['brand']}: hello "
                                              f"{f['members_active']} members. STOP to stop."}),
                             provider="anthropic", model="claude-opus-5-5", mode="live")


def members(owner_db, world, biz):
    bind_tenant(owner_db, world.tenant_a)
    today = datetime.now(UTC)
    rows = [("m_due", "active", (today + timedelta(days=1)).isoformat(), today - timedelta(30)),
            ("m_new", "active", None, today - timedelta(days=1)),
            ("m_old", "active", None, today - timedelta(days=40)),
            ("m_gone", "canceled", None, today - timedelta(days=90))]
    for mid, st, end, created in rows:
        owner_db.add(WhopMember(tenant_id=world.tenant_a, membership_id=mid, business_id=biz,
                                status=st, period_end=end, created_at=created))
    owner_db.commit()


def test_week_plan_is_built_from_real_members(client, world, alice, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    members(owner_db, world, stu)
    ends = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    p = client.get(f"/tenants/{world.tenant_a}/money/week", headers=alice,
                   params={"codes": "BLACKFRIDAY", "ends_at": ends}).json()
    assert p["business"] == "Steady Trades University" and len(p["days"]) == 7
    assert p["members"] == {"active": 3, "lapsed": 1}
    d0, d1, d2 = p["days"][:3]
    assert [c["who"] for c in d0["contact"]] == ["new members"]  # joined yesterday: day 1
    assert d0["contact"][0]["ids"] == ["m_new"]
    assert [c["who"] for c in d1["contact"]] == ["renewing"] and d1["contact"][0]["ids"] == \
        ["m_due"]
    assert any(c["who"] == "lapsed" and c["ids"] == ["m_gone"] for c in d2["contact"])
    assert d0["offer"].startswith("BLACKFRIDAY (until") and "BLACKFRIDAY" not in \
        p["days"][3]["offer"]
    assert all(d["post"] for d in p["days"])
    assert "member ids, not emails" in p["note"]


def test_todays_actions_wait_in_approvals(client, world, alice, maker, owner_db, drain,
                                          monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    members(owner_db, world, stu)
    r = client.post(f"/tenants/{world.tenant_a}/money/week/today", headers=alice, json={})
    assert r.status_code == 202 and r.json()["sent"] is False
    assert len(r.json()["runs"]) == 2  # today's post + the day-1 check-in
    w = Worker(maker, retry_base_seconds=0, router=ModelRouter(providers={"anthropic": Claude()}))
    for _ in range(3):
        w.run_once()
    asks = owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()
    cats = sorted(a.category for a in asks)
    assert cats == ["outbound_campaign", "public_post"]
    check = next(a for a in asks if a.category == "outbound_campaign")
    assert "checkin" in check.description and "1 new members (real Whop members)" in \
        check.description
    assert "Claude for Steady Trades University: hello 3 members" in check.description
    assert "Nothing is sent or posted from here" in check.description
    tasks = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a,
                                                Task.kind == "week_action")).all()
    assert len(tasks) == 2 and all(t.status == "waiting_approval" for t in tasks)
