"""ADR-146: the daily scan covers every line with Track B-style tests; Home shows Jackson's
top pick today. Real rows only; an older pick is labelled, never passed off as today's."""

import uuid
from datetime import UTC, datetime, timedelta

from conftest import run_state
from sqlalchemy import select, update
from test_ideas import VID, alice, router, sources  # noqa: F401

from jackson_api import ideas as I
from jackson_api import picks
from jackson_api.db import bind_tenant
from jackson_api.models import Opportunity
from jackson_api.worker import Worker

ECON = {"price_usd": 19, "unit_cost_usd": 1, "units_per_month": 20,
        "inputs": [{"name": "price", "value": 19, "source": VID}]}
NOPRICE = {"price_usd": None, "unit_cost_usd": None, "units_per_month": None, "inputs": []}
PLAN = {"budget_usd": 10, "days": 14, "steps": []}


def idea(line, title, p=0.5, econ=None, test=True):
    i = {"line": line, "title": title, "thesis": f"{title}: real demand.",
         "evidence": [{"url": VID, "fact": "2.4M views in a day"}],
         "economics": econ or ECON, "probability": p, "probability_reason": "demand",
         "next_step": "simulate", "kind": "opportunity", "business": "", "plan": PLAN}
    if test:
        i["test"] = {"offer": f"A $19 {title} starter kit for new clippers",
                     "first_steps": ["product page draft", "3 post drafts", "checkout link",
                                     "a 4th step is dropped"]}
    return i


REPLY = {"ideas": [
    idea("clips", "GTA 6 clip pack", 0.6),
    idea("courses", "Clipping 101 mini course", 0.7),
    idea("courses", "Second course", 0.4), idea("courses", "Third course", 0.3),
    idea("courses", "Fourth course is over the per-line cap", 0.9),
    idea("realestate", "Wholesale list", 0.9),
]}


def test_validate_caps_per_line_and_fixes_the_test_rules():
    ideas, dropped = I.validate(REPLY["ideas"], {VID}, {"clips", "courses", "realestate"})
    assert dropped == 1  # the 4th courses idea: at most 3 per line
    t = {i["title"]: i for i in ideas}
    test = t["Clipping 101 mini course"]["test"]
    assert test["offer"].startswith("A $19") and len(test["first_steps"]) == 3
    # the goal, cap and stop rule are rules, not the model's words
    assert test["goal"] == "1 real sale in 14 days" and test["cap_usd"] == 20.0
    assert test["ads"] == "none" and test["stop"].startswith("Stop if there is no real sale")
    assert t["Wholesale list"]["test"] is None  # real estate is research only
    no = I.validate([idea("clips", "No test given", test=False)], {VID}, {"clips"})[0]
    assert no[0]["test"] is None
    cv = I.coverage(ideas, ["clips", "courses", "ecommerce"])
    assert cv["by_line"] == {"clips": 1, "courses": 3, "ecommerce": 0, "realestate": 1}
    assert cv["missing"] == ["ecommerce"]


def test_scan_asks_for_every_line_and_saves_the_test(client, world, alice, maker,  # noqa: F811
                                                     owner_db, drain, sources):  # noqa: F811
    seen = {}
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": uuid.uuid4().hex})
    Worker(maker, router=router(REPLY, seen), retry_base_seconds=0).run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    assert "Cover every line" in seen["prompt"] and "ONE real sale in 14 days" in seen["prompt"]
    out = tasks[0].output
    assert out["coverage"]["by_line"]["courses"] == 3 and "ecommerce" in out["coverage"]["missing"]
    assert "lines covered" in out["summary"]
    bind_tenant(owner_db, world.tenant_a)
    o = owner_db.scalar(select(Opportunity).where(Opportunity.title == "GTA 6 clip pack"))
    assert o.scores["test"]["offer"].startswith("A $19 GTA 6 clip pack")

    h = client.get(f"/tenants/{world.tenant_a}/app/home", headers=alice).json()
    t = h["pick"]
    assert t["fresh"] is True and t["pick"]["title"] in {"Clipping 101 mini course",
                                                        "GTA 6 clip pack"}
    assert t["pick"]["sources"][0]["url"] == VID and t["pick"]["test"]["offer"]
    assert t["pick"]["why"] and "fit" in t["pick"]
    lines = {b["line"]: b for b in t["by_line"]}
    assert lines["courses"]["ideas_today"] == 3 and lines["courses"]["best"]
    assert lines["ecommerce"]["ideas_today"] == 0
    assert lines["ecommerce"]["note"] == "no sourced idea in today's scan"
    assert lines["realestate"]["note"] == "research only: never sold in a test"
    assert t["covered"] == 3  # clips, courses, realestate (research)


