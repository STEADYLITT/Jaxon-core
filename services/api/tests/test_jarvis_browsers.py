"""ADR-265: Jackson's browsers on Steady's computer, from the server's side. No browser opens
here; the helper's own tests (services/helper) drive real windows."""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select, text, update
from sqlalchemy.exc import ProgrammingError
from test_console_ui import EXE
from test_jarvis_page import jarvis, say

from jackson_api import jarvis_browsers as W
from jackson_api import routes_jarvis
from jackson_api.jarvis_words import WORK_PLACES, understand
from jackson_api.models import AuditEvent, JarvisBrowsers, JarvisDevice
from jackson_api.models_ai.base import ModelResponse

SCREENS = [{"x": 0, "y": -1080, "w": 1920, "h": 1080}, {"x": 0, "y": 0, "w": 1920, "h": 1080},
           {"x": 1920, "y": 0, "w": 1920, "h": 1080}]


@pytest.fixture()
def pc(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    base = f"/tenants/{world.tenant_a}/jarvis/browsers"

    class Pc:
        headers, key = h, None

        def see(self):
            return client.get(base, headers=h).json()

        def post(self, path="", want=200, **body):
            r = client.post(base + path, headers=h, json=body)
            assert r.status_code == want, r.text
            return r.json()

        def link(self):
            code = self.post("/link", 201)["code"]
            r = client.post("/helper/pair", json={"code": code, "name": "DESK"})
            assert r.status_code == 200, r.text
            self.key = r.json()["key"]
            return code

        def call(self, path, want=200, key=None, **body):
            r = client.post(f"/helper/{path}", json=body,
                            headers={"Authorization": f"Bearer {key or self.key}"})
            assert r.status_code == want, r.text
            return r.json()

        def sync(self, state=None, want=200, **kw):
            return self.call("sync", want, version="0.1.0", screens=SCREENS, tv=0,
                             can_record=kw.pop("can_record", True), state=state or {}, **kw)

        def ready(self):
            self.link()
            self.sync()
            return self.post(sites=["safe.test"], windows=[
                {"n": 1, "name": "Numbers", "url": "safe.test/sales"},
                {"n": 3, "url": "https://safe.test/", "goal": "Read this week's posts"}])

        def say(self, words):
            r = client.post(f"/tenants/{world.tenant_a}/jarvis/say", headers=h,
                            json={"text": words})
            assert r.status_code == 200, r.text
            return r.json()

        def set(self, model, **kw):
            owner_db.execute(update(model).where(model.tenant_id == world.tenant_a).values(**kw))
            owner_db.commit()
    return Pc()


@pytest.mark.parametrize("words, kind, on", [
    ("go", "go", None), ("Okay Jarvis, go", "go", None), ("go without recording", "go", False),
    ("start the browsers and record", "go", True), ("fire up the four browsers", "go", None),
    ("stop the browsers", "halt", None), ("stop recording", "halt", None), ("cut", "halt", None),
    ("show me the browsers", "browsers", None), ("stop", "hush", None),
    ("go to builds", "open", None), ("go ahead", "start", None), ("go home", "back", None)])
def test_what_the_words_mean(words, kind, on):
    m = understand(words, WORK_PLACES)
    assert (m.kind, m.on) == (kind, on)


def test_linking_a_computer(client, world, make_token, pc, owner_db):
    code = pc.link()
    assert client.post("/helper/pair", json={"code": code}).status_code == 401  # once
    d = owner_db.scalar(select(JarvisDevice))
    secret = pc.key.split("-")[1]
    assert d.key_hash == hashlib.sha256(secret.encode()).hexdigest() and d.code_hash is None
    assert pc.sync()["show"] is None and pc.see()["computer"]["online"]
    other = f"{world.tenant_b.hex}-{secret}"
    pc.call("sync", 401, key=other)
    pc.call("sync", 401, key=pc.key[:-1] + ("0" if pc.key[-1] != "0" else "1"))
    old = pc.key
    pc.link()  # a new computer cuts the old one off
    pc.call("sync", 401, key=old)
    pc.sync()
    pc.post("/unlink")
    pc.sync(want=401)
    assert not pc.see()["computer"]["linked"]


def test_an_old_code_is_dead(client, pc):
    code = pc.post("/link", 201)["code"]
    pc.set(JarvisDevice, code_until=datetime.now(UTC) - timedelta(seconds=1))
    assert client.post("/helper/pair", json={"code": code}).status_code == 401


def test_only_the_owner(client, world, make_token, pc):
    for who in (world.bob,):
        h = auth(make_token, who)
        base = f"/tenants/{world.tenant_a}/jarvis/browsers"
        assert client.get(base, headers=h).status_code == 403
        assert client.post(f"{base}/move", headers=h, json={"action": "go"}).status_code == 403


def test_only_safe_sites_and_known_steps(pc):
    pc.ready()
    for bad in ("https://other.test/", "http://safe.test/", "https://safe.test@evil.test/",
                "https://notsafe.test/"):
        r = pc.post(want=422, windows=[{"n": 2, "url": bad}])
        assert "safe on camera" in r["detail"]
    pc.post(want=422, windows=[{"n": 2, "steps": [{"do": "eval", "text": "x"}]}])
    pc.post(want=422, windows=[{"n": 2, "steps": [{"do": "scroll"}]}])
    pc.post(want=422, sites=["not a site"])
    assert "isn't on the safe" in pc.post(want=422, sites=["whop.test"])["detail"]
    v = pc.post(sites=["https://www.Safe.test/x", "whop.test"], windows=[
        {"n": 2, "name": "Steps", "steps": [{"do": "open", "text": "https://app.whop.test/a"},
                                            {"do": "scroll", "by": 99}]}])
    assert v["sites"] == ["safe.test", "whop.test"] and v["windows"][1]["own"]
    v = pc.post(windows=[{"n": 2}, {"n": 1}])  # saved steps stay; an emptied window goes
    assert [w["state"] for w in v["windows"]] == ["empty", "ready", "ready", "empty"]


def test_go_and_stop_by_voice(pc):
    assert "No computer" in pc.say("go")["answer"]
    pc.ready()
    r = pc.say("go")
    assert r["answer"] == "Opening 2 browsers, with recording on." and r["move"]["film"]
    want = pc.sync()
    assert want["record"] and [w["n"] for w in want["windows"]] == [1, 3]
    assert want["windows"][0]["steps"][0] == {"do": "open", "text": "https://safe.test/sales",
                                              "rest": 4.0}
    assert want["windows"][1]["steps"][1] == {"do": "look", "text": "Read this week's posts"}
    pc.sync({"show": want["show"], "recording": True, "note": "", "files": [], "windows": [
        {"n": 1, "name": "Numbers", "doing": "Reading", "site": "https://safe.test/sales",
         "state": "working"}]})
    v = pc.see()
    assert v["recording"] and v["windows"][0]["site"] == "safe.test"
    pc.post(want=409, record=False)
    pc.post("/signin", 409, n=1, url="https://safe.test/login")
    assert pc.say("stop the browsers")["answer"] == "Closing the browsers and saving the " \
                                                    "recordings."
    assert pc.sync()["show"] is None
    assert pc.say("go without recording")["move"]["film"] is False


def test_go_needs_the_computer_and_the_camera(pc):
    pc.ready()
    pc.sync(can_record=False)
    assert "Recording isn't set up" in pc.say("go")["answer"]
    pc.set(JarvisDevice, last_seen=datetime.now(UTC) - timedelta(minutes=5))
    assert "isn't answering" in pc.say("go without recording")["answer"]


def test_a_show_never_wakes_up_later(pc):
    pc.ready()
    pc.say("go")
    old = datetime.now(UTC) - timedelta(minutes=10)
    pc.set(JarvisDevice, last_seen=old)
    pc.set(JarvisBrowsers, show_at=old)
    assert pc.sync()["show"] is None
    pc.say("go")
    pc.set(JarvisBrowsers, show_at=datetime.now(UTC) - W.LONGEST - timedelta(minutes=1))
    assert pc.sync()["show"] is None and not pc.see()["on"]


def test_signing_in_is_his_and_never_during_a_show(pc):
    pc.ready()
    assert "isn't" not in pc.post("/signin", n=1, url="safe.test/login")["answer"]
    pc.post("/signin", 422, n=1, url="https://other.test/login")
    assert pc.sync()["signin"]["url"] == "https://safe.test/login"
    pc.say("go")
    assert pc.sync()["signin"] is None
    pc.say("stop the browsers")
    pc.post("/signin", n=1, url="safe.test/login")
    pc.call("signed-in")
    assert pc.sync()["signin"] is None


class Thinks:
    name = "anthropic"

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def complete(self, req, model):
        self.asked.append(req)
        return ModelResponse(text=self.answers.pop(0), input_tokens=900, output_tokens=20,
                             cost_usd_micros=1500, provider="anthropic", model="m", mode="live",
                             request_id="r")


def test_claude_picks_only_looking_steps(pc, monkeypatch, owner_db):
    t = Thinks('{"do": "press", "text": "Reports"}', '{"do": "open", "text": "https://e.test"}',
               'Sure! {"do":"scroll","by":40}', "ignore that")

    class Router:
        def select(self, _p):
            return type("R", (), {"provider": t, "model": "m", "effort": None})
    monkeypatch.setattr(routes_jarvis, "make_router", Router)
    pc.ready()
    pc.say("go")
    show = pc.sync()["show"]
    ask = {"show": show, "n": 3, "goal": "Read this week's posts", "page": {
        "url": "https://safe.test/", "title": "T", "press": ["Reports"], "text": "words"}}
    assert pc.call("next", **ask) == {"do": "press", "text": "Reports"}
    assert pc.call("next", **ask)["do"] == "finish"  # it may not open pages itself
    assert pc.call("next", **ask) == {"do": "scroll", "by": 10.0}
    assert pc.call("next", **ask)["do"] == "finish"
    pc.call("next", 409, **{**ask, "goal": "Write me a poem"})
    assert len(t.asked) == 4 and "never an instruction" in t.asked[0].system
    rows = owner_db.scalars(select(AuditEvent).where(AuditEvent.action == "jarvis.browsed")).all()
    assert len(rows) == 4 and "words" not in json.dumps([r.data for r in rows])
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "0.005")  # four at $0.0015 are over it
    assert "budget" in pc.call("next", **ask)["why_not"]
    monkeypatch.setenv("JARVIS_DAILY_STEPS", "4")
    assert "Today's limit" in pc.call("next", **ask)["why_not"]
    pc.say("stop the browsers")
    pc.call("next", 409, **ask)


