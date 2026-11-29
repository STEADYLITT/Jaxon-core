"""ADR-075: Jackson's Opportunities view, finished. The console's quick buttons act (Simulate
or Plan the top idea, preview the morning email: nothing sent), and the City's holographic
board opens a panel with one-click Simulate, Plan and Propose Launch. Real rows only."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_ventures import idea

from jackson_api.models import Launch


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_brief_preview_is_the_real_email_and_sends_nothing(client, world, alice, owner_db,
                                                           monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_FROM", raising=False)
    idea(owner_db, world)
    b = client.get(f"/tenants/{world.tenant_a}/ideas/brief/preview", headers=alice).json()
    assert b["sent"] is False and b["mode"] == "MOCK"
    assert b["missing"] == ["RESEND_API_KEY", "RESEND_FROM"]
    assert b["top"] == ["Replay Trainer community"]
    assert "TOP IDEAS" in b["text"] and "https://a.example/c" in b["text"]


def test_city_board_carries_evidence_and_whether_it_can_be_proposed(client, world, alice,
                                                                     owner_db):
    idea(owner_db, world)
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    i = s["ideas"][0]
    assert i["evidence"] == ["https://a.example/c"] and i["has_plan"] is True
    assert i["research_only"] is False and i["thesis"].startswith("A community")


def test_city_board_panel_simulates_and_proposes(client, world, make_token, maker, owner_db,
                                                 drain):
    from test_city_ui import city, until

    from jackson_api.models import WorkflowRun

    oid = idea(owner_db, world)
    with city(client, world, make_token(world.alice)) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'board'})")
        panel = page.wait_for_selector("[data-panel=board]")
        assert "Replay Trainer community" in panel.text_content()
        assert page.get_attribute("[data-panel=board] a.evidence", "href") == "https://a.example/c"
        page.click("[data-panel=board] button:has-text('Simulate')")
        page.wait_for_selector("[data-panel=board] .msg:has-text('Simulate started')")
        page.click("[data-panel=board] button:has-text('Propose Launch')")
        page.wait_for_selector("[data-panel=board] .msg:has-text('waits for your OK')")
        assert problems == [], problems
    la = owner_db.scalar(select(Launch).where(Launch.opportunity_id == oid))
    assert la.status == "proposed" and la.proposed_by == "jackson"  # still needs Steady's OK
    assert owner_db.scalar(select(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a, WorkflowRun.objective.like("Simulate idea:%")))


def test_console_quick_buttons_act(client, world, make_token, owner_db, monkeypatch):
    from test_console_ui import console

    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    idea(owner_db, world)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.wait_for_selector("#jk-q-sim:not([disabled])")
        page.click("#jk-q-brief")
        page.wait_for_selector("#jk-brief:not([hidden])")
        txt = page.text_content("#jk-brief")
        assert "MOCK: set RESEND_API_KEY" in txt and "Replay Trainer community" in txt
        page.click("#jk-q-plan")
        page.wait_for_selector("#jk-msg:has-text('Plan started')")
        assert errors == []
