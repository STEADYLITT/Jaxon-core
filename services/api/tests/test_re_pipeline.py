"""ADR-197: the Real Estate daily pipeline. Real counts and real costs per stage, zeros stay
zeros; the daily run does the free steps only (comps, score, manual trace queue, letter
drafts into Preview); outcomes are logged by a person; Global Stop stops it."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip, re_hub, re_pipeline, re_skip
from jackson_api.models import ContentItem, Tenant

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "197-re-pipeline"
TODAY = date(2026, 12, 7)
LIST = ("Address\tPrice\tARV\tRehab\tSale Date\tOwner Name\n"
        "45 Pine Rd, York, PA 17401\t60000\t230000\t40000\t12/14/2026\tJ SMITH\n"
        "9 Elm St, York, PA 17403\t150000\t\t\t\tA JONES\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def no_research(*a, **k):
    return {"looked_up": 0, "arv_found": 0}


def test_empty_board_is_all_zero(owner_db, world):
    b = re_pipeline.board(owner_db, world.tenant_a, TODAY)
    assert [s["key"] for s in b["stages"]][:3] == ["ingested", "unique", "analyzed"]
    assert b["stages"][-1]["key"] == "contract" and len(b["stages"]) == 13
    assert all(s["n"] == 0 and s["cost_cents"] == 0 for s in b["stages"])
    assert b["spent_cents"] == 0 and b["cost_per_lead_cents"] is None
    assert b["runs"] == [] and not b["ran_today"] and b["leads"] == []
    owner_db.rollback()


def test_run_does_the_free_steps(owner_db, world, monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    re_hub.import_rows(owner_db, world.tenant_a, None, LIST, "sheriff", "York")
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY)
    keys = [s["key"] for s in rec["steps"]]
    assert keys == ["ingested", "unique", "analyzed", "hot", "traced", "cleared", "queued",
                    "approved"]
    n = rec["counts"]
    assert (n["ingested"], n["unique"], n["analyzed"], n["hot"]) == (2, 2, 1, 1)
    assert rec["steps"][4]["did"].startswith("1 new owner(s)") and rec["cost_cents"] == 0
    tr = re_skip.board(owner_db, world.tenant_a, TODAY)["queue"]
    assert [t["address"] for t in tr] == ["45 Pine Rd, York, PA 17401"]
    assert n["traced"] == 0 and n["queued"] == 0 and n["sent"] == 0
    # Akeem records the owner from a public record: next run drafts a letter, nothing sent
    re_skip.update(owner_db, world.tenant_a, None, tr[0]["lead_id"], {"contact": {
        "name": "J SMITH", "mail": "45 Pine Rd, York, PA 17401",
        "source": "York County assessment page"}})
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY)
    assert rec["counts"]["traced"] == 1 and rec["counts"]["cleared"] == 1
    assert rec["counts"]["queued"] == 1 and rec["steps"][4]["did"].startswith("0 new")
    items = owner_db.query(ContentItem).filter(ContentItem.tenant_id == world.tenant_a,
                                               ContentItem.kind == "seller_letter").all()
    assert len(items) == 1 and items[0].status == "in_review"
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY)  # same day: no duplicate
    assert rec["counts"]["queued"] == 1
    b = re_pipeline.board(owner_db, world.tenant_a, TODAY)
    assert len(b["runs"]) == 1 and b["ran_today"]  # one record per day, latest kept
    owner_db.rollback()


def test_daily_run_once_a_day_and_global_stop(client, world, make_token, owner_db,
                                              monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/pipeline/run"), headers=h, json={"auto": True})
    assert r.status_code == 200 and r.json()["runs"] == []  # no leads, no run
    client.post(u(world, "/hub/import"), headers=h, json={"text": LIST, "list_type": "sheriff"})
    r = client.post(u(world, "/pipeline/run"), headers=h, json={"auto": True})
    assert r.json()["run"]["trigger"] == "daily" and r.json()["ran_today"]
    r = client.post(u(world, "/pipeline/run"), headers=h, json={"auto": True})
    assert "run" not in r.json() and len(r.json()["runs"]) == 1  # once a day
    owner_db.get(Tenant, world.tenant_a).stopped_at = datetime.now(UTC)
    owner_db.commit()
    r = client.post(u(world, "/pipeline/run"), headers=h)
    assert r.status_code == 409 and "Global Stop" in r.text
    with pytest.raises(re_pipeline.Stopped):
        re_pipeline.run(owner_db, world.tenant_a, None, TODAY)
    owner_db.get(Tenant, world.tenant_a).stopped_at = None
    owner_db.commit()


def test_research_failure_does_not_stop_the_run(owner_db, world, monkeypatch):
    def down(*a, **k):
        raise TimeoutError("down")
    monkeypatch.setattr(re_hub, "research", down)
    re_hub.import_rows(owner_db, world.tenant_a, None, LIST, "sheriff")
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY)
    assert "didn't answer (TimeoutError)" in rec["steps"][2]["did"]
    owner_db.rollback()


def test_costs_are_only_what_was_spent(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None, LIST, "sheriff")
    re_pipeline.add_cost(owner_db, world.tenant_a, None, "traced", 50, "test record", 1)
    b = re_pipeline.board(owner_db, world.tenant_a, TODAY)
    st = {s["key"]: s["cost_cents"] for s in b["stages"]}
    assert st["traced"] == 50 and st["analyzed"] == 0
    assert b["spent_cents"] == 50 and b["cost_per_lead_cents"] == 25
    assert b["cost_per_contract_cents"] is None  # no contract, no per-contract number
    with pytest.raises(flip.Refused):
        re_pipeline.add_cost(owner_db, world.tenant_a, None, "nowhere", 1, "x")
    owner_db.rollback()


def test_outcomes_logged_by_a_person(client, world, make_token, monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    h = auth(make_token, world.alice)
    hub = client.post(u(world, "/hub/import"), headers=h,
                      json={"text": LIST, "list_type": "sheriff"}).json()["hub"]
    pine = next(ld for ld in hub["leads"] if "Pine" in ld["address"])
    for kind in ("sent", "sent", "replied", "appointment"):
        r = client.post(u(world, "/pipeline/outcome"), headers=h,
                        json={"lead_id": pine["id"], "kind": kind, "channel": "mail"})
        assert r.status_code == 201, r.text
    n = {s["key"]: s["n"] for s in r.json()["stages"]}
    assert (n["sent"], n["replied"], n["appointment"], n["offer"]) == (1, 1, 1, 0)
    assert len(r.json()["outcomes"]) == 4
    bad = [({"lead_id": pine["id"], "kind": "won"}, 422),
           ({"lead_id": pine["id"], "kind": "sent", "channel": "fax"}, 422),
           ({"lead_id": pine["id"], "kind": "sent", "date": "2099-01-01"}, 422),
           ({"lead_id": "nope", "kind": "sent"}, 404)]
    for body, code in bad:
        assert client.post(u(world, "/pipeline/outcome"), headers=h,
                           json=body).status_code == code
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/pipeline"), headers=carol).status_code == 200
    assert client.post(u(world, "/pipeline/outcome"), headers=carol,
                       json={"lead_id": pine["id"], "kind": "sent"}).status_code == 403
    assert client.post(u(world, "/pipeline/run"), headers=carol).status_code == 403
    r = client.post(u(world, "/pipeline/run"), headers=h)
    assert r.status_code == 200 and r.json()["run"]["trigger"] == "button"


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_pipeline_on_home(client, world, make_token, where, monkeypatch):
    monkeypatch.setattr(re_hub, "research", no_research)
    h = auth(make_token, world.alice)
    client.post(u(world, "/hub/import"), headers=h, json={"text": LIST, "list_type": "sheriff"})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#repipe197 .re-lastrun li")  # the once-a-day run on opening
        assert "daily, on opening Home" in page.inner_text("#repipe197 .re-lastrun summary")
        assert page.inner_text("#repipe197 [data-stage=contract] .v") == "0"
        page.click("#repipe197 .re-run")
        page.wait_for_selector("#repipe197 .re-lastrun summary >> text=by you")
        assert page.inner_text("#repipe197 [data-stage=traced] .n") == "$0.00"
        page.select_option("#repipe197 .re-o-kind", "sent")
        page.select_option("#repipe197 .re-o-ch", "mail")
        page.click("#repipe197 .re-o-log")
        page.wait_for_selector("#repipe197 .re-olist li")
        assert page.inner_text("#repipe197 [data-stage=sent] .v") == "1"
        page.locator("#repipe197").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
