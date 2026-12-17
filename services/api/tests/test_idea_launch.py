"""ADR-215 Idea to Launch + ADR-216 AI influencer pilot. An idea becomes a Launch Plan and a
Needs List; Steady does each row and taps Done; Jackson checks it read-only; one approval
when every required row is Verified starts a Preview-gated Launch. Keys are never asked
for, stored or shown. Checks that would call a provider are replaced by fakes here."""

import uuid
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import text
from test_console_ui import console

from jackson_api import ai_influencer as AI
from jackson_api import idea_launch as K
from jackson_api.content import review

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "215-idea-to-launch"
IDEA = ("Jackson, build an AI influencer: one AI character with its own TikTok account "
        "that sells products in a niche.")
PERSONA = {"kind": "virtual_influencer", "fictional": True, "disclosure": AI.CHARACTER[
    "disclosure"], "do_not_impersonate": [], "brand_bible": {}}


def u(world, p=""):
    return f"/tenants/{world.tenant_a}/app/kits{p}"


@pytest.fixture
def checks(monkeypatch):
    """Fake read-only checks: each row passes unless its key is in `fail`."""
    state = {"fail": set(), "calls": []}

    def fake(row, kit):
        state["calls"].append(row["key"])
        if row["key"] in state["fail"]:
            return False, f"{row['key']} isn't set in Railway yet"
        return True, "checked (fake)"

    for k in ("connector", "uploadpost_profile", "url"):
        monkeypatch.setitem(K.CHECKS, k, fake)
    return state


# --- ADR-216: the playbook and its guardrails --------------------------------------------

def test_every_seeded_script_passes_the_guardrails():
    for s in AI.SCRIPTS:
        rv = review({"channel": "tiktok", "title": s["title"], "body": s["body"],
                     "hashtags": s["hashtags"], "sponsored": s["sponsored"], "assets": []},
                    PERSONA)
        assert rv["passed"], (s["title"], rv["problems"])
        assert "ai character" in s["body"].lower()
        if s["sponsored"]:
            assert "#ad" in s["body"] and "commission" in s["body"]


@pytest.mark.parametrize("body,sponsored,why", [
    ("I'm Juni, an AI character. This mop is great, link in bio.", True, "affiliate"),
    ("I'm Juni, an AI character. #ad I use this every day.", True, "owns, used"),
    ("I'm Juni, an AI character. I made $500 a week with this.", False, "income"),
    ("I'm Juni, an AI character. Customers love it, 5 stars!", False, "testimonials"),
    ("This mop is great.", False, "AI disclosure"),
])
def test_guardrails_block_what_an_ai_character_must_not_say(body, sponsored, why):
    rv = review({"channel": "tiktok", "body": body, "hashtags": [], "sponsored": sponsored},
                PERSONA)
    assert not rv["passed"]
    assert any(why in p for p in rv["problems"]), rv["problems"]


def test_brand_voice_personas_are_unchanged():
    rv = review({"channel": "tiktok", "body": "I use this every day.", "hashtags": []},
                {**PERSONA, "kind": "brand_voice"})
    assert rv["passed"]


def test_the_plan_is_researched_and_honest():
    p = AI.plan(IDEA)
    assert len(p["niches"]) == 3 and sum(n["picked"] for n in p["niches"]) == 1
    banned = ("finance", "medical", "politic", "crypto", "health")
    assert not any(b in n["name"].lower() for n in p["niches"] for b in banned)
    for n in p["niches"]:
        assert all(url.startswith("https://") for _, url in n["demand"] + n["money"])
    assert len(p["products"]) == 5 and {x["type"] for x in p["products"]} == {
        "digital", "affiliate", "print_on_demand"}
    assert all(x["sources"] and x["math"]["per_sale_usd"] > 0 for x in p["products"])
    cal = p["calendar"]
    assert len(cal) == 30
    for w in range(0, 28, 7):
        assert sum(d["promo"] for d in cal[w:w + 7]) <= 3
    assert "ESTIMATE" in p["cost"]["basis"]
    assert all(r["source"].startswith("https://") for r in p["platform_rules"])
    assert "Preview" in " ".join(p["runs"])


