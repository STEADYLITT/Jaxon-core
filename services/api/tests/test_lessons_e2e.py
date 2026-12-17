"""ADR-242: one opportunity end to end, and the memory it leaves behind.

An idea Jackson sourced (with evidence) -> Steady's launch kit -> one standing approval ->
setup checked -> his Run it tap -> a live launch -> the zero-sales kill rule ends it -> the
lesson sweep writes what happened with the real numbers -> the next plan for a similar idea
recalls that lesson first, in different words. Provider checks are fakes (no keys, no
spend); everything else is the production code path on real Postgres.
"""

import uuid
from datetime import timedelta

import pytest
from conftest import auth
from sqlalchemy import select, text
from test_idea_launch import IDEA, app_maker, checks  # noqa: F401

from jackson_api import launches as L
from jackson_api import lessons
from jackson_api.db import bind_tenant
from jackson_api.memory import meaning_terms, recall, write_memory
from jackson_api.models import Launch, MemoryRecord
from jackson_api.opportunities import upsert

SIGNALS = [
    {"type": "search_interest", "value": 72, "source_url": "https://trends.example.org/ai-chars",
     "note": "AI character accounts, last 90 days"},
    {"type": "trend_growth", "value": 0.4, "source_url": "https://trends.example.org/ai-chars"},
]


def u(world, p=""):
    # workspace B: the kit tests in A expect exactly one AI character there
    return f"/tenants/{world.tenant_b}/app/kits{p}"


def _lessons(owner_db, tenant):
    owner_db.expire_all()
    return owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant, MemoryRecord.kind == "lesson",
        MemoryRecord.key.like("lesson:auto:%"))).all()


def test_one_opportunity_end_to_end_leaves_a_lesson_the_next_plan_recalls(
        client, world, make_token, checks, owner_db, app_maker):  # noqa: F811
    t = world.tenant_b
    h = auth(make_token, world.bob)

    # 1. an idea Jackson found, with its evidence
    opp, created = upsert(owner_db, tenant_id=t, title=f"AI influencer {uuid.uuid4().hex[:6]}",
                          signals=SIGNALS, summary=IDEA, category="ai_influencer",
                          created_by="jackson", source_ref="opportunity-scan")
    owner_db.commit()
    assert created and opp.score > 0 and len(opp.signals) == 2

    # 2. Steady opens it: plan + needs list, then one standing approval
    r = client.post(u(world, f"/from-idea/{opp.id}"), headers=h)
    assert r.status_code == 201, r.text
    kid = r.json()["id"]
    assert r.json()["playbook"] == "ai_influencer"
    r = client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3,
                                                       "monthly_cap_usd": 75}, headers=h)
    assert r.status_code == 200, r.text

    # 3. setup turns green (fake read-only checks), then his Run it tap starts it
    for row in r.json()["needs"]:
        if row["required"]:
            body = {"value": "https://juni.example.org"} if row["value_label"] else {}
            assert client.post(u(world, f"/{kid}/needs/{row['key']}/done"), json=body,
                               headers=h).status_code == 200
    r = client.post(f"/tenants/{t}/app/ceo/kits/{kid}/run", headers=h)
    assert r.status_code == 200, r.text
    lid = uuid.UUID(r.json()["launch_id"])

    # nothing has ended yet: no lesson
    assert lessons.sweep(app_maker, only=[t]) == 0

    # 4. thirty-one days, zero sales: the kill rule ends it
    owner_db.execute(text("update launches set starts_at = now() - interval '31 days', "
                          "ends_at = now() + interval '5 days' where id = :i"), {"i": lid})
    owner_db.commit()
    la = owner_db.get(Launch, lid)
    owner_db.refresh(la)
    assert L.check_health(owner_db, la) == "killed"
    owner_db.commit()

    # 5. the sweep writes one lesson with the real numbers, once
    assert lessons.sweep(app_maker, only=[t]) == 1
    assert lessons.sweep(app_maker, only=[t]) == 0  # idempotent
    [les] = _lessons(owner_db, t)
    assert "kill rule" in les.content and "no sales after 30 days" in les.content
    assert "0 sales" in les.content and "$0.00 in revenue" in les.content
    assert les.source_type == "run" and les.epistemic == "fact"
    assert les.created_by_agent == lessons.AGENT and les.source_detail["action"] == "launch.killed"

    # 6. the next plan, asked in other words, recalls it first
    with app_maker() as db:
        bind_tenant(db, t)
        write_memory(db, tenant_id=t, kind="tool_result", epistemic="fact",
                     content="Upload-Post reported 3 scheduled posts for a character account",
                     source_type="tool")
        db.commit()
        bind_tenant(db, t)  # the scope ends with each transaction
        hits = recall(db, t, "Should we try another creator persona on short videos?")
    assert hits and hits[0].id == les.id, [(h.kind, h.content[:90]) for h in hits]
    hits = client.get(f"/tenants/{t}/memory", params={"q": "tiktok character"},
                      headers=h).json()
    assert les.content in [x["content"] for x in hits]


