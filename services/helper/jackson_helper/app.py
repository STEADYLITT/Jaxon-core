"""The helper's one job: ask Jackson what he wants, do it, and say how it's going.

    jackson-helper pair CODE     link this computer once, with the code Jarvis shows
    jackson-helper               run

It only ever calls out to Jackson, so nothing on this computer has to be opened to the
internet. The link key is kept in this computer's own user folder and can be cut off from
Jarvis at any time."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import httpx

from . import VERSION, screens
from .obs import ObsError, Recorders
from .windows import Private, Refused, Window

log = logging.getLogger("jackson")
REST_S = 2.5  # between steps
LOOKS = 25    # the most steps Claude picks for one window in one go


def home() -> Path:
    d = os.environ.get("JACKSON_HELPER_HOME") or (
        Path(os.environ["LOCALAPPDATA"]) / "Jackson" if os.environ.get("LOCALAPPDATA")
        else Path.home() / ".jackson-helper")
    p = Path(d)
    p.mkdir(parents=True, exist_ok=True)
    return p


def load() -> dict:
    f = home() / "link.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(d: dict) -> None:
    f = home() / "link.json"
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")
    if sys.platform != "win32":
        f.chmod(0o600)


class Jackson:
    def __init__(self, url: str, key: str = "", client: httpx.Client | None = None):
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
            raise ValueError("Jackson's address has to start with https://")
        self.url = url.rstrip("/")
        self.c = client or httpx.Client(timeout=30)
        self.h = {"Authorization": f"Bearer {key}"} if key else {}  # "Bearer " alone is refused

    def post(self, path: str, body: dict) -> dict:
        r = self.c.post(f"{self.url}{path}", json=body, headers=self.h)
        if r.status_code == 401:
            raise PermissionError("Jackson doesn't know this computer any more: link it again")
        r.raise_for_status()
        return r.json()


class Show:
    """Four windows, one thread each, from "go" until "stop"."""

    def __init__(self, want: dict, jackson: Jackson, found: list, folder: Path,
                 recorders: Recorders, exe: str | None = None, headless: bool = False,
                 slow: float = 1.0):
        self.id, self.want, self.j = want["show"], want, jackson
        self.sites, self.slow, self.exe, self.headless = want["sites"], slow, exe, headless
        self.folder, self.rec = folder, recorders
        self.lock = threading.Lock()
        self.over = threading.Event()
        self.note, self.files = "", []
        self.state = {w["n"]: {"n": w["n"], "name": w["name"], "doing": "Opening", "site": "",
                               "state": "opening"} for w in want["windows"]}
        self.spots = screens.plan(found, want.get("tv"), 4)
        self.ready = threading.Barrier(len(want["windows"]) + 1)
        self.go = threading.Event()
        self.threads = [threading.Thread(target=self._window, args=(w,), daemon=True)
                        for w in want["windows"]]

    # --- the whole thing ---------------------------------------------------------------

    def start(self) -> None:
        for t in self.threads:
            t.start()
        try:
            self.ready.wait(timeout=90)
        except threading.BrokenBarrierError:
            self.note = "Not every window opened"
        if self.want.get("record") and not self.over.is_set():
            try:
                self.rec.start()
            except ObsError as e:  # the browsers don't start on camera without the camera
                self.note = f"{e}. Nothing is recording, so the browsers are waiting."
                return
        self.go.set()

    def stop(self) -> None:
        self.over.set()
        self.go.set()
        self.stop_recording()
        for t in self.threads:
            t.join(timeout=15)

    def stop_recording(self, why: str = "") -> None:
        with self.lock:
            if why:
                self.note = why
            if not self.rec.on:
                return
            try:
                self.files += self.rec.stop()
            except ObsError as e:
                self.note = f"{e}. Check OBS: a recording may still be running."

    def private(self, n: int, why: str) -> None:
        self._set(n, state="covered", doing="Covered itself")
        if self.rec.on:
            self.stop_recording(
                f"Window {n} hit a {'sign-in page' if why == 'sign-in' else 'page off the list'}, "
                "so it covered itself and the recording stopped.")

    def _set(self, n: int, **kw) -> None:
        with self.lock:
            self.state[n].update(kw)

    def report(self) -> dict:
        with self.lock:
            return {"show": self.id, "windows": [dict(v) for v in self.state.values()],
                    "recording": self.rec.on, "note": self.note, "files": list(self.files)}

    # --- one window ------------------------------------------------------------------------

    def _window(self, w: dict) -> None:
        from playwright.sync_api import sync_playwright

        n, win = w["n"], None
        try:
            with sync_playwright() as pw:
                win = Window(pw, n, self.spots[(n - 1) % len(self.spots)], self.folder, self.sites,
                             self.private, self.exe, self.headless, self.slow, self.over.is_set)
                self._set(n, doing="Ready", state="ready")
                try:
                    self.ready.wait(timeout=90)
                except threading.BrokenBarrierError:
                    log.warning("window %s went on without the others", n)
                while not self.go.wait(0.2):
                    win.page.wait_for_timeout(50)
                self._steps(win, w)
                while not self.over.is_set():  # finished: stay up until "stop"
                    win.page.wait_for_timeout(200)
                win.close()
        except InterruptedError:
            self._set(n, state="closed", doing="Closed")
            if win:
                win.close()
        except Exception as e:  # noqa: BLE001 - one window failing never stops the others
            log.exception("window %s", n)
            self._set(n, state="stopped", doing=f"Stopped: {str(e).splitlines()[0][:140]}")
            self.ready.abort()
        else:
            self._set(n, state="closed", doing="Closed")

    def _steps(self, win: Window, w: dict) -> None:
        while not self.over.is_set():
            for step in w["steps"]:
                if self.over.is_set():
                    return
                self._one(win, w["n"], step)
                win.rest(step.get("rest", REST_S))
            if not w.get("repeat"):
                self._set(w["n"], state="done", doing="Finished")
                return

    def _one(self, win: Window, n: int, s: dict) -> bool:
        do, text = s["do"], str(s.get("text") or "")
        words = {"open": f"opening {text.split('//')[-1].split('/')[0]}", "press": f"pressing "
                 f"{text}", "point": f"looking at {text}", "search": f"searching {text}",
                 "scroll": "reading down the page", "wait": "watching", "look": text}[do]
        self._set(n, doing=words[:1].upper() + words[1:], state="working")
        try:
            if do != "open":
                win.say(words)
            if do == "open":
                win.open(text)
            elif do == "press":
                win.press(text)
            elif do == "point":
                win.point(text)
            elif do == "search":
                win.search(text)
            elif do == "scroll":
                win.scroll(float(s.get("by", 1)))
            elif do == "wait":
                win.rest(float(s.get("s", 3)))
            elif do == "look":
                self._look(win, n, text)
            self._set(n, site=win.page.url.split("?")[0][:200])
            return True
        except Refused as e:
            self._set(n, state="working", doing=str(e))
            return False
        except Private as e:
            self._set(n, state="covered", doing=f"Covered: {e}")
            return False

    def _look(self, win: Window, n: int, goal: str) -> None:
        """Claude picks each step, from the words on the page. The same rules as any step."""
        done: list[str] = []
        for _ in range(LOOKS):
            if self.over.is_set():
                return
            a = self.j.post("/helper/next", {"show": self.id, "n": n, "goal": goal,
                                             "page": win.look(), "done": done[-8:]})
            if a.get("why_not") or a.get("do") in (None, "finish"):
                self._set(n, doing=a.get("why_not") or a.get("say") or "Finished looking")
                return
            ok = self._one(win, n, {k: a[k] for k in ("do", "text", "by") if k in a})
            done.append(f"{a['do']} {a.get('text') or a.get('by') or ''}"
                        + ("" if ok else " (refused, try something else)"))
            win.rest(1.2)


class SignIn:
    """One window, uncovered, for Steady to sign in by hand. Never while recording."""

    def __init__(self, want: dict, found, folder, exe=None, headless=False):
        self.want, self.over = want, threading.Event()
        self.key, self.note = json.dumps(want, sort_keys=True), ""
        spot = screens.plan(found, want.get("tv"), 4)
        self.t = threading.Thread(target=self._run, args=(spot, folder, exe, headless), daemon=True)
        self.t.start()

    def _run(self, spot, folder, exe, headless) -> None:
        from playwright.sync_api import sync_playwright

        n = self.want["n"]
        try:
            with sync_playwright() as pw:
                w = Window(pw, n, spot[(n - 1) % len(spot)], folder, [], lambda *_: None, exe,
                           headless)
                w.let_him_sign_in(self.want["url"])
                while not self.over.is_set() and w.ctx.pages:
                    w.page.wait_for_timeout(300)
                w.close()
        except Exception as e:  # noqa: BLE001 - he closed the window himself
            log.info("sign-in window closed: %s", type(e).__name__)
        self.over.set()

    def stop(self) -> None:
        self.over.set()
        self.t.join(timeout=15)


class Helper:
    def __init__(self, cfg: dict, jackson: Jackson | None = None, exe=None, headless=False,
                 slow: float = 1.0, make_recorders=Recorders):
        self.cfg, self.j = cfg, jackson or Jackson(cfg["url"], cfg["key"])
        self.exe, self.headless, self.slow = exe, headless, slow
        self.make_recorders = make_recorders
        self.show: Show | None = None
        self.signin: SignIn | None = None
        self.last: dict = {}

    def recorders(self) -> Recorders:
        o = self.cfg.get("obs") or {}
        return self.make_recorders(list(o.get("ports") or []), o.get("password") or "")

    def once(self) -> float:
        """One round: tell Jackson how it's going, do what he wants. Returns how long to rest."""
        found = screens.read()
        state = self.show.report() if self.show else self.last
        want = self.j.post("/helper/sync", {
            "version": VERSION, "screens": [s.out() for s in found],
            "tv": screens.find_tv(found), "can_record": bool((self.cfg.get("obs") or {})
                                                             .get("ports")), "state": state})
        si = want.get("signin")
        if self.signin and (not si or want["show"] or self.signin.key != json.dumps(
                si, sort_keys=True) or self.signin.over.is_set()):
            self.signin.stop()
            ended, self.signin = self.signin, None
            if si and ended.key == json.dumps(si, sort_keys=True):
                self.j.post("/helper/signed-in", {})
                si = None
        if self.show and self.show.id != want["show"]:
            self.show.stop()
            self.last, self.show = self.show.report(), None
        if want["show"] and self.show is None and self.last.get("show") != want["show"]:
            self.show = Show(want, self.j, found, home(), self.recorders(), self.exe,
                             self.headless, self.slow)
            threading.Thread(target=self.show.start, daemon=True).start()
        elif si and self.show is None and self.signin is None:
            self.signin = SignIn(si, found, home(), self.exe, self.headless)
        return 1.0 if self.show or self.signin else float(want.get("every", 2))

    def run(self) -> None:
        wait = 2.0
        while True:
            try:
                wait = self.once()
            except PermissionError as e:
                log.error("%s", e)
                self.shut()
                return
            except (httpx.HTTPError, ValueError) as e:
                # no word from Jackson: browsers and recording stop rather than run on alone
                log.warning("can't reach Jackson (%s)", type(e).__name__)
                wait = min(30.0, wait * 1.6)
                if wait > 8 and self.show:
                    self.shut()
            time.sleep(wait)

    def shut(self) -> None:
        if self.show:
            self.show.stop()
            self.last, self.show = self.show.report(), None
        if self.signin:
            self.signin.stop()
            self.signin = None


