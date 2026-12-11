"""ADR-204: the outcomes dashboard. Real rows and real money only: empty is all zeros and
blank costs; each lead counts once per stage; cost per X stays blank until X >= 1;
closed deals and her fund come from the Flip Deal Desk."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_flip_analyzer import DEAL

from jackson_api import re_hub, re_outcomes, re_pipeline

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "204-re-outcomes"
TODAY = date(2026, 12, 7)
LIST = ("Address\tPrice\tARV\tRehab\tOwner Name\n"
        "45 Pine Rd, York, PA 17401\t60000\t230000\t40000\tJ SMITH\n"
        "9 Elm St, York, PA 17403\t150000\t\t\tA JONES\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def no_research(*a, **k):
    return {"looked_up": 0, "arv_found": 0}


def test_empty_is_zero_and_blank(owner_db, world):
    o = re_outcomes.dashboard(owner_db, world.tenant_a, TODAY)
    assert [f["key"] for f in o["funnel"]] == ["leads", "contacted", "replied", "appointment",
                                               "offer", "contract", "closed"]
    assert all(f["n"] == 0 for f in o["funnel"]) and o["empty"]
    assert o["money"]["spent_cents"] == 0
    assert all(p["cents"] is None for p in o["money"]["per"])
    assert o["money"]["closed_profit"] is None
    assert o["channels"] == [] and o["sources"] == []
    assert len(o["weeks"]) == 8 and all(w["leads"] == 0 for w in o["weeks"])
    assert o["fund"]["entered"] is False and "$0 everywhere" in o["fund"]["line"]
    owner_db.rollback()


def _seed(db, world, monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    re_hub.import_rows(db, world.tenant_a, None, LIST, "sheriff", "York")
    re_hub.import_rows(db, world.tenant_a, None,
                       "Address\n45 Pine Rd, York, PA 17401\n", "tax", "York")
    leads = {ld["address"]: ld["id"] for ld in re_hub.hub(db, world.tenant_a)["leads"]}
    return leads


def test_counts_each_lead_once_and_costs_only_real_money(owner_db, world, monkeypatch):
    leads = _seed(owner_db, world, monkeypatch)
    pine = next(v for k, v in leads.items() if k.startswith("45 Pine"))
    elm = next(v for k, v in leads.items() if k.startswith("9 Elm"))
    t = world.tenant_a
    now = datetime.now(UTC).date()  # leads are stamped with the real day, so match it
    for kind, ch, lead in [("sent", "mail", pine), ("sent", "mail", pine),  # twice: one lead
                           ("sent", "text", pine), ("sent", "mail", elm),
                           ("replied", "text", pine), ("appointment", "call", pine)]:
        re_pipeline.log_outcome(owner_db, t, None, {"lead_id": lead, "kind": kind,
                                                    "channel": ch, "date": now.isoformat()})
    o = re_outcomes.dashboard(owner_db, t, now)
    n = {f["key"]: f["n"] for f in o["funnel"]}
    assert n == {"leads": 2, "contacted": 2, "replied": 1, "appointment": 1, "offer": 0,
                 "contract": 0, "closed": 0}
    assert o["funnel"][2]["of_prev_pct"] == 50.0
    ch = {c["channel"]: c for c in o["channels"]}
    assert ch["mail"]["contacted"] == 2 and ch["mail"]["reply_pct"] == 0.0
    assert ch["text"]["contacted"] == 1 and ch["text"]["reply_pct"] == 100.0
    assert "email" not in ch  # nothing sent by email: no row
    src = {s["key"]: s for s in o["sources"]}
    assert src["sheriff"]["leads"] == 2 and src["tax"]["leads"] == 1
    assert src["tax"]["appointment"] == 1  # the stacked lead counts for each list it is on
    assert o["money"]["spent_cents"] == 0 and all(p["cents"] is None
                                                  for p in o["money"]["per"])
    # a paid step and recorded marketing are the only money
    re_pipeline.add_cost(owner_db, t, None, "traced", 50, "2 records traced", 2,
                         provider="mock")
    from jackson_api import flip
    flip.set_marketing(owner_db, t, None, 50_000)
    flip.add_spend(owner_db, t, None, {"amount": 9, "what": "postcards", "test": "mail"})
    o = re_outcomes.dashboard(owner_db, t, now)
    m = o["money"]
    assert (m["spent_cents"], m["pipeline_cents"], m["marketing_cents"]) == (950, 50, 900)
    per = {p["key"]: p["cents"] for p in m["per"]}
    assert per == {"leads": 475, "contacted": 475, "appointment": 950, "contract": None,
                   "closed": None}
    assert o["weeks"][-1]["leads"] == 2 and o["weeks"][-1]["contacted"] == 2
    assert o["weeks"][-1]["appointment"] == 1
    owner_db.rollback()


def test_weeks_place_old_outcomes_and_skip_too_old(owner_db, world, monkeypatch):
    leads = _seed(owner_db, world, monkeypatch)
    pine = next(v for k, v in leads.items() if k.startswith("45 Pine"))
    for day in ("2026-11-30", "2026-12-01", "2026-09-01"):
        re_pipeline.log_outcome(owner_db, world.tenant_a, None, {
            "lead_id": pine, "kind": "replied", "channel": "mail", "date": day})
    o = re_outcomes.dashboard(owner_db, world.tenant_a, TODAY)
    # the first reply (Sep 1) is older than 8 weeks: the lead counts once, at its first day
    assert sum(w["replied"] for w in o["weeks"]) == 0
    assert o["weeks"][-1]["start"] == "2026-12-07" and o["weeks"][0]["start"] == "2026-10-19"
    owner_db.rollback()


def test_closed_deals_and_fund_come_from_the_deal_desk(client, world, make_token):
    h = auth(make_token, world.alice)
    f = f"/tenants/{world.tenant_a}/app/flip"
    r = client.put(f"{f}/fund", headers=h, json={"total": 250_000})
    assert r.status_code == 200, r.text
    d = client.post(f"{f}/deals", headers=h, json=DEAL)
    assert d.status_code == 201, d.text
    r = client.put(f"{f}/deals/{d.json()['id']}/stage", headers=h, json={
        "stage": "sold", "decision": "yes", "actuals": {
            "contract_price": 60000, "rehab_spent": 41000, "sale_price": 225000}})
    assert r.status_code == 200, r.text
    o = client.get(u(world, "/outcomes"), headers=h).json()
    assert o["n"]["closed"] == 1 and o["money"]["closed_profit"] == 124_000
    assert o["fund"]["entered"] and o["fund"]["total"] == 250_000
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/outcomes"), headers=carol).status_code == 200


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_outcomes_on_home(client, world, make_token, where, monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    h = auth(make_token, world.alice)
    client.post(u(world, "/hub/import"), headers=h, json={"text": LIST, "list_type": "sheriff"})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#reout204 .re-ofun li")
        assert page.inner_text("#reout204 [data-k=leads] .v") == "2"
        assert page.inner_text("#reout204 [data-k=closed] .v") == "0"
        assert page.inner_text("#reout204 .re-oper [data-k=contract] .v") == "—"
        assert page.locator("#reout204 .re-oweeks tr").count() == 9
        page.locator("#reout204").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
