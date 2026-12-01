"""ADR-118: meetings: a run two or more agents really worked on in the last 15 minutes."""

import uuid
from datetime import timedelta

import pytest
from conftest import auth, new_run
from sqlalchemy import select, update

from jackson_api import city
from jackson_api.db import bind_tenant
from jackson_api.models import Agent, Event


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_meetings_come_from_real_events(client, world, alice, owner_db, make_token):
    two = uuid.UUID(new_run(client, world, make_token, objective="Plan the weekend launch"))
    one = uuid.UUID(new_run(client, world, make_token, objective="Solo work"))
    old = uuid.UUID(new_run(client, world, make_token, objective="Yesterday's meeting"))
    bind_tenant(owner_db, world.tenant_a)
    city.ensure_registry(owner_db, world.tenant_a)
    a, b = list(owner_db.scalars(select(Agent).where(Agent.tenant_id == world.tenant_a,
                                                     Agent.department_id.is_not(None))
                                 .order_by(Agent.name).limit(2)))
    for rid, who in ((two, (a, b)), (one, (a,)), (old, (a, b))):
        for ag in who:
            city.emit(owner_db, world.tenant_a, "agent.log", run_id=rid, agent_id=ag.id,
                      payload={"line": "working"})
    owner_db.flush()
    owner_db.execute(update(Event).where(Event.run_id == old)
                     .values(ts=Event.ts - timedelta(hours=2)))
    owner_db.commit()
    m = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()["meetings"]
    assert [x["run_id"] for x in m] == [str(two)]
    assert m[0]["topic"] == "Plan the weekend launch"
    assert set(m[0]["agents"]) == {str(a.id), str(b.id)}