def pair(url: str, code: str, client=None) -> dict:
    import platform

    j = Jackson(url, client=client)
    r = j.post("/helper/pair", {"code": code.strip(), "name": platform.node()[:60] or "computer"})
    cfg = {**load(), "url": j.url, "key": r["key"]}
    save(cfg)
    return cfg


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jackson-helper", description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("pair")
    a.add_argument("code")
    a.add_argument("--url", required=True)
    o = sub.add_parser("obs", help="which OBS remote control ports to use, one per screen")
    o.add_argument("ports", type=int, nargs="+")
    sub.add_parser("screens")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(home() / "helper.log", encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if args.cmd == "pair":
        pair(args.url, args.code)
        print("Linked. Jarvis can open the browsers on this computer now.")
    elif args.cmd == "obs":
        import getpass

        save({**load(), "obs": {"ports": args.ports, "password": getpass.getpass(
            "OBS remote control password: ")}})
        print("Saved on this computer only.")
    elif args.cmd == "screens":
        found = screens.read()
        for i, s in enumerate(found):
            print(i + 1, s, "TV" if i == screens.find_tv(found) else "")
        for i, s in enumerate(screens.plan(found), 1):
            print("window", i, s)
    else:
        cfg = load()
        if not cfg.get("key"):
            print("Link this computer first: jackson-helper pair CODE --url https://...")
            return 1
        Helper(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