def test_an_older_pick_is_labelled_not_passed_off_as_today(client, world, alice, maker,  # noqa: F811
                                                          owner_db, drain, sources):  # noqa: F811
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": uuid.uuid4().hex})
    Worker(maker, router=router(REPLY, {}), retry_base_seconds=0).run_once()
    assert run_state(owner_db, r.json()["run_id"])[0].status == "succeeded"
    bind_tenant(owner_db, world.tenant_a)
    old = datetime.now(UTC) - timedelta(days=3)
    owner_db.execute(update(Opportunity).where(Opportunity.tenant_id == world.tenant_a)
                     .values(updated_at=old))
    owner_db.commit()
    t = client.get(f"/tenants/{world.tenant_a}/app/home", headers=alice).json()["pick"]
    assert t["fresh"] is False and t["pick"] is not None
    assert t["as_of"][:10] == old.date().isoformat()
    assert t["covered"] == 0 and t["ideas_today"] == 0


def test_no_ideas_means_no_pick(client, world, alice):  # noqa: F811
    t = client.get(f"/tenants/{world.tenant_a}/app/home", headers=alice).json()["pick"]
    assert t["pick"] is None and t["fresh"] is False and t["covered"] == 0


def test_a_blocked_idea_never_beats_an_unblocked_one(owner_db, world, monkeypatch):
    """Track B order: an idea with no price (a blocker) ranks below any idea without one."""
    from jackson_api import reality

    monkeypatch.setattr(reality, "_live", lambda cids: {c: True for c in cids})
    bind_tenant(owner_db, world.tenant_a)
    saved = I.save(owner_db, world.tenant_a, I.validate(
        [idea("courses", "Priced course", 0.2), idea("courses", "Unpriced but likely", 0.95,
                                                     econ=NOPRICE)],
        {VID}, {"courses"})[0], "test")
    owner_db.commit()
    assert len(saved) == 2
    t = picks.today(owner_db, world.tenant_a)
    assert t["pick"]["title"] == "Priced course" and t["pick"]["blockers"] == []
    text = "\n".join(picks.brief_lines(t))
    assert "JACKSON'S TOP PICK TODAY" in text and "Priced course" in text
    assert "1 real sale in 14 days, under $20, no ad spend" in text and VID in text


def test_the_morning_brief_carries_the_pick():
    t = {"pick": None}
    assert "No sourced idea to pick yet" in "\n".join(picks.brief_lines(t))
    text = I.brief_text([], [], [], pick=t)
    assert "JACKSON'S TOP PICK TODAY" in text


def test_home_shows_the_top_pick(client, world, alice, make_token, owner_db):  # noqa: F811
    from test_console_ui import console

    bind_tenant(owner_db, world.tenant_a)
    I.save(owner_db, world.tenant_a, I.validate(REPLY["ideas"], {VID},
                                                {"clips", "courses", "realestate"})[0], "t")
    owner_db.commit()
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#pick46 .pk-t")
        text = page.inner_text("#pick46").lower()
        for words in ("top pick today", "the offer:", "1 real sale in 14 days", "sources:",
                      "every line today: 3 of 11"):
            assert words in text, (words, text)
        page.click("#pick46 .btn44")
        page.wait_for_function("location.hash.startsWith('#ideas/')")
        assert not errors, errors