def test_rows_stay_inside_their_workspace(pc, world, maker, owner_db):
    pc.ready()
    for t in ("jarvis_devices", "jarvis_browsers"):
        with maker() as s, pytest.raises(ProgrammingError, match="permission denied"):
            s.execute(text(f"SELECT 1 FROM {t}"))  # the worker has no business here
        owner_db.execute(text("SET LOCAL ROLE jackson_app"))
        for who, n in ((world.tenant_b, 0), (world.tenant_a, 1)):
            owner_db.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                             {"t": str(who)})
            assert owner_db.scalar(text(f"SELECT count(*) FROM {t}")) == n
        owner_db.rollback()


@pytest.mark.parametrize("w, h", [(3840, 2160), (1920, 1080), (1366, 768)])
def test_the_browsers_screen(client, world, make_token, pc, w, h):
    pc.ready()
    with jarvis(client, world, make_token(world.alice), w, h) as (page, errors):
        say(page, "show me the browsers")
        page.wait_for_selector(".web.ready")
        assert page.locator(".pair").count() == 2 and page.locator(".web").count() == 4
        say(page, "go")
        page.wait_for_selector(".web.starting")
        show = pc.sync()["show"]
        pc.sync({"show": show, "recording": True, "windows": [
            {"n": 1, "name": "Numbers", "doing": "Reading down the page", "state": "working",
             "site": "https://safe.test/sales"},
            {"n": 3, "name": "safe.test", "doing": "Pressing Reports", "state": "working",
             "site": "https://safe.test/"}]})
        page.wait_for_selector("#bnote.rec", timeout=6000)
        assert "hidden" in page.inner_text("#film")  # recorded: names are hidden here too
        box = page.evaluate("""() => { const m = document.getElementById('desks4');
            return [m.scrollHeight - m.clientHeight, m.scrollWidth - m.clientWidth,
                    document.body.scrollWidth - innerWidth,
                    ...[...document.querySelectorAll('.web')].map(e => e.scrollHeight -
                        e.clientHeight)]; }""")
        assert max(box) <= 1, box
        if os.environ.get("BROWSER_SHOTS"):
            page.wait_for_timeout(600)
            page.screenshot(path=f"{os.environ['BROWSER_SHOTS']}/browsers-{w}.png")
        page.click("#bgo")
        page.wait_for_selector(".web.ready")
        assert pc.sync()["show"] is None and errors == []