def test_passing_on_an_idea_becomes_a_lesson_in_steadys_words(client, world, make_token,
                                                               owner_db, app_maker):  # noqa: F811
    t = world.tenant_b
    h = auth(make_token, world.bob)
    opp, _ = upsert(owner_db, tenant_id=t, title=f"Dropship phone grips {uuid.uuid4().hex[:6]}",
                    signals=SIGNALS[:1], category="ecommerce", created_by="jackson")
    owner_db.commit()
    r = client.post(f"/tenants/{t}/opportunities/{opp.id}/status",
                    json={"status": "rejected", "note": "margins too thin, shipping is slow"},
                    headers=h)
    assert r.status_code == 200, r.text
    # a status change that isn't a pass teaches nothing
    other, _ = upsert(owner_db, tenant_id=t, title=f"Car trash can {uuid.uuid4().hex[:6]}",
                      signals=[], created_by="jackson")
    owner_db.commit()
    client.post(f"/tenants/{t}/opportunities/{other.id}/status",
                json={"status": "researching"}, headers=h)

    assert lessons.sweep(app_maker, only=[t]) == 1
    [les] = [x for x in _lessons(owner_db, t) if str(opp.id) in x.source_detail["entity_id"]]
    assert "Steady passed on" in les.content and "margins too thin" in les.content
    assert les.source_type == "owner" and les.created_by_user is not None
    with app_maker() as db:
        bind_tenant(db, t)
        assert recall(db, t, "phone grip store")[0].id == les.id


@pytest.mark.parametrize("q,want", [
    ("find me a seller", {"seller", "owner", "homeowner", "lead"}),
    ("What should Jackson do?", set()),
    ("BIDYARD's auction!", {"bidyard", "auction", "deal", "sheriff"}),
])
def test_meaning_terms_expand_business_words_and_drop_filler(q, want):
    got = set(meaning_terms(q))
    assert want <= got
    assert not ({"what", "should", "jackson", "do"} & got)
    assert all(x.isalnum() and x.islower() for x in got)


def test_recall_falls_back_to_plain_text_for_names(world, app_maker):  # noqa: F811
    t = world.tenant_a
    tag = f"zq{uuid.uuid4().hex[:6]}"
    with app_maker() as db:
        bind_tenant(db, t)
        m = write_memory(db, tenant_id=t, kind="business_fact", epistemic="fact",
                         content=f"PropStream export {tag}xyz holds 412 absentee owners",
                         source_type="owner")
        db.commit()
        bind_tenant(db, t)
        assert [x.id for x in recall(db, t, tag)] == [m.id]


def test_relevance_beats_the_kind_boost(world, app_maker):  # noqa: F811
    t = world.tenant_a
    tag = uuid.uuid4().hex[:8]
    with app_maker() as db:
        bind_tenant(db, t)
        good = write_memory(db, tenant_id=t, kind="tool_result", epistemic="fact",
                            content=f"{tag} kitchen gadget sold 40 units on Shopify in a week",
                            source_type="tool")
        write_memory(db, tenant_id=t, kind="lesson", epistemic="inference",
                     content=f"{tag} weekly review ran late", source_type="owner")
        db.commit()
        bind_tenant(db, t)
        assert recall(db, t, f"{tag} kitchen gadget Shopify units")[0].id == good.id


def test_old_launch_events_are_not_reread_forever(world, owner_db, app_maker):  # noqa: F811
    t = world.tenant_a
    with app_maker() as db:
        bind_tenant(db, t)
        before = len(lessons.write_lessons(db, t, now=L.now() + timedelta(
            days=lessons.LOOKBACK_DAYS + 400)))
    assert before == 0
