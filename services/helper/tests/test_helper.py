"""ADR-265: the helper, in a real browser against pages made here. Nothing outside is opened."""

import json
import os
import sys
import threading
import time

import pytest

from jackson_helper import app, safe, screens
from jackson_helper.obs import Obs, ObsError, Recorders, answer
from jackson_helper.screens import Screen
from jackson_helper.windows import Private, Refused, Window

EXE = os.environ.get("BROWSER_EXECUTABLE") or None
SITES = ["safe.test"]
PAGES = {
    "https://safe.test/": """<title>Home</title><h1>Numbers today</h1>
        <a href="/two">Reports</a> <a href="https://other.test/">Elsewhere</a>
        <button onclick="document.title='SENT'">Send campaign</button>
        <button onclick="document.title='opened'">Show details</button>
        <form method="post" action="/x"><input name="email"><button>Go</button></form>
        <form action="/two"><input type="search" name="q" aria-label="Search reports"></form>
        <div style="height:3000px"></div><p>The bottom</p>""",
    "https://safe.test/two": "<title>Reports</title><h1>Reports</h1><a href='/login'>My page</a>",
    "https://safe.test/login": "<title>Hi</title><input type='password'>",
    "https://safe.test/later": "<title>Later</title><h1>Fine</h1><script>setTimeout(() => {"
                               "const i = document.createElement('input'); i.type = 'password';"
                               "document.body.append(i)}, 700)</script>",
    "https://safe.test/strict": "<title>Strict</title><h1>Locked down</h1>",
    "https://safe.test/framed": "<title>Pay</title><h1>Plan</h1><iframe srcdoc=\"<input "
                                "autocomplete='cc-number'>\"></iframe>",
    "https://other.test/": "<title>Other</title><h1>Private things</h1>",
}


# --- rules --------------------------------------------------------------------------------

@pytest.mark.parametrize("url, ok", [
    ("https://safe.test/a", True), ("https://ads.safe.test/", True), ("http://safe.test/", False),
    ("https://notsafe.test/", False), ("https://safe.test.evil.test/", False),
    ("https://safe.test@evil.test/", False), ("file:///c:/x", False), ("about:blank", True)])
def test_only_listed_sites_open(url, ok):
    assert safe.may_open(url, SITES) is ok


@pytest.mark.parametrize("label, kind, ok", [
    ("Reports", "", True), ("Show details", "", True), ("Send", "", False), ("Pay $20", "", False),
    ("Delete", "", False), ("Log in", "link", False), ("How to create ads", "link", True),
    ("How to create ads", "", False), ("", "", False), ("Go", "submit", False),
    ("Search", "submit", True), ("Confirm order", "link", False)])
def test_what_may_be_pressed(label, kind, ok):
    assert (safe.may_press(label, kind) is None) is ok


DESKS = [Screen(0, 0, 1920, 1080, "left"), Screen(1920, 0, 1920, 1080, "right")]


@pytest.mark.parametrize("tv", [Screen(0, -1080, 1920, 1080, "tv"),
                                Screen(0, -2160, 3840, 2160, "tv")])
def test_two_windows_on_each_monitor_and_none_on_the_tv(tv):
    for order in ([tv, *DESKS], [DESKS[1], tv, DESKS[0]]):
        assert order[screens.find_tv(order)].name == "tv"
        got = screens.plan(order)
        assert [(w.x, w.y, w.w, w.h) for w in got] == [
            (0, 0, 960, 1080), (960, 0, 960, 1080), (1920, 0, 960, 1080), (2880, 0, 960, 1080)]


def test_other_screen_setups():
    beside = [*DESKS, Screen(3840, 0, 3840, 2160, "tv")]
    assert screens.find_tv(beside) == 2
    assert [w.name for w in screens.plan(beside, tv=0)] == ["right", "right", "tv", "tv"]
    one = screens.plan([Screen(0, 0, 1920, 1040)])
    assert [(w.x, w.y) for w in one] == [(0, 0), (960, 0), (0, 520), (960, 520)]


# --- a real window ----------------------------------------------------------------------------

