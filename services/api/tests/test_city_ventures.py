"""ADR-066: Jackson's ventures in the City. A proposed venture is on the board and stands
as a hologram on its lot; once approved it rises with its real step progress and shows the
one thing it waits on. A client's share link never sees them."""

import uuid

import pytest
from conftest import auth
from test_ventures import PLAN, idea

from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def ventures(client, world, h):
    return client.get(f"/tenants/{world.tenant_a}/city/state", headers=h).json()["ventures"]


def test_a_venture_goes_from_proposal_to_building_with_real_progress(
        client, world, alice, maker, owner_db, drain, monkeypatch):
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)  # signs share links
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://jackson.example.com")
    assert ventures(client, world, alice) == []
    oid = idea(owner_db, world)
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    v = ventures(client, world, alice)
    assert len(v) == 1 and v[0]["status"] == "proposed" and v[0]["steps"] == 3
    assert v[0]["title"] == "Replay Trainer community" and v[0]["done"] == 0
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json=la["suggested_scope"])
    Worker(maker, retry_base_seconds=0).run_once()
    v = ventures(client, world, alice)[0]
    assert v["status"] == "active" and v["waiting"] == 1
    assert v["ask"].startswith("Create a Discord server")
    # a client's read-only link never gets the ventures or ideas board (its own work events
    # are its business's, as before)
    r = client.post(f"/tenants/{world.tenant_a}/city/shares", headers=alice,
                    json={"business_id": str(world.biz_a), "days": 7})
    s = client.get(f"/city/share/{r.json()['token']}/state").json()
    assert "ventures" not in s and "ideas" not in s


def test_stopped_ventures_leave_the_street(client, world, alice, owner_db, drain):
    from sqlalchemy import update

    from jackson_api.models import Launch

    oid = idea(owner_db, world, plan=PLAN)
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    owner_db.execute(update(Launch).where(Launch.id == uuid.UUID(la["id"]))
                     .values(status="rejected"))
    owner_db.commit()
    assert ventures(client, world, alice) == []
