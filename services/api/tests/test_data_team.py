"""ADR-253: the Data team (the Data leg). Every switch starts off; the morning n8n run does
nothing until the Data Analyst is on; the card's money comes from real rows only (estimates
kept out, "no data yet" when empty); the Alarm raises an alert in Jackson once a day and
never sends anything; the Report Writer saves the morning numbers; keys are shown as set or
missing, never read out."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import func, select
from test_n8n import KEY, post

from jackson_api import data_team as DT
from jackson_api import n8n_bridge as B
from jackson_api.models import (
    AdCampaign,
    ContentItem,
    Event,
    MemoryRecord,
    OutreachMessage,
    RevenueEntry,
    Suppression,
)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/data/leg{p}"


def reports(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == world.tenant_a,
        MemoryRecord.key.like(f"{DT.REPORT}%"), MemoryRecord.status == "active")).all()


def alarms(owner_db, world):
    return owner_db.scalars(select(Event).where(
        Event.tenant_id == world.tenant_a, Event.type == "alert.raised",
        Event.payload["kind"].as_string() == DT.ALARM_KIND)).all()


def nothing_went_out(owner_db, world):
    for model in (ContentItem, OutreachMessage):
        n = owner_db.scalar(select(func.count()).select_from(model).where(
            model.tenant_id == world.tenant_a))
        assert n == 0, model.__name__


def sale(owner_db, world, cents, ref, kind="actual", source="whop", ago=None):
    e = RevenueEntry(tenant_id=world.tenant_a, business_id=world.biz_a, kind=kind,
                     amount_cents=cents, period=datetime.now(UTC).strftime("%Y-%m"),
                     source=source, reference=ref)
    if ago is not None:
        e.created_at = datetime.now(UTC) - ago
    owner_db.add(e)


def ad(owner_db, world, spend, results=0, ref="c1"):
    owner_db.add(AdCampaign(tenant_id=world.tenant_a, business_id=world.biz_a,
                            platform="meta", name="t", objective="traffic",
                            daily_budget_cents=1000, status="paused",
                            external_campaign_id=ref, spend_cents_reported=spend,
                            results=results, clicks=10, impressions=500))


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "secret-whop-value")
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in DT.AGENTS]
    assert len(d["agents"]) == 6
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0
    rev = next(a for a in d["agents"] if a["key"] == "revenue")
    assert {"name": "WHOP_API_KEY", "set": True} in rev["keys"]
    spend = next(a for a in d["agents"] if a["key"] == "ad_spend")
    assert "META_ACCESS_TOKEN" in spend["keys_missing"]
    assert spend["state"] == "manual" and spend["can_switch"] is False
    assert "secret-whop-value" not in str(d)
    # nothing recorded yet: the card says so instead of showing a number
    assert d["money"]["has_data"] is False and d["money"]["ads_has_data"] is False
    assert d["money"]["ad_spend_to_date_cents"] is None
    assert d["funnel"]["has_data"] is False and d["funnel"]["not_seen"]
    assert d["report"] is None and d["alarms"] == []


def test_only_the_owner_switches_and_ad_spend_cant_be_switched_on(client, world, make_token):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(url(world, "/switch/ad_spend"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "cant_switch"
    r = client.post(url(world, "/switch/nobody"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/lead"), json={"on": False},
                    headers=auth(make_token, world.alice))
    assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0


def test_run_with_no_rows_saves_a_no_data_report_and_sends_nothing(client, world,
                                                                    make_token, owner_db):
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/run"), headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["report_key"] == f"{DT.REPORT}{out['day']}"
    assert "no data yet" in out["text"] and "$" not in out["text"]
    assert out["alarms"] == [] and out["alarms_recorded"] == 0
    assert out["board"]["report"]["day"] == out["day"]
    rows = reports(owner_db, world)
    assert len(rows) == 1 and rows[0].content == out["text"]
    client.post(url(world, "/run"), headers=h)  # again the same day: replaced, not doubled
    assert len(reports(owner_db, world)) == 1
    assert alarms(owner_db, world) == []
    nothing_went_out(owner_db, world)


def test_money_comes_from_real_rows_and_estimates_stay_out(client, world, make_token,
                                                           owner_db):
    sale(owner_db, world, 1000, "w1")
    sale(owner_db, world, 2500, "w2")
    sale(owner_db, world, 500, "w3", kind="refund")
    sale(owner_db, world, 9900, "guess", kind="estimate", source="manual")
    sale(owner_db, world, 700, "inv-1", source="manual", ago=timedelta(days=3))
    ad(owner_db, world, 4200, results=3)
    owner_db.commit()
    h = auth(make_token, world.alice)
    m = client.get(url(world), headers=h).json()["money"]
    assert m["has_data"] is True
    assert m["today_cents"] == 1000 + 2500 - 500 and m["today_sales"] == 2
    assert m["week_cents"] == 1000 + 2500 - 500 + 700 and m["week_sales"] == 3
    assert m["week_refunds_cents"] == 500
    assert m["ad_spend_to_date_cents"] == 4200
    assert m["by_business"][0]["sales_cents"] == 1000 + 2500 + 700
    out = client.post(url(world, "/run"), headers=h).json()
    assert "$99.00" not in out["text"]  # the estimate is never money in
    assert any("estimate" in c for c in out["checks"])
    assert "$42.00 spent to date" in out["text"]
    nothing_went_out(owner_db, world)


def test_alarm_raises_an_alert_once_a_day_and_never_sends(client, world, make_token,
                                                         owner_db):
    for i in range(14):  # two sales a day the week before, none in the last 24 hours
        sale(owner_db, world, 1000, f"old-{i}", source="manual", ago=timedelta(days=3))
    owner_db.add(Suppression(tenant_id=world.tenant_a, channel="email",
                             value_hash="a" * 64, reason="complaint"))
    owner_db.commit()
    h = auth(make_token, world.alice)
    out = client.post(url(world, "/run"), headers=h).json()
    assert {a["alarm"] for a in out["alarms"]} == {"sales_drop", "complaints"}
    assert out["alarms_recorded"] == 2
    client.post(url(world, "/run"), headers=h)
    got = alarms(owner_db, world)
    assert len(got) == 2  # once a day, not once a press
    assert all(e.to_kind == "ceo" for e in got)
    board = client.get(url(world), headers=h).json()
    assert {a["alarm"] for a in board["alarms"]} == {"sales_drop", "complaints"}
    nothing_went_out(owner_db, world)


def test_spend_spike_compares_two_reported_totals(client, world, make_token, owner_db):
    yday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    owner_db.add(MemoryRecord(
        tenant_id=world.tenant_a, kind="project_state", epistemic="fact",
        key=f"{DT.REPORT}{yday}", impact="low", source_type="run", content="yesterday",
        source_detail={"numbers": {"ad_spend_cents": 1000, "ad_spend_added_cents": 500}}))
    ad(owner_db, world, 5000, ref="c-spike")
    owner_db.commit()
    h = auth(make_token, world.alice)
    assert client.get(url(world), headers=h).json()["money"][
        "ad_spend_since_report_cents"] == 4000
    out = client.post(url(world, "/run"), headers=h).json()
    assert [a["alarm"] for a in out["alarms"]] == ["spend_spike"]
    assert "$40.00" in out["alarms"][0]["message"]


def test_morning_n8n_run_does_nothing_until_the_analyst_is_on(client, world, make_token,
                                                              owner_db, keyed):
    ev = {"type": "data.run", "source": "n8n:data-run", "event_id": "data-1", "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert reports(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "data-2"})
    assert reports(owner_db, world) == []  # the Analyst is on, but no agent is
    client.post(url(world, "/switch/alarm"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "data-3"})
    assert reports(owner_db, world) == []  # the Alarm ran; the Report Writer is still off
    client.post(url(world, "/switch/report_writer"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "data-4"})
    rows = reports(owner_db, world)
    assert len(rows) == 1
    assert "Revenue Tracker is off" in rows[0].content
    nothing_went_out(owner_db, world)


def test_console_shows_the_data_team_card(client):
    page = client.get("/console").text
    assert "/console/datateam.js" in page
    js = client.get("/console/datateam.js")
    assert js.status_code == 200
    for needed in ("/app/data/leg", "/app/data/leg/switch/", "/app/data/leg/run"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "base44" not in js.text.lower()
    assert "dataTeamCard" in client.get("/console/jackson.js").text