def test_the_needs_list_never_asks_for_a_key_in_the_app():
    rows = AI.needs()
    keys = {r["key"] for r in rows}
    assert {"tiktok-account", "uploadpost-key", "fal-key", "link-in-bio",
            "amazon-associates"} <= keys
    for r in rows:
        assert r["url"].startswith("https://") and r["steps"] and r["why"]
        if r["kind"] == "key":
            assert r["railway"] and r["value_label"] is None  # the value goes to Railway
        if r["value_label"]:
            assert "key" not in r["value_label"].lower() or "not a key" in r["goes_to"]
    assert {r["key"] for r in rows if not r["required"]} >= {"elevenlabs", "amazon-associates"}


# --- ADR-215: the loop -------------------------------------------------------------------

def test_idea_to_plan_to_verified_to_one_approval(client, world, make_token, checks,
                                                  owner_db):
    h = auth(make_token, world.alice)
    r = client.post(u(world), json={"idea": IDEA}, headers=h)
    assert r.status_code == 201, r.text
    k = r.json()
    assert k["playbook"] == "ai_influencer" and k["status"] == "needs"
    assert k["progress"]["verified"] == 0
    for row in k["needs"]:
        assert all(set(v) == {"name", "set"} for v in row["railway"])  # names only
    kid = k["id"]

    card = k["approval"]  # ADR-219: one standing approval, given up front
    assert card["policy"]["ai_label"] and card["policy"]["no_income_claims"]
    assert card["starts"] == "when you tap Run it after setup is green" and card["optional_open"]
    assert "Preview" in card["posting"]
    wz = k["wizard"]  # ADR-218: one step at a time
    assert wz["label"] == f"Setup 1 of {wz['total']}" and 1 <= wz["total"] <= K.MAX_SETUP
    r = client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3,
                                                       "monthly_cap_usd": 75}, headers=h)
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "setup" and k["standing"] and k["approval"] is None
    assert k["job"]["state"] == "queued" and k["job"]["label"] == "Queued"  # ADR-217

    # a failed check says why in plain words
    checks["fail"].add("fal-key")
    r = client.post(u(world, f"/{kid}/needs/fal-key/done"), json={}, headers=h)
    row = next(x for x in r.json()["needs"] if x["key"] == "fal-key")
    assert row["status"] == "failed" and "Railway" in row["last_check"]["message"]
    checks["fail"].clear()
    r = client.post(u(world, f"/{kid}/needs/fal-key/recheck"), headers=h)
    assert next(x for x in r.json()["needs"] if x["key"] == "fal-key")["status"] == "verified"

    # a key typed into a value box is refused and never stored
    r = client.post(u(world, f"/{kid}/needs/link-in-bio/done"),
                    json={"value": "sk-ant-api03-" + "x" * 40}, headers=h)
    assert r.status_code == 422 and "Railway" in r.text
    assert "sk-ant" not in client.get(u(world, f"/{kid}"), headers=h).text

    for row in k["needs"]:
        if row["required"] and row["key"] != "fal-key":
            body = {"value": "https://juni.example.org"} if row["value_label"] else {}
            r = client.post(u(world, f"/{kid}/needs/{row['key']}/done"), json=body,
                            headers=h)
            assert r.status_code == 200, r.text
    k = r.json()  # Dec 16: a green setup waits for his Run it tap; nothing starts itself
    assert k["status"] == "setup" and not k.get("launch_id") and not k.get("building")
    assert k["wizard"]["complete"] and k["wizard"]["message"] == K.READY_TO_RUN
    run = f"/tenants/{world.tenant_a}/app/ceo/kits/{kid}/run"
    r = client.post(run, headers=auth(make_token, world.carol))  # a viewer cannot run it
    assert r.status_code == 403
    r = client.post(run, headers=h)
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "running" and k["launch_id"]
    assert client.post(run, headers=h).status_code == 409  # already running
    assert k["wizard"]["complete"] and k["wizard"]["message"] == K.BUILDING
    assert k["building"] == K.BUILDING and k["loop_run_id"]
    loop = owner_db.execute(text("select kind, status, input from tasks where run_id = :r"),
                            {"r": k["loop_run_id"]}).one()
    assert loop.kind == "content_generate" and loop.status == "queued"
    assert loop.input["count"] == 7 and loop.input["channel"] == "tiktok"
    la = owner_db.execute(text("select status, total_budget_cents, daily_cap_cents, channels "
                               "from launches where id = :i"), {"i": k["launch_id"]}).one()
    assert la.status == "active" and la.total_budget_cents == 7500 and la.daily_cap_cents == 300
    assert not (la.channels or {}).get("social_accounts")  # nothing auto-posts
    items = owner_db.execute(text("select status, sponsored from content_items where "
                                  "launch_id = :i"), {"i": k["launch_id"]}).all()
    assert len(items) == len(AI.SCRIPTS)
    assert {i.status for i in items} == {"in_review"}  # waiting for Preview, none posted
    p = owner_db.execute(text("select kind, fictional, disclosure from personas where "
                              "name = :n and tenant_id = :t"),
                         {"n": AI.CHARACTER["name"], "t": world.tenant_a}).one()
    assert p.kind == "virtual_influencer" and p.fictional
    assert k["report"]["spend_usd"] == 0 and k["report"]["posts"]["published"] == 0

    acts = client.get(u(world, f"/{kid}/activity"), headers=h).json()["activity"]
    whats = {a["what"] for a in acts}
    assert {"created", "need_done", "need_verified", "need_failed", "approved",
            "started"} <= whats
    r = client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3,
                                                       "monthly_cap_usd": 75}, headers=h)
    assert r.status_code == 422  # already approved

    lines = K.brief_lines(owner_db, world.tenant_a)
    assert any("running day" in x and "Preview" in x for x in lines)
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    assert any(x["id"] == kid and x["status"] == "running" for x in home["kits"])


