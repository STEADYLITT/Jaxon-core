"""ADR-062: the Agent Factory in the City. Proposed agents (drafts) show at the Factory;
when Steady approves one, a real `agent.hired` event sends it to its department's floor.
Only the owner approves, after a passing evaluation, within the cap; agents only draft."""

from conftest import auth
from sqlalchemy import select
from test_agents import activate, create, evaluate

from jackson_api.models import Agent, Event


def state(client, world, alice):
    return client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()


def test_drafts_wait_at_the_factory_and_an_approval_flies_the_agent_to_its_floor(
        client, world, make_token, maker, owner_db, drain):
    alice = auth(make_token, world.alice)
    s = create(client, world, alice, name="clip-hunter", role="clips: find clippable moments")
    f = state(client, world, alice)["factory"]
    d = next(x for x in f["drafts"] if x["name"] == "clip-hunter")
    assert d["evaluated"] is False and d["line"] == "clips"
    assert f["cap"] == 25
    assert activate(client, world, alice, s["id"]).status_code == 409  # not evaluated: refused
    assert evaluate(client, world, alice, maker, s["id"])["passed"]
    d = next(x for x in state(client, world, alice)["factory"]["drafts"]
             if x["name"] == "clip-hunter")
    assert d["evaluated"] is True
    assert activate(client, world, alice, s["id"]).status_code == 200
    ev = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                             Event.type == "agent.hired"))
    assert ev is not None and (ev.from_kind, ev.from_id) == ("factory", "factory")
    assert ev.to_kind == "department" and ev.payload["name"] == "clip-hunter"
    agent = owner_db.get(Agent, ev.agent_id)
    assert str(agent.department_id) == ev.to_id and agent.floor_id is not None  # a real desk
    snap = state(client, world, alice)
    assert all(x["name"] != "clip-hunter" for x in snap["factory"]["drafts"])  # left
    dept = next(x for x in snap["departments"] if x["id"] == ev.to_id)
    assert any(str(agent.id) in fl["agents"] for fl in dept["floors"])  # took its floor


def test_a_viewer_cannot_approve_an_agent(
        client, world, make_token, maker, owner_db, drain):
    alice = auth(make_token, world.alice)
    s = create(client, world, alice)
    evaluate(client, world, alice, maker, s["id"])
    carol = auth(make_token, world.carol)
    assert client.post(f"/tenants/{world.tenant_a}/agents/{s['id']}/activate",
                       headers=carol).status_code == 403
    assert owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                               Event.type == "agent.hired")) is None
