"""ADR-205: the Real Estate Team as proposed agents (drafts, owner proposes, one-tap cards,
nothing runs until approved and tested) and the make-it-real checklist (names only, never
values; manual ticks only for what Jackson can't see)."""

from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console

from jackson_api import re_agents
from jackson_api.models import AgentSpec

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "205-re-team"
VARS = ["BATCHDATA_API_TOKEN", "BATCHDATA_CENTS_PER_RECORD", "BRIGHT_RESO_TOKEN",
        "BRIGHT_RESO_URL", "ELEVENLABS_API_KEY",
        "INVESTOR_PORTAL_TENANT_ID", "INVESTOR_PORTAL_TOKEN", "PUBLIC_BASE_URL",
        "REALESTATEAPI_KEY", "RENTCAST_API_KEY", "RENTCAST_MONTHLY_CALLS", "RESEND_API_KEY",
        "RESEND_FROM", "RESEND_WEBHOOK_SECRET",
        "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "UNSUBSCRIBE_SECRET"]


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_the_six_are_proposed_as_drafts_once(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    t = client.get(u(world, "/team"), headers=h).json()
    assert [a["role"] for a in t["agents"]] == ["Deal Finder", "Skip Tracer", "Analyst",
                                                "Outreach", "Call Coach", "Closer / TC"]
    assert all(a["state"] == "not proposed" for a in t["agents"])
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/team/propose"), headers=carol).status_code == 403
    r = client.post(u(world, "/team/propose"), headers=h)
    assert r.status_code == 200 and len(r.json()["added"]) == 6
    assert all(a["state"] == "proposed" for a in r.json()["agents"])
    assert client.post(u(world, "/team/propose"), headers=h).json()["added"] == []
    specs = owner_db.scalars(select(AgentSpec).where(
        AgentSpec.tenant_id == world.tenant_a, AgentSpec.name.in_(re_agents.NAMES))).all()
    assert len(specs) == 6 and {s.status for s in specs} == {"draft"}
    for s in specs:
        assert "Rule Zero" in s.instructions and "DRAFT" in s.instructions
        assert "compliance gate" in s.instructions and s.source_ref == re_agents.SOURCE
    # the proposal cards say who they are and why some are medium risk
    c = {x["name"]: x for x in client.get(f"/tenants/{world.tenant_a}/app/agent-proposals",
                                          headers=h).json()["proposals"]}
    assert c["re-outreach"]["source"] == re_agents.SOURCE
    assert c["re-outreach"]["risk"]["level"] == "medium"
    assert "homeowners" in c["re-outreach"]["risk"]["why"]
    assert c["re-call-coach"]["risk"]["why"].startswith("It prepares calls")
    assert c["re-analyst"]["risk"]["level"] == "low"
    assert c["re-closer-tc"]["makes"] == "drafts only, for your review"


def test_an_agent_steady_already_has_is_never_touched(owner_db, world):
    from jackson_api.routes_agents import _new_version

    _new_version(owner_db, world.tenant_a, None, {
        "name": "re-analyst", "role": "Mine", "objective": "my own", "instructions": "x",
        "model_profile": "standard", "allowed_tools": [], "success_tests": [],
        "escalation": ""}, "owner")
    added = re_agents.seed(owner_db, world.tenant_a, None)
    assert "re-analyst" not in added and len(added) == 5
    owner_db.rollback()


def test_checklist_names_only_and_reads_what_is_set(client, world, make_token, monkeypatch):
    for v in VARS:
        monkeypatch.delenv(v, raising=False)
    h = auth(make_token, world.alice)
    k = client.get(u(world, "/team"), headers=h).json()["checklist"]
    assert k["vars"] == VARS and k["done"] == 0
    items = {i["key"]: i for g in k["groups"] for i in g["items"]}
    assert set(items) >= {"batchdata", "datacap", "dnc", "pa", "lawyer", "postal", "resend",
                          "replies", "twilio", "a2p", "aivoice", "mailvendor", "form",
                          "budget", "agents", "rentcast", "buyers", "capital",
                          "comps_file", "reapi", "mls_feed"}
    assert all(i["who"] and i["cost"] for i in items.values())
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC-secret-value-xyz")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok-secret-value-xyz")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+17175550100")
    r = client.get(u(world, "/team"), headers=h)
    assert "secret-value" not in r.text and "5550100" not in r.text  # names only
    items = {i["key"]: i for g in r.json()["checklist"]["groups"] for i in g["items"]}
    assert items["twilio"]["done"] and not items["a2p"]["done"]
    # what Jackson can't see is ticked by the owner only
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/team/checklist"), headers=carol,
                      json={"key": "dnc", "done": True}).status_code == 403
    assert client.put(u(world, "/team/checklist"), headers=h,
                      json={"key": "twilio", "done": True}).status_code == 422
    k = client.put(u(world, "/team/checklist"), headers=h,
                   json={"key": "lawyer", "done": True}).json()
    items = {i["key"]: i for g in k["groups"] for i in g["items"]}
    assert items["lawyer"]["done"] and items["lawyer"]["ticked"] and k["done"] == 2
    k = client.put(u(world, "/team/checklist"), headers=h,
                   json={"key": "lawyer", "done": False}).json()
    assert k["done"] == 1


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_team_on_home(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#reteam205 .re-t-propose")
        assert page.locator("#reteam205 .re-tagent").count() == 6
        page.click("#reteam205 .re-t-propose")
        page.wait_for_selector("#reteam205 .re-t-where")
        assert page.get_attribute("#reteam205 [data-agent=re-deal-finder]",
                                  "data-state") == "proposed"
        page.check("#reteam205 [data-key=dnc] .re-mr-tick")
        page.wait_for_selector("#reteam205 [data-key=dnc].done")
        assert "Make it real ·" in page.inner_text("#reteam205 .re-mr-h")
        page.locator("#reteam205").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
