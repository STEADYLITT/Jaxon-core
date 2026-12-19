"""ADR-259: Jackson's org chart. Jackson (CEO) -> leg managers -> department managers ->
team leads -> workers, each with one job, what it makes, who approves it and where it goes
next. Workers make drafts only; approvers are fixed AI checks; parked legs don't run."""

import importlib
import json

import pytest
from conftest import auth
from sqlalchemy import select
from test_marketing import sv

from jackson_api import org_chart as oc
from jackson_api import org_work as ow
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import MemoryRecord


@pytest.fixture()
def marketing(monkeypatch):
    monkeypatch.delenv("JACKSON_MODE", raising=False)


def t(world, p):
    return f"/tenants/{world.tenant_a}{p}"


def test_the_chart_is_a_full_org_with_one_job_each():
    c = oc.counts()
    assert c["total"] >= 100 and c["workers"] >= 100
    assert [lg["key"] for lg in oc.LEGS][:7] == oc.LOOP
    assert oc.LEGS[-1]["key"] == "budget"
    keys = [x["key"] for _lg, _d, x in oc.workers()]
    assert len(keys) == len(set(keys))  # one job, one worker
    for lg in oc.LEGS:
        assert lg["manager"] and lg["depts"]
        for d in lg["depts"]:
            assert d["manager"] and d["where"] and d["how"] and d["what"] and d["workers"]
            assert d["then"] == "jackson" or oc.find_dept(d["then"]) is not None
            approved = False
            for x in oc.chain(d):
                assert x["job"] and x["makes"] and x["hands_to"]
                approved = approved or x["approver"]
                if x["live"]:  # a check always comes before anything that would go out
                    assert approved, x["key"]
            for team in d["teams"]:
                assert team["lead"] and team["workers"]


def test_marketing_breaks_down_the_way_steady_drew_it():
    mk = next(lg for lg in oc.LEGS if lg["key"] == "marketing")
    assert [d["name"] for d in mk["depts"]][:4] == ["Content", "Emails", "Ads", "Landing page"]
    content = oc.find_dept("marketing.content")[1]
    for where in ("TikTok", "Instagram", "YouTube Shorts", "Facebook", "LinkedIn"):
        assert where in content["where"]
    assert content["flow"][0] == "idea" and content["flow"][-1] == "results"
    ch = {x["key"]: x for x in oc.chain(content)}
    assert ch["script_writer"]["approved_by"] == "script_approver"
    assert ch["veo_video"]["approved_by"] == "video_approver"
    assert ch["video_approver"]["hands_to"] == "tiktok_poster"
    assert "GEMINI_API_KEY" in ch["veo_video"]["keys"]
    assert ch["content_results"]["hands_to"] == "research.ideas"  # results loop back


def test_the_research_add_list_is_in_and_compliance_goes_last():
    keys = {f"{lg['key']}.{d['key']}" for lg in oc.LEGS for d in lg["depts"]}
    for k in ("sales.lead_response", "offer.positioning", "compliance.gate",
              "marketing.creative_testing", "data.tracking", "sales.deliverability",
              "retention.winback", "retention.referrals", "marketing.search",
              "marketing.engagement", "hq.traffic"):
        assert k in keys, k
    for lg in oc.LEGS:
        for d in lg["depts"]:
            for x in oc.chain(d):
                assert (x["gate"] == "compliance.gate") == bool(x["live"])
    o = {"trading": True}
    assert ow.gate(o, "send an email", f"Hi. Unsubscribe here.\n\n{DISCLAIMER}") == []
    fixes = ow.gate(o, "send an email", "Built with Base44. Get rich!")
    assert len(fixes) == 4  # claims, risk line, brand, unsubscribe
    assert ow.gate({}, "post", "Our AI customer said this review is great")


def test_reused_agents_exist_in_their_leg_modules():
    for _lg, _d, x in oc.workers():
        if x["uses"]:
            mod, key = x["uses"].split(".")
            m = importlib.import_module(f"jackson_api.{mod}")
            assert key in [a["key"] for a in m.AGENTS], x["uses"]


