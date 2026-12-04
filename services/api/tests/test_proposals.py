"""ADR-145: proposed agents as plain-words cards (what, cost, risk, blockers) and one-tap
approval that tests first and switches on only when the test passes."""

from conftest import auth
from sqlalchemy import select
from test_agents import (  # noqa: F401
    agents_url,
    alice,  # noqa: F401
    create,
    grant,
    spec_body,
)

from jackson_api import proposals as P
from jackson_api.db import bind_tenant
from jackson_api.models import AgentSpec, AuditEvent, ModelUsage, Task
from jackson_api.worker import Worker


def cards(client, world, h):
    r = client.get(f"/tenants/{world.tenant_a}/app/agent-proposals", headers=h)
    assert r.status_code == 200, r.text
    return {c["name"]: c for c in r.json()["proposals"]}


def test_every_agency_proposal_gets_a_plain_card(client, world, alice, owner_db):  # noqa: F811
    r = client.post(f"/tenants/{world.tenant_a}/agents/import-agency", headers=alice)
    assert r.status_code == 200, r.text
    c = cards(client, world, alice)
    assert len(c) >= 15
    growth = c["growth-hacker"]
    assert growth["what"].startswith("Find the cheapest experiments")
    assert growth["makes"] == "drafts only, for your review"
    assert growth["reads"] == ["reads public web pages"]
    assert growth["cost"]["basis"] == "estimate" and "ESTIMATE" in growth["cost"]["words"]
    assert growth["risk"]["level"] == "low"
    # web.fetch isn't granted yet: the card says so before any tap
    assert growth["state"] == "blocked" and "web.fetch" in growth["blockers"][0]
    paid = c["paid-social-strategist"]
    assert paid["risk"]["level"] == "medium" and "ad spend" in paid["risk"]["why"]
    assert paid["state"] == "untested" and paid["blockers"] == []
    assert paid["source"] == "The Agency (MIT)"


def test_cost_uses_the_real_average_when_there_is_one(client, world, alice, owner_db):  # noqa: F811
    s = create(client, world, alice)
    from test_history import run as make_run

    rid = make_run(owner_db, world, "an agent run", "succeeded", [("t", "succeeded", {}, None)])
    bind_tenant(owner_db, world.tenant_a)
    t = owner_db.scalar(select(Task).where(Task.run_id == rid))
    t.kind = "agent"
    owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=rid, task_id=t.id,
                            provider="anthropic", model="claude-opus-5-5", mode="live",
                            profile="standard", input_tokens=1, output_tokens=1,
                            cost_usd_micros=70_000))
    owner_db.commit()
    c = cards(client, world, alice)[s["name"]]
    assert c["cost"]["basis"] == "real" and "about 7¢ a run" in c["cost"]["words"]


def test_one_tap_tests_then_switches_on(client, world, alice, maker, owner_db, drain):  # noqa: F811
    s = create(client, world, alice)
    r = client.post(agents_url(world, s["id"], "/approve"), headers=alice)
    assert r.status_code == 200 and r.json()["status"] == "testing", r.text
    assert cards(client, world, alice)[s["name"]]["state"] == "testing"
    Worker(maker, retry_base_seconds=0).run_once()  # the sandbox test passes...
    assert cards(client, world, alice).get(s["name"]) is None  # the next look settles it
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, s["id"]).status == "active"  # ...and it's switched on
    bind_tenant(owner_db, world.tenant_a)
    how = owner_db.scalar(select(AuditEvent.data).where(
        AuditEvent.action == "agent.activated", AuditEvent.entity_id == s["id"]))
    assert how["how"] == "one tap, after its test"
    # already on: a second tap says so
    r = client.post(agents_url(world, s["id"], "/approve"), headers=alice)
    assert r.json()["status"] == "approved"


