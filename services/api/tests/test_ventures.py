"""ADR-063: ventures. Jackson's idea + plan becomes ONE launch approval; then he runs every
step with his connected accounts, inside the scope and budget, with no further asks. What
only a person can do becomes one request in the morning report; he continues after."""

import uuid

import pytest
from conftest import auth
from sqlalchemy import select, update
from test_web_research import live  # noqa: F401 - the faked Apify fixture

from jackson_api import ideas as I
from jackson_api import ventures as V
from jackson_api.models import Approval, Business, LaunchStep, Opportunity, Task
from jackson_api.worker import Worker

PLAN = {"budget_usd": 20, "days": 14, "steps": [
    {"kind": "human", "title": "Create the Discord server",
     "params": {"ask": "Create a Discord server named 'Replay Traders' and add Jackson's bot"}},
    {"kind": "research", "title": "Find where traders discuss replay tools",
     "params": {"terms": ["ai trading course"]}},
    {"kind": "announce", "title": "Welcome post", "params": {"platform": "discord",
                                                             "text": "Welcome!"}},
]}


def test_plans_keep_only_known_steps_and_params():
    raw = [{"kind": "research", "title": "r", "params": [{"name": "terms",
                                                         "value": "a | b"},
                                                        {"name": "evil", "value": "x"}]},
           {"kind": "make_fake_accounts", "title": "no", "params": []},
           {"kind": "human", "title": "empty ask", "params": []},
           {"kind": "ad_draft", "title": "ad", "params": [{"name": "daily_budget_cents",
                                                          "value": "500"}]}]
    steps = I.clean_plan(raw)
    assert [s["kind"] for s in steps] == ["research", "ad_draft"]
    assert steps[0]["params"] == {"terms": ["a", "b"]}  # unknown param dropped
    assert steps[1]["params"]["daily_budget_cents"] == 500
    sc = V.scope_for(V.clean_steps(PLAN["steps"]), 20, 14)
    assert sc["channels"]["social_accounts"] == ["discord"] and sc["total_budget_cents"] == 2000


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def idea(owner_db, world, plan=PLAN, line="community"):
    owner_db.execute(update(Business).where(Business.id == world.biz_a).values(line=line))
    o = Opportunity(tenant_id=world.tenant_a, title="Replay Trainer community",
                    dedupe_key=f"idea:{line}:replay-{uuid.uuid4().hex[:6]}", category=line,
                    summary="A community around the Replay Trainer.", signals=[],
                    created_by="run", sources=[{"url": "https://a.example/c", "fact": "x"}],
                    score=60.0, uncertainty=0.4,
                    scores={"probability": 0.6, "kind": "improvement", "plan": plan,
                            "business_id": str(world.biz_a)})
    owner_db.add(o)
    owner_db.commit()
    return o.id


def test_one_approval_then_jackson_runs_the_plan_and_asks_only_for_the_human_step(
        client, world, alice, maker, owner_db, drain, live, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    oid = idea(owner_db, world)
    p = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice, json={})
    assert p.status_code == 201, p.text
    la = p.json()
    assert la["status"] == "proposed" and [s["kind"] for s in la["steps"]] == [
        "human", "research", "announce"]
    scope = la["suggested_scope"]
    assert scope["channels"]["social_accounts"] == ["discord"]
    a = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                    json=scope)
    assert a.status_code == 200, a.text
    assert a.json()["run_id"]  # Jackson started on his own
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    steps = {s.seq: s for s in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(la["id"])))}
    assert steps[1].status == "waiting_human" and "Discord server" in steps[1].ask
    h = client.get(f"/tenants/{world.tenant_a}/jackson/home", headers=alice).json()
    assert h["asks"][0]["ask"].startswith("Create a Discord server")
    assert h["directive"].startswith("Your focus today is one thing Jackson can't do himself")
    assert "JACKSON NEEDS FROM YOU" in I.brief_text([], [], [], h["asks"])
    # Steady does it; Jackson continues by himself
    d = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/steps/{steps[1].id}/done",
                    headers=alice)
    assert d.status_code == 200 and d.json()["run_id"]
    for _ in range(4):
        w.run_once()
    owner_db.expire_all()
    steps = {s.seq: s for s in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(la["id"])))}
    assert steps[2].status == "done" and steps[2].result["results"] == 1  # real search ran
    assert len(live.runs) == 1
    # the spend was inside the launch budget: no approval was asked for it
    assert owner_db.scalar(select(Approval.id).where(
        Approval.tenant_id == world.tenant_a, Approval.category == "spend")) is None
    # the Discord hand isn't connected: one clear ask, not a failure or a guess
    assert steps[3].status == "waiting_human" and "DISCORD_BOT_TOKEN" in steps[3].ask


def test_outside_the_scope_still_goes_to_the_inbox(client, world, alice, maker, owner_db,
                                                   drain, live):  # noqa: F811
    oid = idea(owner_db, world, plan={"budget_usd": 0, "days": 7, "steps": [
        {"kind": "research", "title": "search", "params": {"terms": ["x"]}}]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json={**la["suggested_scope"], "total_budget_cents": 0, "daily_cap_cents": 0})
    Worker(maker, retry_base_seconds=0).run_once()
    t = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                           Task.kind == "venture_step"))
    assert t.status == "waiting_approval"  # $0 budget: the spend needs Steady
    assert live.runs == []


def test_only_the_owner_proposes_and_real_estate_stays_research(client, world, alice,
                                                               make_token, owner_db):
    oid = idea(owner_db, world)
    carol = auth(make_token, world.carol)
    assert client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=carol,
                       json={}).status_code == 403
    re_id = idea(owner_db, world, line="realestate")
    assert client.post(f"/tenants/{world.tenant_a}/ideas/{re_id}/propose", headers=alice,
                       json={}).status_code == 409


def test_a_post_on_an_unticked_channel_is_kept_as_a_draft(client, world, alice, maker,
                                                          owner_db, drain, monkeypatch):
    """ADR-125: auto-posting is a per-channel tick on EXECUTE, default OFF. A post step on
    an unticked channel is written and kept as a draft that waits for Post; Upload-Post is
    never called."""
    import httpx

    from jackson_api.connectors import social
    from jackson_api.models import ContentItem

    calls = []
    monkeypatch.setenv("UPLOADPOST_API_KEY", "up-" + "k" * 30)
    monkeypatch.setenv("UPLOADPOST_USER", "steady")
    monkeypatch.setattr(social, "_new_client", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda req: calls.append(req) or httpx.Response(500))))
    oid = idea(owner_db, world, plan={"budget_usd": 0, "days": 7, "steps": [
        {"kind": "social_post", "title": "Post the launch",
         "params": {"channel": "x", "brief": "Replay Trainer is open"}}]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    scope = la["suggested_scope"]
    scope["channels"]["social_accounts"] = []  # Steady ticked nothing
    assert client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                       json=scope).status_code == 200
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    step = owner_db.scalar(select(LaunchStep).where(LaunchStep.launch_id == uuid.UUID(la["id"])))
    assert step.status == "done" and step.result["drafted"] and not step.result["published"]
    assert "your Post press" in " ".join(step.result["waiting_for"])
    assert calls == []
    c = owner_db.scalar(select(ContentItem).where(ContentItem.tenant_id == world.tenant_a))
    assert c is not None and c.status in ("draft", "in_review")
