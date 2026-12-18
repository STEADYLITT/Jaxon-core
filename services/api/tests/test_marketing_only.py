"""ADR-258: Jackson is a marketing agency only (Steady, Dec 18). The ideas engine, venture
runs and the six non-Marketing legs are parked behind JACKSON_MODE (not deleted); an offer
goes in and the Marketing team drafts research, ads, an email, a landing page and content
into Preview. Nothing posts, sends or spends. Veo is capped at 2 videos and $15 a day."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from conftest import auth
from sqlalchemy import select
from test_marketing import sv
from test_n8n import KEY, post

from jackson_api import mode
from jackson_api import n8n_bridge as B
from jackson_api import offer_pipeline as op
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import ContentItem, MemoryRecord


@pytest.fixture()
def marketing(monkeypatch):
    monkeypatch.delenv("JACKSON_MODE", raising=False)


def t(world, p):
    return f"/tenants/{world.tenant_a}{p}"


def test_the_mode_flag_parks_and_brings_back(monkeypatch):
    monkeypatch.delenv("JACKSON_MODE", raising=False)
    assert mode.marketing_only() and mode.parked_leg("sales")
    assert not mode.parked_leg("marketing")
    assert mode.parked_kind("venture_step") and not mode.parked_kind("content_video")
    monkeypatch.setenv("JACKSON_MODE", "full")
    assert not mode.marketing_only() and not mode.parked_leg("sales")
    assert not mode.parked_kind("venture_step")


def test_parked_jobs_end_without_doing_anything():
    from jackson_api.worker import _parked

    out = _parked(None)
    assert out.output["parked"] is True and "marketing-only" in out.output["summary"]


def test_ideas_and_ventures_refuse_with_parked(client, world, make_token, marketing):
    h = auth(make_token, world.alice)
    r = client.post(t(world, f"/app/ceo/kits/{uuid.uuid4()}/run"), headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "parked"
    r = client.post(t(world, f"/app/ideas/{uuid.uuid4()}/execute"), json={}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "parked"


def test_a_parked_leg_can_go_off_but_not_on(client, world, make_token, marketing):
    h = auth(make_token, world.alice)
    r = client.post(t(world, "/app/sales/leg/switch/lead"), json={"on": True}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "parked"
    r = client.post(t(world, "/app/sales/leg/switch/lead"), json={"on": False}, headers=h)
    assert r.status_code != 409


def test_n8n_runs_of_parked_legs_do_nothing(client, world, marketing, monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)
    r = post(client, world, {"type": "sales.run", "data": {}})
    assert r.status_code == 200 and "parked" in str(r.json())


def test_the_web_shows_only_marketing(client, world, make_token, marketing):
    d = client.get(t(world, "/app/galaxy"), headers=auth(make_token, world.alice)).json()
    assert d["mode"] == "marketing"
    assert [leg["key"] for leg in d["legs"]] == ["marketing"]
    assert d["jackson"]["role"] == "Marketing agency"
    names = [s["name"] for s in d["legs"][0]["subs"]]
    assert names[0] == "Research" and "Content" in names


def test_an_offer_goes_in_and_every_piece_is_a_draft(client, world, make_token, owner_db,
                                                     marketing):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    body = {"name": "Steady University options class", "price": "$497",
            "link": "https://steadylitt.com/university", "audience": "new options traders",
            "what": "graded quizzes, replay, certificates", "trading": True}
    r = client.post(t(world, "/app/marketing/offers"), json=body, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["drafted"] == len(op.PIECES) == 9
    oid = d["offer"]["id"]
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"Offer {oid} %"))).all()
    assert len(rows) == 9
    assert {i.status for i in rows} == {"in_review"}  # nothing approved, posted or sent
    assert all(DISCLAIMER in i.body for i in rows if i.kind == "post")
    nodes = {n["key"]: n for n in d["pipeline"]["nodes"]}
    assert nodes["research"]["state"] == "done"
    for k in ("ads", "email", "page", "create"):
        assert nodes[k]["state"] == "waiting on you" and nodes[k]["link"]
    assert nodes["publish"]["state"] == "queued" and nodes["results"]["state"] == "queued"
    assert nodes["create"]["veo"]["left"] == 2
    # Running it again fills only what's missing.
    r = client.post(t(world, f"/app/marketing/offers/{oid}/run"), headers=h)
    assert r.status_code == 200 and r.json()["drafted"] == 0
    listed = client.get(t(world, "/app/marketing/offers"), headers=h).json()
    assert [o["id"] for o in listed["offers"]] == [oid]
    assert listed["mode"]["mode"] == "marketing"


def test_offers_need_the_owner_and_an_https_link(client, world, make_token, marketing):
    r = client.post(t(world, "/app/marketing/offers"), json={"name": "x"},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(t(world, "/app/marketing/offers"),
                    json={"name": "x", "link": "http://plain.example.com"},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422


def _made(owner_db, world, day, seconds):
    owner_db.add(MemoryRecord(tenant_id=world.tenant_a, kind="tool_result",
                              epistemic="fact", key=f"{op.VEO_SPENT}{day}", impact="low",
                              source_type="run",
                              content=json.dumps({"seconds": seconds,
                                                  "usd": op.veo_usd(seconds)})))
    owner_db.commit()


def test_veo_stops_at_whichever_cap_hits_first(owner_db, world):
    now = datetime(2026, 12, 18, 15, tzinfo=UTC)
    b = op.veo_budget(owner_db, world.tenant_a, now)
    assert b["clip_usd"] == 3.2 and b["left"] == 2 and b["max_usd_per_day"] == 15.0
    assert b["prices"] == {"8s": 3.2, "15s": 6.0, "20s": 8.0}
    assert b["source"]["url"].startswith("https://ai.google.dev/")
    assert op.veo_check(owner_db, world.tenant_a, 21, now)["ok"] is False
    assert op.veo_check(owner_db, world.tenant_a, 20, now)["ok"] is True
    _made(owner_db, world, b["day"], 20)  # $8.00 of the $15
    c = op.veo_check(owner_db, world.tenant_a, 20, now)
    assert c["ok"] is False and "$8.00" in c["reason"]  # 8 + 8 = $16: over the $15 cap
    assert op.veo_check(owner_db, world.tenant_a, 15, now)["ok"] is True  # 8 + 6 = $14
    assert op.veo_budget(owner_db, world.tenant_a, now)["longest_seconds_now"] == 17
    _made(owner_db, world, b["day"], 8)
    b = op.veo_budget(owner_db, world.tenant_a, now)
    assert b["made"] == 2 and b["left"] == 0 and b["spent_usd"] == 11.2
    c = op.veo_check(owner_db, world.tenant_a, 8, now)
    assert c["ok"] is False and "2 videos" in c["reason"]  # the count cap hits first
