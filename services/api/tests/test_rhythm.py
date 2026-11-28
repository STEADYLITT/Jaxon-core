"""ADR-069: the rhythm. The Brain's weekly plan per company comes from real numbers and the
live model only; the morning page and the tax export are real rows."""

import json
import uuid
from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import auth
from sqlalchemy import select, update

from jackson_api import ideas as I
from jackson_api import rhythm as RH
from jackson_api.models import (
    KnowledgeDoc,
    Launch,
    LaunchStep,
    RevenueEntry,
    WeeklyPlan,
    WorkflowRun,
)
from jackson_api.models_ai.mock_provider import MockProvider
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


PLAN = {"goals": ["Get the first 3 paying members"],
        "cmo": [{"task": "3 before/after reels", "measure": "3 posts published"}],
        "cro": [{"task": "Call the 2 leads who replied", "measure": "2 calls booked"}],
        "coo": [{"task": "Write the onboarding help page", "measure": "page in /operations"}],
        "cfo": [{"task": "Connect Whop so revenue is real", "measure": "WHOP_API_KEY set"}]}


@pytest.fixture()
def brain(monkeypatch):
    real = MockProvider.complete

    def complete(self, req, model):
        r = real(self, req, model)
        if "cmo" in (req.json_schema or {}).get("properties", {}):
            body = json.loads(req.user)
            assert "kpis" in body["numbers"]  # it plans from the real numbers it was given
            return replace(r, mode="live", text=json.dumps(PLAN))
        return r
    monkeypatch.setattr(MockProvider, "complete", complete)


def _weekly(client, world, alice, maker):
    r = client.post(f"/tenants/{world.tenant_a}/companies/weekly", headers=alice,
                    json={"enabled": True})
    assert r.status_code == 200, r.text
    Worker(maker, retry_base_seconds=0).run_once()


def test_a_mock_model_plans_nothing(client, world, alice, maker, owner_db, drain):
    _weekly(client, world, alice, maker)
    p = owner_db.scalar(select(WeeklyPlan).where(WeeklyPlan.business_id == world.biz_a))
    assert p.status == "skipped" and "MOCK" in p.reason and p.plan == {}
    w = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/week",
                   headers=alice).json()
    assert w["plan"]["status"] == "skipped"


def test_the_brain_assigns_each_chief_and_a_task_can_start(client, world, alice, maker,
                                                           owner_db, drain, brain):
    _weekly(client, world, alice, maker)
    w = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/week",
                   headers=alice).json()["plan"]
    assert w["status"] == "ready" and w["plan"]["cmo"][0]["task"] == "3 before/after reels"
    assert w["pnl_30d"]["value"] is None  # no sales: no P&L invented
    r = client.post(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/assignments",
                    headers=alice, json={"chief": "cro", "index": 0})
    assert r.status_code == 201
    run = owner_db.get(WorkflowRun, uuid.UUID(r.json()["run_id"]))
    assert run.business_id == world.biz_a and "AI CRO: Call the 2 leads" in run.objective
    assert client.post(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/assignments",
                       headers=alice, json={"chief": "cro", "index": 4}).status_code == 404
    # the next week is queued for Monday 07:00 UTC
    nxt = RH.next_monday_7()
    assert nxt.weekday() == 0 and nxt.hour == 7


def test_sop_writer_writes_how_we_ran_it_from_real_steps(world, owner_db):
    la = Launch(tenant_id=world.tenant_a, business_id=world.biz_a, title="Venture: Replay",
                plan="", proposed_by="jackson", status="proposed", total_budget_cents=0,
                daily_cap_cents=0, channels={}, kill_rules={}, version=1)
    owner_db.add(la)
    owner_db.flush()
    for i, (k, st) in enumerate((("research", "done"), ("community_post", "skipped")), 1):
        owner_db.add(LaunchStep(tenant_id=world.tenant_a, launch_id=la.id, seq=i, kind=k,
                                title=f"Step {i}", params={}, status=st,
                                result={"skipped": "rules limit promotion"} if st == "skipped"
                                else {}))
    owner_db.commit()
    from jackson_api.models import User

    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    owner_db.execute(update(Launch).where(Launch.id == la.id).values(
        status="completed", approved_by=uid, approved_at=la.created_at,
        starts_at=la.created_at, ends_at=la.created_at + timedelta(days=1)))
    owner_db.commit()
    assert RH.sop_pages(owner_db, world.tenant_a) == 1
    d = owner_db.scalar(select(KnowledgeDoc).where(KnowledgeDoc.business_id == world.biz_a))
    assert d.folder == "operations" and d.written_by == "sop_writer"
    assert "2. Step 2 [community_post] — skipped: rules limit promotion" in d.body
    assert RH.sop_pages(owner_db, world.tenant_a) == 0  # once


def test_morning_page_and_tax_export_are_real_rows(client, world, alice, owner_db):
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=world.biz_a, kind="actual",
                              amount_cents=4900, period="2026-11", source="manual",
                              reference="m1"))
    owner_db.commit()
    m = client.get(f"/tenants/{world.tenant_a}/companies-morning", headers=alice).json()
    page = next(p for p in m["pages"] if p["id"] == str(world.biz_a))
    assert page["came_in"]["sales_usd"] == 49.0 and page["went_out"]["posts"] == 0
    assert "YOUR COMPANIES THIS MORNING" in m["text"] and "$49.00 sales" in m["text"]
    text = I.brief_text([], [], [], [], m["pages"])
    assert text.index("YOUR COMPANIES") < text.index("TOP IDEAS")
    csv = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}/export.csv",
                     headers=alice)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("month,currency,revenue")
    assert lines[1].endswith(",USD,49.00,0.00,0.00,0.0000")


def test_console_week_and_morning_page(client, world, alice, make_token, maker, owner_db,
                                       drain, brain):
    from test_console_ui import console

    _weekly(client, world, alice, maker)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.wait_for_selector("#wk-on:checked")
        page.click("#mp-box summary")
        page.wait_for_selector("#mp-text:has-text('YOUR COMPANIES THIS MORNING')")
        page.click(f".co-card[data-company='{world.biz_a}']")
        page.wait_for_selector("[data-week=cmo]:has-text('3 before/after reels')")
        page.click("[data-week=cro] button")
        page.wait_for_selector("#co-dmsg:has-text('AI CRO started')")
        assert errors == []
