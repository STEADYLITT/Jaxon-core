"""ADR-070: every company is a district in the City (CEO tower + 4 chief towers with a floor
per ready agent), work lines pulse with its real running tasks, and the waiting-on-your-yes
counter is always in the HUD. A client's share link sees none of it."""

import pytest
from conftest import auth


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_districts_and_the_yes_counter(client, world, alice, monkeypatch):
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://jackson.example.com")
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    assert s["hud"]["waiting_on_yes"] == 0
    c = next(x for x in s["companies"] if x["id"] == str(world.biz_a))
    assert set(c["chiefs"]) == {"cmo", "cro", "coo", "cfo"}
    assert all(v["total"] == 12 and 0 <= v["ready"] <= 12 for v in c["chiefs"].values())
    assert c["revenue_30d"] is None and c["running"] == 0  # nothing invented
    # turning an agent off takes its floor away
    before = c["chiefs"]["coo"]["ready"]
    client.put(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/agents/operations_manager",
               headers=alice, json={"autonomy": 0})
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    c = next(x for x in s["companies"] if x["id"] == str(world.biz_a))
    assert c["chiefs"]["coo"]["ready"] == before - 1
    r = client.post(f"/tenants/{world.tenant_a}/city/shares", headers=alice,
                    json={"business_id": str(world.biz_a), "days": 7})
    shared = client.get(f"/city/share/{r.json()['token']}/state").json()
    assert "companies" not in shared and "waiting_on_yes" not in shared["hud"]