def test_the_chart_reads_with_keys_by_name_only(client, world, make_token, monkeypatch,
                                                marketing):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini-value")
    d = client.get(t(world, "/app/org"), headers=auth(make_token, world.alice)).json()
    assert d["counts"]["total"] >= 100
    legs = {lg["key"]: lg for lg in d["legs"]}
    assert legs["sales"]["parked"] and not legs["marketing"]["parked"]
    veo = next(x for dp in legs["marketing"]["depts"] for x in dp["workers"]
               if x["key"] == "veo_video")
    assert veo["keys_missing"] == [] and "secret-gemini-value" not in json.dumps(d)


def _offer(client, world, make_token, owner_db, trading=True):
    sv(owner_db, world)
    r = client.post(t(world, "/app/marketing/offers"), json={
        "name": "Options class", "price": "$497", "link": "https://steadylitt.com/u",
        "audience": "new options traders", "trading": trading},
        headers=auth(make_token, world.alice))
    assert r.status_code == 200, r.text
    return r.json()["offer"]["id"]


def test_a_department_runs_in_hand_off_order_as_drafts(client, world, make_token,
                                                      owner_db, marketing):
    oid = _offer(client, world, make_token, owner_db)
    h = auth(make_token, world.alice)
    r = client.post(t(world, "/app/org/depts/marketing.emails/run"),
                    json={"offer_id": oid}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ran"] == [x["key"] for x in oc.find_dept("marketing.emails")[1]["workers"]]
    assert d["stopped"] is None
    assert "email_sender" in d["waits_for_yes"]
    by = {w["agent"]: w for w in d["work"]}
    assert by["email_sender"]["gate"]["passed"] is False  # a template has no unsubscribe line
    assert by["email_drafter"]["source"] == "template"  # no model in tests: says so
    assert DISCLAIMER in by["email_drafter"]["text"]
    assert by["email_approver"]["passed"] is True
    assert "nothing went out" in by["email_sender"]["text"]
    rows = owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == world.tenant_a,
        MemoryRecord.key.like(f"{ow.KEY}{oid}:%"), MemoryRecord.status == "active")).all()
    assert len(rows) == len(d["ran"])
    view = client.get(t(world, f"/app/org?offer={oid}"), headers=h).json()
    em = next(dp for lg in view["legs"] for dp in lg["depts"] if dp["key"] == "emails")
    assert all(x["work"] for x in em["workers"])


def test_an_approver_flags_hype_and_a_missing_risk_line(owner_db, world):
    o = {"name": "x", "trading": True, "link": ""}
    ok, fixes = ow._check(o, [{"agent_name": "Writer", "text": "Get rich with passive income!",
                               "approver": False, "live": None}])
    assert not ok and any("risk line" in f for f in fixes) and len(fixes) >= 2
    assert ow._check(o, [])[0] is False


def test_parked_legs_and_strangers_dont_run(client, world, make_token, owner_db,
                                            marketing):
    oid = _offer(client, world, make_token, owner_db, trading=False)
    h = auth(make_token, world.alice)
    r = client.post(t(world, "/app/org/workers/cold_writer/run"), json={"offer_id": oid},
                    headers=h)
    assert r.status_code == 409 and "parked" in r.json()["detail"]["message"]
    r = client.post(t(world, "/app/org/workers/script_writer/run"), json={"offer_id": oid},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(t(world, "/app/org/workers/nobody/run"), json={"offer_id": oid},
                    headers=h)
    assert r.status_code == 404
    r = client.post(t(world, "/app/org/workers/script_writer/run"),
                    json={"offer_id": "000000000000"}, headers=h)
    assert r.status_code == 409


def test_the_console_has_the_org_chart(client):
    assert client.get("/console/org.js").status_code == 200
    assert '"org"' in client.get("/console/jackson.js").text
    assert "/console/org.js" in client.get("/console").text
