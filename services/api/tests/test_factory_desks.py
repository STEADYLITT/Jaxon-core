"""ADR-076: the visible Agent Factory. An approved AgentSpec leaves the Factory, travels to its
department tower and takes a real floor and desk: the floor with the most free desks, the
desk numbered the way the City lays desks out. Agents still only draft; Steady approves."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_agents import activate, create, evaluate

from jackson_api.models import Agent, AgentSpec, Event, Floor


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def hire(client, world, alice, maker, name):
    s = create(client, world, alice, name=name, role="clips: find clippable moments")
    assert evaluate(client, world, alice, maker, s["id"])["passed"] is True
    r = activate(client, world, alice, s["id"])
    assert r.status_code == 200, r.text
    return s


def test_hire_takes_the_freest_floor_and_a_numbered_desk(client, world, alice, maker,
                                                         owner_db, drain):
    hire(client, world, alice, maker, "clip-hunter")
    ev = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                             Event.type == "agent.hired"))
    a = owner_db.scalar(select(Agent).where(Agent.tenant_id == world.tenant_a,
                                            Agent.key == "spec:clip-hunter"))
    assert ev.payload["floor_id"] == str(a.floor_id) and ev.payload["desk"] >= 1
    floors = owner_db.scalars(select(Floor).where(Floor.department_id == a.department_id)).all()
    busy = {f.id: len(owner_db.scalars(select(Agent.id).where(Agent.floor_id == f.id)).all())
            for f in floors}
    # it went to a floor that had the fewest agents before it arrived
    assert busy[a.floor_id] - 1 <= min(busy.values())
    # a second hire for the same tower never piles onto a busier floor
    hire(client, world, alice, maker, "clip-scout")
    b = owner_db.scalar(select(Agent).where(Agent.tenant_id == world.tenant_a,
                                            Agent.key == "spec:clip-scout"))
    assert b.department_id == a.department_id
    if len(floors) > 1 and busy[a.floor_id] > min(busy.values()):
        assert b.floor_id != a.floor_id


def test_only_the_owner_hires_and_agents_only_draft(client, world, alice, maker, make_token,
                                                    owner_db, drain):
    import uuid

    s = create(client, world, alice, name="clip-helper", role="clips: helper")
    evaluate(client, world, alice, maker, s["id"])
    carol = auth(make_token, world.carol)  # a viewer of A: never hires
    assert activate(client, world, carol, s["id"]).status_code == 403
    spec = owner_db.get(AgentSpec, uuid.UUID(s["id"]))
    assert spec.status == "draft"  # not hired until Steady says yes
    assert owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                               Event.type == "agent.hired")) is None