@pytest.fixture()
def win(tmp_path):
    from playwright.sync_api import sync_playwright

    seen = []
    with sync_playwright() as pw:
        w = Window(pw, 1, Screen(0, 0, 960, 900), tmp_path, SITES,
                   lambda n, why: seen.append(why), EXE, headless=True, slow=0.05)
        serve(w)
        w.seen = seen
        yield w
        w.close()


def serve(w):
    def page(route):
        r = route.request
        if r.is_navigation_request() and r.url.split("?")[0] in PAGES:
            w._route(Tap(route))
        else:
            route.abort()
    w.ctx.unroute("**/*")
    w.ctx.route("**/*", page)


class Tap:
    """The window's own rule decides; an allowed page is served from PAGES."""

    def __init__(self, route):
        self.r, self.request = route, route.request

    def abort(self, why):
        self.r.abort(why)

    def continue_(self):
        url = self.request.url.split("?")[0]
        strict = {"content-security-policy": "default-src 'none'; "
                  "require-trusted-types-for 'script'"} if url.endswith("/strict") else {}
        self.r.fulfill(body=PAGES[url], headers={"content-type": "text/html", **strict})


def shown(w):
    return w.page.evaluate("__jackson.shown")


def test_a_safe_page_shows_and_an_off_list_one_never_loads(win):
    win.open("https://safe.test/")
    assert shown(win)
    with pytest.raises(Refused, match="safe on camera"):
        win.open("https://other.test/")
    with pytest.raises(Exception):  # noqa: B017 - blocked before it loads
        win.press("Elsewhere")
    assert "Private things" not in win.page.content()


def test_every_page_starts_covered(win):
    win.page.goto("https://safe.test/")
    assert not shown(win)


def test_a_sign_in_page_covers_itself(win):
    win.open("https://safe.test/two")
    with pytest.raises(Private, match="sign-in"):
        win.press("My page")
    assert not shown(win) and win.seen == ["sign-in"]


def test_a_sign_in_box_that_appears_later_covers_too(win):
    win.open("https://safe.test/later")
    assert shown(win)
    win.page.wait_for_function("!__jackson.shown", timeout=4000)
    win.page.wait_for_timeout(50)
    assert win.seen == ["sign-in"]


def test_a_card_box_in_a_frame_covers_too(win):
    try:
        win.open("https://safe.test/framed")
    except Private:
        pass
    win.page.wait_for_timeout(300)
    assert not shown(win) and "sign-in" in win.seen
    with pytest.raises(Private):
        win.check()


def test_the_strictest_sites_still_get_the_cover_and_strip(win):
    win.open("https://safe.test/strict")
    assert shown(win)
    win.page.mouse.move(300, 300)
    win.page.mouse.down()
    win.page.wait_for_timeout(120)
    if os.environ.get("HELPER_SHOTS"):
        win.page.screenshot(path=os.environ["HELPER_SHOTS"] + "/strict.png")
    blue = win.page.screenshot(clip={"x": 280, "y": 280, "width": 60, "height": 60})
    win.page.evaluate("__jackson.cover('x')")
    assert not shown(win) and win.page.screenshot(
        clip={"x": 280, "y": 280, "width": 60, "height": 60}) != blue


def test_moves_presses_and_searches_but_never_sends(win):
    win.open("https://safe.test/")
    for no in ("Send campaign", "Go"):
        with pytest.raises(Refused, match="won't press"):
            win.press(no)
    assert win.page.title() == "Home"
    win.press("Show details")
    assert win.page.title() == "opened" and (win.x, win.y) != (480, 450)
    win.scroll(1)
    assert win.page.evaluate("scrollY") > 300
    win.search("ad spend")
    assert win.page.url == "https://safe.test/two?q=ad+spend"
    look = win.look()
    assert "Reports" in look["text"] and "?" not in look["url"]
    with pytest.raises(Refused, match="search box"):
        win.search("again")


def test_signing_in_by_hand_is_open(win):
    win.let_him_sign_in("https://safe.test/login")
    assert shown(win)
    win.done_signing_in()