def test_one_tap_when_already_tested_switches_on_now(client, world, alice, maker,  # noqa: F811
                                                       owner_db, drain):
    s = create(client, world, alice)
    client.post(agents_url(world, s["id"], "/evaluate"), headers=alice)
    Worker(maker, retry_base_seconds=0).run_once()
    assert cards(client, world, alice)[s["name"]]["state"] == "ready"
    r = client.post(agents_url(world, s["id"], "/approve"), headers=alice).json()
    assert r["status"] == "approved"
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, s["id"]).status == "active"


def test_a_failed_test_never_switches_it_on(client, world, alice, maker, owner_db,  # noqa: F811
                                            drain):
    s = create(client, world, alice, success_tests=[
        {"name": "impossible", "input": "x", "expect": {"min_chars": 10**9}}])
    client.post(agents_url(world, s["id"], "/approve"), headers=alice)
    Worker(maker, retry_base_seconds=0).run_once()
    c = cards(client, world, alice)[s["name"]]
    cards(client, world, alice)  # a second look doesn't say it twice
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, s["id"]).status == "draft"
    bind_tenant(owner_db, world.tenant_a)
    assert len(owner_db.scalars(select(AuditEvent).where(
        AuditEvent.action == "agent.approve_failed_test")).all()) == 1
    assert c["state"] == "test_failed" and "failed" in c["state_words"]


def test_blocked_gates_are_said_before_testing_and_rechecked_after(client, world, alice,  # noqa: F811
                                                                   maker, owner_db, drain):
    s = create(client, world, alice, allowed_tools=["web.fetch"])
    r = client.post(agents_url(world, s["id"], "/approve"), headers=alice).json()
    assert r["status"] == "blocked" and "web.fetch" in r["message"]
    bind_tenant(owner_db, world.tenant_a)
    assert owner_db.scalar(select(Task.id).where(Task.agent_spec_id == s["id"])) is None
    grant(client, world, alice, "web.fetch")  # granted: the tap tests it
    assert client.post(agents_url(world, s["id"], "/approve"), headers=alice).json()["status"] \
        == "testing"
    # the grant is revoked while it tests: it isn't switched on after all
    from jackson_api.models import ToolGrant
    for g in owner_db.scalars(select(ToolGrant).where(ToolGrant.tenant_id == world.tenant_a)):
        g.status = "revoked"
    owner_db.commit()
    Worker(maker, retry_base_seconds=0).run_once()
    assert cards(client, world, alice)[s["name"]]["state"] == "blocked"
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, s["id"]).status == "draft"
    assert owner_db.scalar(select(AuditEvent.data).where(
        AuditEvent.action == "agent.approve_blocked"))["reason"].startswith("it needs a tool")


def test_only_the_owner_approves(client, world, alice, make_token):  # noqa: F811
    s = create(client, world, alice)
    carol = auth(make_token, world.carol)
    assert client.post(agents_url(world, s["id"], "/approve"), headers=carol).status_code \
        in (403, 404)


def test_city_factory_carries_the_card(client, world, alice, owner_db):  # noqa: F811
    s = create(client, world, alice)
    st = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    d = next(x for x in st["factory"]["drafts"] if x["name"] == s["name"])
    assert d["card"]["state"] == "untested" and d["card"]["risk"]["level"] == "low"
    assert P.STEP["untested"] in d["card"]["state_words"]


def test_console_card_one_tap(client, world, alice, make_token, maker, drain):  # noqa: F811
    """The More tab shows the card in plain words; one tap starts the test and says so."""
    from test_console_ui import console

    s = create(client, world, alice)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'more/agents45'")
        card = page.locator(f"#pa-list [data-agent='{s['name']}']")
        card.wait_for(timeout=15_000)
        text = card.inner_text().lower()  # the labels are styled in capitals
        for words in ("what it would do", "cost", "risk", "low risk", "estimate"):
            assert words in text, (words, text)
        card.locator(".pa-approve").click()
        page.wait_for_selector(f"#pa-list [data-agent='{s['name']}'] .pa-state:has-text('Testing')")
        assert not errors, errors
