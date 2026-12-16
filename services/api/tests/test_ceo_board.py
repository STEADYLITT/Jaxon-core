"""ADR-240: Jackson's CEO board. Ranked pitches with a verdict, the hands registry, one list
of what Jackson needs from Steady, and each business as a live workflow. Read-only."""

from conftest import auth

from jackson_api import ceo_board as B
from jackson_api.models import Opportunity

IDEA = ("Jackson, build an AI influencer: one AI character with its own TikTok account "
        "that sells products in a niche.")


def _idea(owner_db, world, title, p, reason="", step="test it"):
    owner_db.add(Opportunity(
        tenant_id=world.tenant_a, title=title, category="courses", created_by="run",
        dedupe_key=f"idea:courses:{title.lower().replace(' ', '-')}", signals=[],
        summary=f"{title} sells. Second sentence is cut.", score=p * 100 if p else None,
        uncertainty=1 - (p or 0), sources=[{"url": "https://example.org/a", "fact": "x"}],
        scores={"probability": p, "reason": reason, "next_step": step}))


def test_verdicts_are_rules_not_opinions():
    assert B.verdict(72, top=True)[0] == "BEST"
    assert B.verdict(72, top=False)[0] == "GOOD"  # only one BEST on the board
    assert B.verdict(45, top=True)[0] == "GOOD"
    assert B.verdict(12, top=True)[0] == "SKIP"
    assert B.verdict(None, top=True)[0] == "UNSCORED"


def test_ceo_board_pitches_needs_and_workflows(client, world, make_token, owner_db,
                                               monkeypatch):
    for v in ("ANTHROPIC_API_KEY", "FAL_KEY"):
        monkeypatch.delenv(v, raising=False)
    _idea(owner_db, world, "Options basics course", 0.71, "three creators sell out monthly")
    _idea(owner_db, world, "Notary leads from title companies", 0.52)
    _idea(owner_db, world, "Fidget spinner revival", 0.1)
    owner_db.commit()
    h = auth(make_token, world.alice)
    k = client.post(f"/tenants/{world.tenant_a}/app/kits", json={"idea": IDEA},
                    headers=h).json()

    r = client.get(f"/tenants/{world.tenant_a}/app/ceo", headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    calls = {p["title"]: p for p in b["pitches"]}
    best = calls["Options basics course"]
    assert best["verdict"] == "BEST" and best["say"].startswith("Hey Steady, Options basics")
    assert "71%" in best["say"] and "three creators sell out monthly" in best["say"]
    assert "Second sentence" not in best["say"]
    assert calls["Notary leads from title companies"]["verdict"] == "GOOD"
    assert calls["Fidget spinner revival"]["verdict"] == "SKIP"
    assert [p["verdict"] for p in b["pitches"]].count("BEST") == 1
    assert any(p["id"] == k["id"] and p["verdict"] == "IN PROGRESS" for p in b["pitches"])

    # hands: names only, and an unset key reads MOCK
    models = next(x for x in b["hands"] if x["id"] == "models")
    assert models["mode"] == "MOCK" and models["missing"] == ["ANTHROPIC_API_KEY"]
    assert "sk-" not in r.text

    # one deduplicated list of what Jackson still needs
    keys = [n["key"] for n in b["needs"]]
    assert len(keys) == len(set(keys)) and keys
    assert all(n["for"][0]["kit"] == k["id"] for n in b["needs"])
    assert any(n["jackson_checks_it"] for n in b["needs"])

    # the business as a workflow
    w = next(x for x in b["businesses"] if x["id"] == k["id"])
    assert [s["key"] for s in w["stages"]] == list(B.STAGES)
    assert w["stages"][0]["state"] == "done" and w["stages"][2]["state"] == "waiting"
    assert w["posts"] == [] and w["report"] is None
    assert isinstance(b["waiting_on_yes"], int) and "daily_scan" in b

    # Dec 16 Jarvis board: nothing auto-starts; the launch waits for Run it with its words
    la = next(x for x in b["launches"] if x["id"] == k["id"])
    assert la["can_run"] is False and la["waiting_on"] and la["contacts"].startswith("Nobody")
    assert "caps" in la and la["money"]
    assert isinstance(b["agents"], list) and "total" in b["brain"]

    # Command Center on real rows: an empty tenant scores zeros, never made-up numbers
    sc = {x["key"]: x for x in b["score"]}
    assert set(sc) == {"sales", "posts", "emails", "calls", "booked", "leads", "deals"}
    assert all(x["value"] == 0 and x["from"] for x in sc.values())
    assert b["lanes"][0]["key"] == "sellers" and b["lanes"][0]["stages"][0]["label"] == "Leads"
    assert all(s["value"] == 0 for s in b["lanes"][0]["stages"])
    assert set(b["mission"]) == {"yours", "jackson"}
    kn = b["keys"]
    assert "never read" in kn["note"]
    names = {m["name"] for m in kn["missing"]}
    assert "postal_address" in names  # typed once, not a key
    monkeypatch.setenv("BATCHDATA_API_TOKEN", "x" * 20)
    b2 = client.get(f"/tenants/{world.tenant_a}/app/ceo", headers=h).json()
    assert "BATCHDATA_API_TOKEN" not in {m["name"] for m in b2["keys"]["missing"]}
    assert "x" * 20 not in client.get(f"/tenants/{world.tenant_a}/app/ceo", headers=h).text
    assert isinstance(b["dispatch"], list) and isinstance(b["log"], list)

    # viewers read; other tenants can't
    assert client.get(f"/tenants/{world.tenant_a}/app/ceo",
                      headers=auth(make_token, world.carol)).status_code == 200
    assert client.get(f"/tenants/{world.tenant_a}/app/ceo",
                      headers=auth(make_token, world.bob)).status_code in (403, 404)


def test_board_loads_after_the_kit_sweep_has_run(client, world, make_token, monkeypatch):
    """Dec 16: the kit sweep keeps its last check as a string; the board called
    .isoformat() on it and the whole CEO tab answered 500 once the sweep had run."""
    from datetime import UTC, datetime

    from jackson_api import idea_launch as K

    monkeypatch.setitem(K.SWEEP_STATE, "on", True)
    monkeypatch.setitem(K.SWEEP_STATE, "last_check", "2026-12-16T18:00:00+00:00")
    h = auth(make_token, world.alice)
    r = client.get(f"/tenants/{world.tenant_a}/app/ceo", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["sweep"] == {"on": True, "every_min": int(K.SWEEP_SECONDS // 60),
                                 "last_check": "2026-12-16T18:00:00+00:00"}
    assert B._iso(datetime(2026, 12, 16, 18, tzinfo=UTC)) == "2026-12-16T18:00:00+00:00"
    assert B._iso(None) is None

