"""One of Jackson's four browser windows: opens, moves like a person can follow, and covers
itself whenever a page isn't safe on camera."""

from __future__ import annotations

import logging
import random
import re
import time
from pathlib import Path

from playwright.sync_api import Error

from . import safe, screens
from .screens import Screen

log = logging.getLogger(__name__)
SHOW = (Path(__file__).parent / "show.js").read_text(encoding="utf-8")
SETTLE_MS = 450


class Refused(Exception):
    """Jackson won't do this step. The words are said on Jarvis."""


class Private(Exception):
    """A sign-in page or a site that isn't on the list: the window covered itself."""


class Window:
    """Lives in one thread, because the browser tool wants that."""

    def __init__(self, pw, n: int, at: Screen, home: Path, sites: list[str], on_private,
                 exe: str | None = None, headless: bool = False, slow: float = 1.0,
                 stopped=lambda: False):
        self.n, self.sites, self.on_private = n, sites, on_private
        self.slow, self.stopped, self.signing_in = slow, stopped, False
        args = [f"--window-position={at.x},{at.y}", f"--window-size={at.w},{at.h}",
                "--no-first-run", "--no-default-browser-check", "--disable-sync"]
        if exe and headless:
            args.append("--no-sandbox")
        # Its own fresh profile, never Steady's everyday Chrome. No fixed page size, so the
        # page fills the window. Chrome's own "controlled by software" notice is left alone.
        self.ctx = self._launch(pw, exe, dict(
            user_data_dir=str(home / f"window-{n}"), headless=headless, args=args,
            viewport={"width": at.w, "height": at.h} if headless else None,
            no_viewport=None if headless else True, accept_downloads=False))
        self.ctx.expose_binding("jacksonCovered", lambda _src, why: self.on_private(self.n, why))
        self.ctx.add_init_script(SHOW)
        self.ctx.route("**/*", self._route)
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.ctx.on("page", self._popup)
        self.x, self.y = at.w / 2, at.h / 2
        if not headless:
            title = f"Jackson window {n}"
            self.page.evaluate("t => { document.title = t; }", title)
            self.page.wait_for_timeout(300)
            screens.place(title, at)

    @staticmethod
    def _launch(pw, exe, how: dict):
        """The Chrome already on the computer, else Edge, which every Windows has. Either way
        with Jackson's own fresh profile, so nothing of Steady's is in it."""
        if exe or how["headless"]:
            return pw.chromium.launch_persistent_context(executable_path=exe or None, **how)
        for channel in ("chrome", "msedge", None):
            try:
                return pw.chromium.launch_persistent_context(channel=channel, **how)
            except Error as e:
                if channel is None or "is not found" not in str(e):
                    raise
                log.info("no %s here", channel)

    def close(self) -> None:
        try:
            self.ctx.close()
        except Exception:  # noqa: BLE001 - already gone
            log.debug("window %s was already closed", self.n)

    # --- keeping to the list ------------------------------------------------------------

    def _route(self, route) -> None:
        r = route.request
        page = r.is_navigation_request() and r.frame.parent_frame is None
        if page and not self.signing_in and not safe.may_open(r.url, self.sites):
            route.abort("blockedbyclient")
        else:
            route.continue_()

    def _popup(self, page) -> None:
        """Everything happens in the one window: a new tab is opened there instead."""
        if page is self.page or self.signing_in:
            return
        try:
            page.wait_for_load_state("commit", timeout=4000)
            url = page.url
            page.close()
            if safe.may_open(url, self.sites) and url != "about:blank":
                self.open(url)
        except Exception:  # noqa: BLE001 - the popup closed itself
            log.debug("popup closed")

    def check(self) -> None:
        """Show the page only when it is on the list and asks for nothing private."""
        url = self.page.url
        if not safe.may_open(url, self.sites):
            self.page.evaluate("window.__jackson && __jackson.cover('This page stays off camera.')")
            self.on_private(self.n, "off-list")
            raise Private(f"{safe.host(url) or 'that page'} isn't on the safe on camera list")
        said = self.page.evaluate("window.__jackson ? __jackson.show() : 'none'")
        if said == "none":  # the cover couldn't be drawn here, so the page can't be shown
            self.page.goto("about:blank")
            self.on_private(self.n, "off-list")
            raise Private(f"{safe.host(url)} won't take the cover, so I left it")
        if said != "shown":
            self.on_private(self.n, "sign-in")
            raise Private(f"{safe.host(url)} wants a sign-in")

    # --- moving -----------------------------------------------------------------------------

    def rest(self, s: float) -> None:
        end = time.monotonic() + s * self.slow
        while time.monotonic() < end:
            if self.stopped():
                raise InterruptedError
            self.page.wait_for_timeout(min(120, max(1, (end - time.monotonic()) * 1000)))

    def say(self, text: str) -> None:
        self.page.evaluate("t => window.__jackson && __jackson.say(t)", text[:90])

    def glide(self, x: float, y: float) -> None:
        """A curved, eased path, slow enough to follow on a clip."""
        x0, y0 = self.x, self.y
        far = ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5
        n = max(8, min(46, int(far / 22)))
        bend = random.uniform(-0.12, 0.12) * far
        for i in range(1, n + 1):
            t = i / n
            e = t * t * (3 - 2 * t)
            lift = bend * 4 * e * (1 - e)
            self.page.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e + lift)
            self.rest(0.013)
        self.x, self.y = x, y

    def open(self, url: str) -> None:
        if not safe.may_open(url, self.sites):
            raise Refused(f"{safe.host(url) or 'That address'} isn't on the safe on camera list")
        self.page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        self.page.wait_for_timeout(SETTLE_MS)
        self.check()

    def _find(self, text: str):
        """The first visible link, button, tab or heading with these words."""
        rx = re.compile(re.escape(text.strip()), re.I)
        p = self.page
        for loc in (p.get_by_role("link", name=rx), p.get_by_role("button", name=rx),
                    p.get_by_role("tab", name=rx), p.get_by_role("menuitem", name=rx),
                    p.get_by_text(rx)):
            for i in range(min(loc.count(), 6)):
                one = loc.nth(i)
                if one.is_visible():
                    return one
        raise Refused(f"I can't see \"{text[:60]}\" on this page")

    def _go_to(self, one) -> None:
        one.scroll_into_view_if_needed(timeout=5000)
        self.rest(0.25)
        b = one.bounding_box()
        if not b:
            raise Refused("it moved off the page")
        self.glide(b["x"] + min(b["width"] / 2, 220), b["y"] + b["height"] / 2)

    def point(self, text: str) -> None:
        self._go_to(self._find(text))

    def press(self, text: str) -> None:
        one = self._find(text)
        what = one.evaluate("""e => { const b = e.closest('a,button,[role=button],[role=tab],"""
                            """[role=menuitem],input,label') || e;
            const kind = (b.type || '').toLowerCase() === 'submit' && b.form &&
                b.form.method === 'post' ? 'submit' :
                b.tagName === 'A' && /^https:/.test(b.href) && !b.onclick ? 'link' : '';
            return {label: [b.innerText, b.ariaLabel, b.title, b.value].filter(Boolean).join(' '),
                    kind}; }""")
        kind = what["kind"]
        why = safe.may_press(what["label"] or text, kind) or safe.may_press(text, kind)
        if why:
            raise Refused(f"I won't press \"{text[:40]}\": {why}")
        self._go_to(one)
        self.rest(0.3)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        self.page.wait_for_timeout(SETTLE_MS)
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=15_000)
        except Exception:  # noqa: BLE001 - slow pages are checked as they are
            log.debug("still loading")
        self.check()

    def search(self, text: str) -> None:
        p = self.page
        boxes = p.locator("input[type=search],[role=searchbox],[role=combobox],input[type=text],"
                          "input:not([type]),textarea")
        for i in range(min(boxes.count(), 12)):
            b = boxes.nth(i)
            if not b.is_visible():
                continue
            kind, label = b.evaluate("""e => [e.type === 'search' || e.role === 'searchbox' ?
                'search' : '', [e.ariaLabel, e.placeholder, e.name, e.title, e.id]
                .filter(Boolean).join(' ')]""")
            if safe.may_type(kind, label) is None:
                self._go_to(b)
                p.mouse.click(self.x, self.y)
                p.keyboard.press("ControlOrMeta+a")
                for ch in text[:120]:
                    p.keyboard.type(ch)
                    self.rest(random.uniform(0.04, 0.12))
                self.rest(0.4)
                p.keyboard.press("Enter")
                p.wait_for_timeout(SETTLE_MS * 2)
                self.check()
                return
        raise Refused("There's no search box on this page")

    def scroll(self, by: float) -> None:
        """`by` in screens: 1 is one screen down, -1 back up."""
        h = self.page.evaluate("innerHeight")
        n = max(6, int(abs(by) * 22))
        for _ in range(n):
            self.page.mouse.wheel(0, by * h / n)
            self.rest(0.035)

    # --- for the steps Claude decides ------------------------------------------------------

    def look(self) -> dict:
        """What's on the page, in words: no private boxes, nothing typed into forms."""
        d = self.page.evaluate("""() => {
            const see = e => { const r = e.getBoundingClientRect();
                return r.width > 4 && r.height > 4 && r.bottom > 0 && r.top < innerHeight * 1.5; };
            const words = [...document.querySelectorAll('a,button,[role=tab],[role=button]')]
                .filter(see)
                .map(e => (e.innerText || e.ariaLabel || '').replace(/\\s+/g, ' ').trim())
                .filter(t => t && t.length < 70);
            return {title: document.title, press: [...new Set(words)].slice(0, 60),
                    text: (document.body?.innerText || '').replace(/\\s+/g, ' ').slice(0, 2500),
                    at: Math.round(scrollY / innerHeight * 10) / 10,
                    of: Math.round(document.documentElement.scrollHeight / innerHeight * 10) / 10};
            }""")
        return {**d, "url": self.page.url.split("?")[0]}

    # --- signing in, by hand ------------------------------------------------------------------

    def let_him_sign_in(self, url: str) -> None:
        """Steady signs in himself, with recording off. Nothing is typed or read here."""
        self.signing_in = True
        self.page.add_init_script("window.__jackson && (__jackson.open = true)")
        self.page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        self.page.evaluate("() => { if (window.__jackson) { __jackson.open = true; "
                           "__jackson.show(); __jackson.say('sign in here yourself'); } }")

    def done_signing_in(self) -> None:
        self.signing_in = False
        self.page.goto("about:blank")