def test_a_general_idea_gets_an_honest_research_first_plan(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(u(world), json={"idea": "Sell printable wedding planners as a digital "
                                            "product"}, headers=h)
    assert r.status_code == 201, r.text
    k = r.json()
    assert k["playbook"] == "general" and "research" in k["plan"]["note"]
    assert k["plan"]["steps"][0]["kind"] == "research"
    assert k["needs"] and all(n["kind"] == "key" for n in k["needs"])


def test_ideas_and_values_that_look_like_keys_are_refused(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(u(world), json={"idea": "my key is sk-ant-api03-" + "a" * 40}, headers=h)
    assert r.status_code == 422 and "Railway" in r.text
    assert client.post(u(world), json={"idea": "short"}, headers=h).status_code == 422


def test_viewers_read_only_and_amazon_id_format(client, world, make_token, checks):
    h = auth(make_token, world.alice)
    kid = client.post(u(world), json={"idea": IDEA}, headers=h).json()["id"]
    v = auth(make_token, world.carol)
    assert client.get(u(world, f"/{kid}"), headers=v).status_code == 200
    assert client.post(u(world), json={"idea": IDEA}, headers=v).status_code == 403
    assert client.post(u(world, f"/{kid}/needs/fal-key/done"), json={},
                       headers=v).status_code == 403
    r = client.post(u(world, f"/{kid}/needs/amazon-associates/done"),
                    json={"value": "not an id"}, headers=h)
    row = next(x for x in r.json()["needs"] if x["key"] == "amazon-associates")
    assert row["status"] == "failed" and "tracking ID" in row["last_check"]["message"]
    r = client.post(u(world, f"/{kid}/needs/amazon-associates/done"),
                    json={"value": "junisweep-20"}, headers=h)
    row = next(x for x in r.json()["needs"] if x["key"] == "amazon-associates")
    assert row["status"] == "verified" and "Format only" in row["last_check"]["message"]
    r = client.post(u(world, f"/{kid}/needs/amazon-associates/undo"), headers=h)
    assert next(x for x in r.json()["needs"]
                if x["key"] == "amazon-associates")["status"] == "not_started"
    assert client.get(u(world, "/00000000-0000-0000-0000-000000000000"),
                      headers=h).status_code == 404


def test_real_checks_say_what_is_missing_without_calling_anyone(monkeypatch):
    for v in ("FAL_KEY", "UPLOADPOST_API_KEY", "UPLOADPOST_USER"):
        monkeypatch.delenv(v, raising=False)
    ok, msg = K._check_connector({"check": {"connector": "video"}}, {})
    assert not ok and "FAL_KEY" in msg and "Railway" in msg
    ok, msg = K._check_uploadpost_profile({"check": {"platform": "tiktok"}}, {})
    assert not ok and "UPLOADPOST_API_KEY" in msg
    ok, msg = K._check_url({"value": "http://x"}, {})
    assert not ok and "https://" in msg
    ok, _ = K._check_connector({"check": {"connector": "sms"}}, {})
    assert not ok  # never a check that could send


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_console_idea_to_launch(client, world, make_token, checks, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page,
                                                                                   errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#lk215 .lk-idea")
        page.fill("#lk215 .lk-idea", IDEA)
        page.click("#lk215 .lk-build")
        page.wait_for_selector("#lk215 .lk-need")
        body = page.inner_text("#lk215")
        assert "Juni Sweep" in body and "APPROVE ONCE" in body and "ESTIMATE" in body
        # ADR-218: one step at a time, never the whole list
        assert page.locator("#lk215 .lk-step").count() == 1
        first = page.get_attribute("#lk215 .lk-step", "data-key")
        total = sum(r["required"] for r in K._cap(AI.needs()))
        assert page.inner_text("#lk215 .lk-step-n").strip().lower() == f"setup 1 of {total}"
        # ADR-219: approve once, up front; the job chip shows it ran (ADR-217)
        page.click("#lk215 .lk-go")
        page.wait_for_selector("#jobs217 .job")
        assert "Queued" in page.inner_text("#jobs217") or "Done" in page.inner_text("#jobs217")
        page.wait_for_selector("#lk215 .lk-standing")
        page.click("#lk215 .lk-step .lk-done")
        page.wait_for_selector(f"#lk215 .lk-step:not([data-key='{first}'])")
        assert page.inner_text("#lk215 .lk-step-n").strip().lower() == f"setup 2 of {total}"
        for _ in range(total - 1):
            page.wait_for_selector("#lk215 .lk-step .lk-done")
            if page.locator("#lk215 .lk-step .lk-val").count():
                page.fill("#lk215 .lk-step .lk-val", "https://juni.example.org")
            key = page.get_attribute("#lk215 .lk-step", "data-key")
            page.click("#lk215 .lk-step .lk-done")
            page.wait_for_selector(f"#lk215 .lk-building, #lk215 .lk-step:not([data-key='{key}'])")
        page.wait_for_selector("#lk215 .lk-building")
        # ADR-240: setup done means ready, not started; it waits for Run it on the CEO board
        assert K.READY_TO_RUN in page.inner_text("#lk215 .lk-building")
        assert page.is_visible("#lk215 a.lk-run[href='#ceo']")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        OUT.mkdir(parents=True, exist_ok=True)
        page.locator("#lk215").screenshot(path=str(OUT / f"{where}.png"))
        assert not errors, errors


def test_banned_topics_only_for_characters_that_list_them():
    body = "I'm Juni, an AI character. Quick crypto tip for your cleaning budget."
    rv = review({"channel": "tiktok", "body": body, "hashtags": []},
                {**PERSONA, "brand_bible": {"banned_topics": True}})
    assert any("off-limits topic" in p for p in rv["problems"]), rv["problems"]
    assert review({"channel": "tiktok", "body": body, "hashtags": []}, PERSONA)["passed"]


# --- ADR-240: Jackson checks connected hands himself ------------------------------------

@pytest.fixture
def app_maker(database):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    eng = create_engine(database["app_url"])
    yield sessionmaker(bind=eng, expire_on_commit=False)
    eng.dispose()


def test_sweep_checks_connected_hands_but_waits_for_run_it(client, world, make_token,
                                                            checks, owner_db, app_maker,
                                                            monkeypatch):
    """The Dec 11 stall: a standing approval, keys already in Railway, nobody tapped Done.
    The kit sweep checks those rows read-only; the launch waits for his Run it tap."""
    def sweep():
        return K.sweep(app_maker, only=[world.tenant_a])

    h = auth(make_token, world.alice)
    k = client.post(u(world), json={"idea": IDEA}, headers=h).json()
    kid = k["id"]
    r = client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3,
                                                       "monthly_cap_usd": 75}, headers=h)
    assert r.json()["status"] == "setup"
    raw = K.load(owner_db, world.tenant_a, kid)
    auto = [x for x in raw["needs"] if x["required"] and K._auto_vars(x)]
    manual = [x for x in raw["needs"] if x["required"] and not K._auto_vars(x)]
    assert auto, "the influencer kit has connector rows Jackson can check"
    for row in manual:  # Steady's own steps (a link, an account) still need his Done
        body = {"value": "https://juni.example.org"} if row["value_label"] else {}
        assert client.post(u(world, f"/{kid}/needs/{row['key']}/done"), json=body,
                           headers=h).status_code == 200
    for row in auto:
        for name in K._auto_vars(row):
            monkeypatch.setenv(name, "set-in-railway-0000")
    # a row whose check fails and that Steady never touched stays "not started"
    checks["fail"].add(auto[0]["key"])
    sweep()
    owner_db.expire_all()
    kit = K.load(owner_db, world.tenant_a, kid)
    first = next(x for x in kit["needs"] if x["key"] == auto[0]["key"])
    assert first["status"] == "not_started" and first["last_check"]["auto"]
    assert kit["status"] == "setup" and not kit.get("launch_id")
    # the next sweep inside the retry window does not hammer the provider
    calls = len(checks["calls"])
    sweep()
    assert len(checks["calls"]) == calls

    checks["fail"].clear()
    first["last_check"]["at"] = "2026-01-01T00:00:00+00:00"  # past the retry window
    K._write(owner_db, world.tenant_a, None, kit)
    owner_db.commit()
    out = sweep()
    assert out and out[0]["kit"] == kid and out[0]["started"] is False and out[0]["ready"]
    owner_db.expire_all()
    kit = K.load(owner_db, world.tenant_a, kid)
    assert kit["status"] == "setup" and not kit.get("launch_id")  # nothing starts itself
    r = client.post(f"/tenants/{world.tenant_a}/app/ceo/kits/{kid}/run", headers=h)
    assert r.status_code == 200, r.text
    owner_db.expire_all()
    kit = K.load(owner_db, world.tenant_a, kid)
    assert kit["status"] == "running" and kit["launch_id"] and kit["building"] == K.BUILDING
    assert all(x["status"] == "verified" and x.get("auto") for x in kit["needs"]
               if x["key"] in {a["key"] for a in auto})
    acts = client.get(u(world, f"/{kid}/activity"), headers=h).json()["activity"]
    assert any(a["what"] == "need_verified" and a["data"].get("auto") for a in acts)
    assert any(a["what"] == "started" for a in acts)


def test_auto_check_skips_rows_whose_keys_are_missing(checks, monkeypatch):
    row = K.connector_need("video")
    for n in row["railway"]:
        monkeypatch.delenv(n, raising=False)
    kit = {"needs": [row]}
    assert K.auto_check(kit) == [] and checks["calls"] == []
    assert row["status"] == "not_started" and row["last_check"] is None


def test_run_it_refuses_a_kit_that_is_not_ready(client, world, make_token, checks):
    h = auth(make_token, world.alice)
    kid = client.post(u(world), json={"idea": IDEA}, headers=h).json()["id"]
    run = f"/tenants/{world.tenant_a}/app/ceo/kits/{kid}/run"
    r = client.post(run, headers=h)  # no standing approval yet
    assert r.status_code == 409 and "approve" in r.text
    client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3, "monthly_cap_usd": 75},
                headers=h)
    r = client.post(run, headers=h)  # setup not green yet
    assert r.status_code == 409 and "still waiting on" in r.text
    r = client.post(f"/tenants/{world.tenant_a}/app/ceo/kits/{uuid.uuid4()}/run", headers=h)
    assert r.status_code == 404