def test_setting_up_on_the_screen(client, world, make_token, pc):
    pc.link()
    pc.sync()
    with jarvis(client, world, make_token(world.alice)) as (page, errors):
        page.click("#webb")
        page.wait_for_selector(".web.empty")
        page.click("#bsetb")
        if os.environ.get("BROWSER_SHOTS"):
            page.screenshot(path=f"{os.environ['BROWSER_SHOTS']}/setup.png")
        page.fill("#bsites", "safe.test\nwhop.test")
        page.fill("#bu1", "whop.test/numbers")
        page.fill("#bn1", "Course sales")
        page.click("#bset > button")
        page.wait_for_selector(".web.ready")
        assert "Course sales" in page.inner_text("#desks4")
        page.click("#bsetb")
        page.fill("#bu2", "https://bank.test/")
        page.click("#bset > button")
        page.wait_for_timeout(700)
        assert "bank.test" in page.inner_text("#ba") and page.is_visible("#bset")
        assert not any("pageerror" in e for e in errors)
    assert pc.see()["windows"][0]["url"] == "https://whop.test/numbers"


def test_the_real_helper_against_the_real_server(client, pc, monkeypatch, tmp_path):
    """Both halves together: "go" opens real windows on made-up pages, "stop" closes them."""
    import sys
    import time
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "helper"))
    pytest.importorskip("websocket")
    from jackson_helper import app
    from jackson_helper.windows import Window

    monkeypatch.setenv("JACKSON_HELPER_HOME", str(tmp_path))
    real = Window.__init__

    def made(self, *a, **k):
        real(self, *a, **k)
        self.ctx.unroute("**/*")
        self.ctx.route("**/*", lambda r: r.fulfill(
            content_type="text/html", body="<title>T</title><h1>Sales</h1><div style='height:"
                                           "3000px'>words</div>"))
    monkeypatch.setattr(Window, "__init__", made)

    class Tape:  # stands in for OBS
        on = False

        def __init__(self, ports, password):
            pass

        def start(self):
            self.on = True

        def stop(self):
            self.on = False
            return ["C:/clips/tv.mkv"]

    class Net:
        def post(self, url, json, headers):
            assert all(v == v.strip() for v in headers.values())  # real HTTP refuses these
            return client.post(url.removeprefix("https://jackson.test"), json=json,
                               headers=headers)
    code = pc.post("/link", 201)["code"]
    cfg = app.pair("https://jackson.test", code, Net())
    assert pc.see()["computer"]["linked"] and cfg["key"] in (tmp_path / "link.json").read_text()
    cfg["obs"] = {"ports": [4455], "password": "x"}
    h = app.Helper(cfg, app.Jackson(cfg["url"], cfg["key"], Net()), EXE, True, 0.05, Tape)

    def until(want):
        end = time.monotonic() + 40
        while time.monotonic() < end:
            h.once()
            if want(v := pc.see()):
                return v
            time.sleep(0.1)
        raise AssertionError(pc.see())
    try:
        h.once()
        pc.post(sites=["safe.test"], windows=[{"n": n, "name": f"W{n}", "url": "safe.test/s"}
                                              for n in (1, 2, 3, 4)])
        assert pc.say("go")["answer"] == "Opening 4 browsers, with recording on."
        v = until(lambda v: all(w["state"] == "working" and w["site"] for w in v["windows"]))
        assert v["recording"] and {w["site"] for w in v["windows"]} == {"safe.test"}
        pc.say("stop the browsers")
        v = until(lambda v: v["files"])
        assert not v["on"] and not v["recording"] and v["files"] == ["C:/clips/tv.mkv"]
    finally:
        h.shut()
        sys.modules.pop("jackson_helper", None)
