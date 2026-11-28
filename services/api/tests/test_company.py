"""ADR-067: every business is its own company: the Brain, four chiefs, 12 agents each, a
knowledge layer, and owner-set autonomy that the policy engine really enforces."""

import uuid

import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api import company as CO
from jackson_api.models import Approval, RevenueEntry, Task
from jackson_api.worker import TaskResult, Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_the_org_is_the_spec_four_chiefs_of_twelve_each_fully_defined():
    assert set(CO.CHIEFS) == {"cmo", "cro", "coo", "cfo"}
    names = {c: [a.name for a in CO.AGENTS if a.chief == c] for c in CO.CHIEFS}
    assert names["cmo"][:3] == ["Content Manager", "Trend Researcher", "Writer"]
    assert names["cro"][-1] == "Win-Back" and names["coo"][-1] == "Escalation"
    assert names["cfo"][-1] == "Morning Reporter"
    assert len({a.key for a in CO.AGENTS}) == 48
    from jackson_api.worker import default_handlers

    h = default_handlers()
    for a in CO.AGENTS:
        assert a.role and a.playbook and a.triggers and 0 <= a.autonomy <= 3
        assert all(k in h for k in a.kinds), a.key          # no pretend hands
        assert all(e in CO.INTERRUPTS for e in a.escalates)
    # the escalation agent carries exactly the six interrupts
    assert set(CO.BY_KEY["escalation"].escalates) == set(CO.INTERRUPTS)


def test_company_view_is_real_rows_only(client, world, alice, owner_db):
    r = client.get(f"/tenants/{world.tenant_a}/companies", headers=alice).json()
    assert r["holding"]["name"] == "Jackson Vale"
    assert "Replay Trainer" in r["suggested"]
    c = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}", headers=alice).json()
    assert c["brain"]["name"] == "The Brain" and len(c["chiefs"]) == 4
    assert all(len(ch["agents"]) == 12 for ch in c["chiefs"])
    rev = c["stats"]["revenue_30d"]
    assert rev["value"] is None and "no sales" in rev["note"]  # never invented
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=world.biz_a,
                              kind="actual", amount_cents=4900, source="whop",
                              reference=f"t-{uuid.uuid4().hex[:6]}", period="2026-11"))
    owner_db.commit()
    c = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}", headers=alice).json()
    assert c["stats"]["revenue_30d"]["value"] == 49.0
    agents = {a["key"]: a for ch in c["chiefs"] for a in ch["agents"]}
    assert agents["call_booker"]["status"] == "not built" and agents["call_booker"]["gap"]
    assert agents["video_maker"]["status"] == "needs keys" and agents["video_maker"]["needs"]
    tickets = agents["support_manager"]["kpis"][0]
    assert tickets["value"] is None and "phase 2" in tickets["note"]
    assert [k["folder"] for k in c["knowledge"]] == list(CO.FOLDERS)
    assert {s["name"] for s in c["servers"]} == {"Signal", "Content", "Sales", "Agent"}


def test_knowledge_layer_and_setup(client, world, alice, make_token):
    base = f"/tenants/{world.tenant_a}/companies/{world.biz_a}/knowledge"
    d = client.post(base, headers=alice, json={"folder": "offer", "title": "Main offer",
                                               "body": "Replay Trainer, $49/mo."})
    assert d.status_code == 201
    assert client.post(base, headers=alice, json={"folder": "offer",
                                                  "title": "Main offer"}).status_code == 409
    assert client.post(base, headers=alice, json={"folder": "secrets",
                                                  "title": "x"}).status_code == 422
    did = d.json()["id"]
    assert client.put(f"{base}/{did}", headers=alice, json={"body": "v2"}).status_code == 200
    c = client.get(f"/tenants/{world.tenant_a}/companies/{world.biz_a}", headers=alice).json()
    offer = next(k for k in c["knowledge"] if k["folder"] == "offer")
    assert offer["docs"][0]["body"] == "v2"
    carol = auth(make_token, world.carol)
    s = f"/tenants/{world.tenant_a}/companies/setup"
    assert client.post(s, headers=carol, json={"companies": [{"name": "X"}]}).status_code == 403
    made = client.post(s, headers=alice, json={"companies": [
        {"name": "Replay Trainer", "line": "factory"}, {"name": "SHRED 90"}]}).json()
    assert [m["name"] for m in made["created"]] == ["Replay Trainer", "SHRED 90"]
    again = client.post(s, headers=alice, json={"companies": [{"name": "replay trainer"}]})
    assert again.json()["created"] == []


def _run(client, world, alice, maker, kind, handler):
    w = Worker(maker, handlers={kind: handler}, retry_base_seconds=0)
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=alice, json={
        "type": "PLAN", "objective": "post", "business_id": str(world.biz_a),
        "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    w.run_once()
    return r.json()["id"]


def test_owner_set_autonomy_is_enforced(client, world, alice, make_token, maker, owner_db,
                                        drain):
    from jackson_api.policy import Action, Category

    def post(ctx):
        ctx.authorize(Action(Category.PUBLIC_POST, "post to instagram", channel="social",
                             target="instagram"))
        return TaskResult({"posted": True})

    base = f"/tenants/{world.tenant_a}/companies/{world.biz_a}/agents"
    carol = auth(make_token, world.carol)
    assert client.put(f"{base}/content_manager", headers=carol,
                      json={"autonomy": 0}).status_code == 403
    assert client.put(f"{base}/nobody", headers=alice, json={"autonomy": 0}).status_code == 404
    # The Brain (plan) switched off: outward actions are refused, drafts still fine
    r = client.put(f"{base}/brain", headers=alice, json={"autonomy": 0})
    assert r.status_code == 200 and r.json()["status"] == "off", r.json()
    run = _run(client, world, alice, maker, "plan", post)
    t = owner_db.scalar(select(Task).where(Task.run_id == uuid.UUID(run)))
    assert t.status == "failed" and "switched off" in (t.error or "")
    # drafts only: it asks, every time
    client.put(f"{base}/brain", headers=alice, json={"autonomy": 1})
    run = _run(client, world, alice, maker, "plan", post)
    ap = owner_db.scalar(select(Approval).where(Approval.run_id == uuid.UUID(run)))
    assert ap is not None and "drafts only" in ap.reason


def test_console_companies_page(client, world, make_token, owner_db):
    """The console lists each company with its top stats; the company page shows the
    Brain, 4 chiefs x 12 agents, and the owner changes an agent's autonomy there."""
    from test_console_ui import console

    tok = make_token(world.alice)
    with console(client, world, tok) as (page, errors):
        card = page.wait_for_selector(f".co-card[data-company='{world.biz_a}']")
        assert "Waiting on your yes" in card.text_content()
        assert "Replay Trainer" in page.text_content("#co-suggest")
        card.click()
        page.wait_for_selector("#codlg[open] .co-chief[data-chief=cfo] "
                               "[data-agent=morning_reporter]")
        assert page.locator(".co-chief").count() == 4
        assert page.locator(".co-chief .co-agent").count() == 48
        page.click(".co-chief [data-agent=writer] summary")
        page.select_option("[data-autonomy=writer]", "1")
        page.wait_for_selector("#co-dmsg:has-text('Writer: drafts only')")
        page.select_option("#co-kfolder", "brand")
        page.fill("#co-ktitle", "Voice")
        page.fill("#co-kbody", "Plain, calm, no hype.")
        page.click("#co-kform button[type=submit]")
        page.wait_for_selector("[data-folder=brand] summary:has-text('(1)')")
        assert errors == []