@pytest.mark.skipif(sys.platform != "win32", reason="real windows on a real Windows screen")
def test_windows_land_where_they_should(tmp_path):
    import ctypes
    from ctypes import wintypes

    from playwright.sync_api import sync_playwright

    found = screens.read()
    assert found and found[0].w > 600
    spots = screens.plan(found)
    with sync_playwright() as pw:
        wins = [Window(pw, n, spots[n - 1], tmp_path, SITES, lambda *_: None) for n in (1, 2, 3, 4)]
        for n, at in enumerate(spots, 1):
            hwnd = []

            def one(h, _, n=n, hwnd=hwnd):
                buf = ctypes.create_unicode_buffer(200)
                ctypes.windll.user32.GetWindowTextW(h, buf, 200)
                if buf.value.startswith(f"Jackson window {n}"):
                    hwnd.append(h)
                return 1
            proto = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)
            ctypes.windll.user32.EnumWindows(proto(one), 0)
            r = wintypes.RECT()
            assert ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd[0]), ctypes.byref(r))
            assert (r.left, r.top) == (at.x, at.y), (n, at, r.left, r.top)
            print("window", n, at, r.left, r.top, r.right, r.bottom)
        serve(wins[0])
        wins[0].open("https://safe.test/")
        assert shown(wins[0])
        for w in wins:
            w.close()


# --- OBS --------------------------------------------------------------------------------

class FakeObs:
    """obs-websocket's side of the wire."""

    boxes: dict = {}

    def __init__(self, url, timeout):
        self.port = int(url.rsplit(":", 1)[1])
        self.b = FakeObs.boxes.get(self.port)
        if self.b is None:
            raise OSError("closed")
        self.out = [{"op": 0, "d": {"authentication": {"salt": "s", "challenge": "c"}}}]

    def recv(self):
        return json.dumps(self.out.pop(0)) if self.out else ""

    def send(self, raw):
        m = json.loads(raw)
        if m["op"] == 1:
            ok = m["d"]["authentication"] == answer("pw", "s", "c")
            self.out += [{"op": 2, "d": {}}] if ok else []
            return
        t, d = m["d"]["requestType"], {}
        good = not (t == "StartRecord" and self.b.get("broken"))
        if t == "GetRecordStatus":
            d = {"outputActive": self.b["on"]}
        elif t == "StartRecord" and good:
            self.b["on"] = True
        elif t == "StopRecord":
            self.b["on"], d = False, {"outputPath": f"C:/clips/{self.port}.mkv"}
        self.out.append({"op": 7, "d": {"requestId": m["d"]["requestId"], "responseData": d,
                                        "requestStatus": {"result": good, "code": 100,
                                                          "comment": None if good else "no disk"}}})

    def close(self):
        pass


@pytest.fixture()
def obs(monkeypatch):
    import websocket

    monkeypatch.setattr(websocket, "create_connection", FakeObs)
    FakeObs.boxes = {p: {"on": False} for p in (4455, 4456, 4457)}
    return FakeObs.boxes


def test_the_password_answer_is_the_documented_one():
    # the example in obs-websocket's own protocol page
    assert answer("supersecretpassword", "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=",
                  "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY=") == (
        "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4=")


def test_three_recorders_start_and_stop_together(obs):
    r = Recorders([4455, 4456, 4457], "pw")
    r.start()
    assert all(b["on"] for b in obs.values()) and r.on
    assert r.stop() == [f"C:/clips/{p}.mkv" for p in (4455, 4456, 4457)]
    assert not any(b["on"] for b in obs.values())


def test_one_bad_recorder_means_none_run(obs):
    obs[4457]["broken"] = True
    with pytest.raises(ObsError, match="no disk"):
        Recorders([4455, 4456, 4457], "pw").start()
    assert not any(b["on"] for b in obs.values())
    del obs[4456]
    with pytest.raises(ObsError, match="isn't open on port 4456"):
        Recorders([4455, 4456], "pw").start()
    with pytest.raises(ObsError, match="password"):
        Obs(4455, "wrong")


# --- all four --------------------------------------------------------------------------------

class FakeJackson:
    def __init__(self):
        self.want = {"show": None, "windows": [], "sites": SITES, "every": 0}
        self.states, self.next = [], []

    def post(self, path, body):
        if path == "/helper/sync":
            self.states.append(body)
            return self.want
        assert path == "/helper/next"
        return self.next.pop(0) if self.next else {"do": "finish", "say": "All read"}


