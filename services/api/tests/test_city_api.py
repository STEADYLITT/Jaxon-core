

def test_events_window_for_replaying_a_day(client, world, make_token, maker, owner_db, drain):
    """ADR-109: since_ts + until_ts give one day of events, oldest first."""
    from datetime import UTC, datetime, timedelta

    from conftest import auth, new_run
    from sqlalchemy import update

    from jackson_api.db import bind_tenant
    from jackson_api.models import Event

    new_run(client, world, make_token)
    bind_tenant(owner_db, world.tenant_a)
    owner_db.execute(update(Event).where(Event.tenant_id == world.tenant_a)
                     .values(ts=Event.ts - timedelta(days=2)))
    owner_db.commit()
    new_run(client, world, make_token, objective="Today's run")
    now = datetime.now(UTC)
    h = auth(make_token, world.alice)
    old = client.get(f"/tenants/{world.tenant_a}/city/events", headers=h, params={
        "since_ts": (now - timedelta(days=3)).isoformat(),
        "until_ts": (now - timedelta(days=1)).isoformat()}).json()
    assert old and all("Today's run" not in str(e["payload"]) for e in old)
    assert [e["id"] for e in old] == sorted(e["id"] for e in old)
    today = client.get(f"/tenants/{world.tenant_a}/city/events", headers=h, params={
        "since_ts": (now - timedelta(hours=1)).isoformat()}).json()
    assert today and not {e["id"] for e in today} & {e["id"] for e in old}