@pytest.fixture()
def four(monkeypatch, tmp_path, obs):
    monkeypatch.setenv("JACKSON_HELPER_HOME", str(tmp_path))
    monkeypatch.setattr(app, "REST_S", 0.2)
    real = Window.__init__

    def made(self, *a, **k):
        real(self, *a, **k)
        serve(self)
    monkeypatch.setattr(Window, "__init__", made)
    j = FakeJackson()
    h = app.Helper({"obs": {"ports": [4455, 4456, 4457], "password": "pw"}}, j, EXE, True, 0.05)
    yield h, j
    h.shut()


def rounds(h, until, limit=45):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        h.once()
        if until():
            return
        time.sleep(0.15)
    raise AssertionError(f"never happened: {h.show and h.show.report()}")


def test_go_opens_four_and_stop_closes_them(four, obs):
    h, j = four
    j.next = [{"do": "scroll", "by": 1}, {"do": "press", "text": "Send campaign"},
              {"do": "press", "text": "Reports"}]
    j.want = {**j.want, "show": "s1", "record": True, "windows": [
        {"n": 1, "name": "Numbers", "steps": [{"do": "open", "text": "https://safe.test/"},
                                              {"do": "point", "text": "Numbers today"}]},
        {"n": 2, "name": "Reports", "repeat": True, "steps": [
            {"do": "open", "text": "https://safe.test/two"}, {"do": "wait", "s": 0.2}]},
        {"n": 3, "name": "Off", "steps": [{"do": "open", "text": "https://other.test/"}]},
        {"n": 4, "name": "Look", "steps": [{"do": "open", "text": "https://safe.test/"},
                                           {"do": "look", "text": "Read the reports"}]}]}

    def finished():
        s = {w["n"]: w for w in h.show.report()["windows"]} if h.show else {}
        return s and s[1]["state"] == s[4]["state"] == s[3]["state"] == "done"
    rounds(h, finished)
    assert all(b["on"] for b in obs.values()) and h.show.report()["recording"]
    s = {w["n"]: w for w in h.show.report()["windows"]}
    assert s[4]["site"] == "https://safe.test/two" and s[2]["state"] == "working"
    j.want = {**j.want, "show": None}
    rounds(h, lambda: h.show is None)
    assert not any(b["on"] for b in obs.values())
    last = h.last
    assert len(last["files"]) == 3 and {w["state"] for w in last["windows"]} == {"closed"}
    j.want = {**j.want, "show": "s1"}
    h.once()
    assert h.show is None  # a show that ended doesn't start itself again


def test_a_sign_in_page_stops_the_recording(four, obs):
    h, j = four
    j.want = {**j.want, "show": "s2", "record": True, "windows": [
        {"n": 1, "name": "A", "steps": [{"do": "open", "text": "https://safe.test/login"}]},
        {"n": 2, "name": "B", "repeat": True, "steps": [{"do": "open", "text":
                                                         "https://safe.test/two"}]}]}
    rounds(h, lambda: h.show and "sign-in page" in h.show.report()["note"])
    assert not any(b["on"] for b in obs.values())
    assert len(h.show.report()["files"]) == 3


def test_no_camera_means_the_browsers_wait(four, obs):
    h, j = four
    del obs[4456]
    j.want = {**j.want, "show": "s3", "record": True, "windows": [
        {"n": 1, "name": "A", "steps": [{"do": "open", "text": "https://safe.test/"}]}]}
    rounds(h, lambda: h.show and "Nothing is recording" in h.show.report()["note"])
    assert h.show.report()["windows"][0]["state"] == "ready"


def test_losing_jackson_closes_everything(four, monkeypatch):
    import httpx

    h, j = four
    j.want = {**j.want, "show": "s4", "windows": [{"n": 1, "name": "A", "repeat": True, "steps": [
        {"do": "open", "text": "https://safe.test/"}]}]}
    rounds(h, lambda: h.show and h.show.report()["windows"][0]["state"] == "working")

    def gone(*_):
        raise httpx.ConnectError("no network")
    j.post = gone
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    t = threading.Thread(target=h.run, daemon=True)
    t.start()
    end = time.monotonic() + 20
    while h.show and time.monotonic() < end:
        threading.Event().wait(0.1)
    assert h.show is None

    def refused(*_):
        raise PermissionError("link it again")
    j.post = refused
    t.join(timeout=5)
    assert not t.is_alive()
