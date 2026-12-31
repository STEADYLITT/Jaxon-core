"""ADR-261: motion videos made with HyperFrames (HeyGen's open source renderer, Apache 2.0).

HyperFrames turns an HTML page into an MP4, frame by frame, on Jackson's own server. No key,
no account and no per-video price, so a motion video never touches the Veo or fal caps.

One offer in, one vertical video out (1080x1920, about 15 seconds, silent):

    words  -> Claude writes six short lines from the offer (or a template that says so)
    page   -> `compose()` puts those words, escaped, into one fixed design
    render -> `render()` runs the pinned HyperFrames program with a clean environment
    draft  -> the MP4 is stored as a private file and lands in Preview, held

Only words ever come from the model. It never writes the page, so nothing it says can run
code, open a file or load an address. The program gets no keys, a throwaway home folder, its
usage reporting switched off and a time limit. Nothing here posts, sends or spends: Steady
watches the video, downloads it and posts it himself.
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .house_rules import DISCLAIMER, hype

TAG = "ADR-261"
PIECE = "motion video"
VERSION = "0.10.55"  # pinned in infra/motion/package.json; the two must match
W, H, FPS = 1080, 1920, 30
MAX_BYTES = 60 * 1024 * 1024
HELD = ("a finished motion video: watch it, download it and post it yourself. Jackson "
        "never posts it")
# word limits per line, so every line is readable on a phone in the time it's on screen
LIMITS = {"hook": 60, "what": 90, "who": 70, "cta": 40}
POINTS, POINT_LEN = 3, 44


class Refused(ValueError):
    pass


# --- the program ----------------------------------------------------------------------------

def binary() -> str | None:
    """The HyperFrames program, when this server has it (the deployed image does)."""
    p = os.environ.get("HYPERFRAMES_BIN", "/opt/motion/node_modules/.bin/hyperframes")
    return p if Path(p).is_file() else None


def browser() -> str | None:
    """The Chromium Jackson already ships for browser sessions, headless build first."""
    given = os.environ.get("HYPERFRAMES_BROWSER_PATH", "")
    if given:
        return given if Path(given).is_file() else None
    root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/ms-playwright"))
    for pat in ("chromium_headless_shell-*/*/*headless*shell", "chromium-*/*/chrome"):
        got = sorted(p for p in root.glob(pat) if p.is_file())
        if got:
            return str(got[-1])
    return None


def installed() -> bool:
    return binary() is not None and browser() is not None


def _env(home: str) -> dict[str, str]:
    """Everything the program is given. No key or password Jackson holds is in here."""
    return {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home,
            "TMPDIR": home, "LANG": "C.UTF-8", "TZ": "UTC", "CI": "1",
            "HYPERFRAMES_BROWSER_PATH": browser() or "",
            "HYPERFRAMES_CONFIG_DIR": f"{home}/config",
            "HYPERFRAMES_CACHE_DIR": f"{home}/cache",
            "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1",
            "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_SKIP_SKILLS": "1"}


# --- the words ------------------------------------------------------------------------------

def _clip(s, n: int) -> str:
    """One line, at most n characters, never cut mid-word."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= n:
        return s
    return s[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:.-") or s[:n]


def _host(link: str) -> str:
    """The address as Steady typed it, "www." included: for some sites the bare name opens a
    different page."""
    return re.sub(r"^https://", "", link or "").rstrip("/")[:60]


def template_words(o: dict) -> dict:
    """The six lines from the offer's own words, when Claude isn't there to write them."""
    what = o.get("what") or o["name"]
    parts = [p.strip(" .") for p in re.split(r"[.,;]| and ", what) if len(p.strip(" .")) > 2]
    parts = [p[:1].upper() + p[1:] for p in parts]
    return {"hook": _clip(f"{o['name']}: here's what you get", LIMITS["hook"]),
            "what": _clip(what, LIMITS["what"]),
            "points": [_clip(p, POINT_LEN) for p in parts[:POINTS]] or [
                _clip(o["name"], POINT_LEN)],
            "who": _clip(f"For {o['audience']}" if o.get("audience") else "Made for you",
                         LIMITS["who"]),
            "cta": "Get started" if o.get("link") else "Message me"}


SYSTEM = """You write the on-screen words for one 15-second silent vertical video ad for \
Steady (Steady Ventures). People watch it with the sound off, so each line stands alone and \
is short. Use only facts in the offer: never invent a price, result, number, customer, review \
or guarantee. No hype words (guaranteed, get rich, passive income, risk-free), no hashtags, \
no emoji. The hook names the viewer's problem or what they want in under 9 words. Each of \
the three points is one concrete thing they get, under 7 words. Return JSON."""

SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {"hook": {"type": "string"}, "what": {"type": "string"},
                         "points": {"type": "array", "items": {"type": "string"}},
                         "who": {"type": "string"}, "cta": {"type": "string"}},
          "required": ["hook", "what", "points", "who", "cta"]}


def ask(o: dict, playbook: str = "") -> tuple[str, str]:
    """(system, user) for the model."""
    system = f"{SYSTEM}\n\n{playbook}" if playbook else SYSTEM
    lim = ", ".join(f"{k} {n}" for k, n in LIMITS.items())
    return system, (f"THE OFFER\nname: {o['name']}\nprice: {o.get('price') or '(not given)'}\n"
                    f"who it's for: {o.get('audience') or '(not given)'}\n"
                    f"what they get: {o.get('what') or '(not given)'}\n\n"
                    f"Most characters per line: {lim}, each point {POINT_LEN}.")


def read_words(text: str, o: dict) -> tuple[dict, str | None]:
    """The model's lines, checked. Any problem means the template's words and the reason."""
    base = template_words(o)
    try:
        d = json.loads(text)
    except ValueError:
        return base, "the model's answer wasn't readable"
    if not isinstance(d, dict) or not isinstance(d.get("points"), list):
        return base, "the model's answer was missing lines"
    out = {k: _clip(d.get(k), n) for k, n in LIMITS.items()}
    out["points"] = [_clip(p, POINT_LEN) for p in d["points"][:POINTS] if _clip(p, POINT_LEN)]
    if not all(out[k] for k in LIMITS) or not out["points"]:
        return base, "the model's answer was missing lines"
    said = " ".join([*(out[k] for k in LIMITS), *out["points"]])
    bad = hype(said)
    if bad:
        return base, "the model's words broke the house rules: " + "; ".join(bad)[:200]
    typed = " ".join(str(o.get(k) or "") for k in ("name", "price", "audience", "what"))
    made_up = [n for n in re.findall(r"\$?\d[\d,.]*%?", said)
               if n.strip(".,") not in typed]
    if made_up:
        return base, f"the model used a number that isn't in the offer ({made_up[0]})"
    return out, None


# --- the page -------------------------------------------------------------------------------

def _wide(word: str) -> float:
    """How wide a word runs in Archivo Black, in em (rounded up a little)."""
    return sum(1.02 if c in "mwMW@%" else 0.40 if c in "iljtfrI.,:;'!|/-() " else
               0.80 if c.isupper() else 0.70 for c in word) or 0.7


def _size(text: str, width: int, height: int, cap: int) -> int:
    """The biggest type that fits the box, without breaking its longest word."""
    by_word = width / max((_wide(x) for x in text.split()), default=1)
    by_area = math.sqrt(width * height * 0.72 / (max(len(text), 1) * 0.66 * 1.02))
    return max(44, int(min(cap, by_word, by_area)))


def _words(text: str, start: float = 0.0, step: float = 0.07) -> str:
    return " ".join(
        f'<span class="w" style="animation-delay:{start + i * step:.2f}s">'
        f"{html.escape(x)}</span>" for i, x in enumerate(text.split()))


# ground, ink, block colour: flat and loud, one per hard cut
LOOKS = [("#FF4F1A", "#140A05", "#FFD23F"), ("#140F2D", "#FFFFFF", "#FF4F1A"),
         ("#FFD23F", "#140A05", "#FFFFFF"), ("#1746FF", "#FFFFFF", "#FFD23F"),
         ("#FFFFFF", "#140A05", "#FF4F1A"), ("#0B7A4B", "#FFFFFF", "#FFD23F"),
         ("#FF4F1A", "#140A05", "#FFFFFF")]

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:#140F2D}
#root{position:relative;width:1080px;height:1920px;overflow:hidden}
.s{position:absolute;inset:0;overflow:hidden}
.m{position:absolute;inset:0;transform-origin:50% 80%;animation:drift 3.6s linear both}
.b{position:absolute}
.b0{left:-60px;width:1200px;height:300px;bottom:330px;transform-origin:0 50%;
 animation:sweep .45s cubic-bezier(.2,.9,.2,1) both}
.b1{width:900px;height:900px;border-radius:50%;right:-240px;bottom:-60px;
 animation:grow .5s cubic-bezier(.2,1.1,.3,1) both}
.b2{left:0;width:1080px;height:760px;bottom:0;transform-origin:50% 100%;
 animation:rise .4s cubic-bezier(.2,.9,.2,1) both}
.b3{width:760px;height:760px;left:-200px;bottom:-40px;
 animation:spin .5s cubic-bezier(.2,.9,.2,1) both}
.t{position:absolute;left:96px;width:820px;top:300px;font-family:"Archivo Black";
 line-height:1.02;letter-spacing:-.02em;overflow-wrap:anywhere}
.w{display:inline-block;animation:slam .32s cubic-bezier(.16,1.2,.3,1) both}
.k{position:absolute;left:96px;width:800px;top:1130px;font-family:Inter;font-weight:700;
 font-size:46px;line-height:1.25}
.go{position:absolute;left:96px;top:930px;max-width:800px;padding:30px 40px;
 font-family:"Archivo Black";line-height:1.05;
 animation:slam .4s cubic-bezier(.16,1.2,.3,1) .5s both}
@keyframes slam{from{opacity:0;transform:translateY(70px) scale(1.12)}
 to{opacity:1;transform:none}}
@keyframes drift{from{transform:scale(1)}to{transform:scale(1.1)}}
@keyframes grow{from{transform:scale(0)}to{transform:scale(1)}}
@keyframes rise{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes spin{from{transform:rotate(-60deg) scale(0)}to{transform:rotate(18deg) scale(1)}}
@keyframes sweep{from{transform:rotate(-7deg) scaleX(0)}to{transform:rotate(-7deg) scaleX(1)}}
"""


def scenes(o: dict, words: dict) -> list[dict]:
    """The cuts, in order, with how long each holds (long enough to read its words)."""
    rows = [("hook", words["hook"]), ("what", words["what"]),
            *[("point", p) for p in words["points"]], ("who", words["who"])]
    out, at = [], 0.0
    for kind, text in rows:
        secs = round(min(3.4, max(1.5, 0.6 + 0.24 * len(text.split()))), 1)
        out.append({"kind": kind, "text": text, "start": round(at, 1), "secs": secs})
        at += secs
    out.append({"kind": "cta", "text": o["name"], "start": round(at, 1), "secs": 3.4})
    return out


def seconds(o: dict, words: dict) -> float:
    last = scenes(o, words)[-1]
    return round(last["start"] + last["secs"], 1)


def compose(o: dict, words: dict) -> str:
    """The whole page. Every word is escaped; there is no script and no outside address."""
    body = []
    for i, s in enumerate(scenes(o, words)):
        ground, ink, block = LOOKS[i % len(LOOKS)]
        text = s["text"]
        shape = 0 if s["kind"] == "cta" else i % 4
        inner = [f'<div class="m"><div class="b b{shape}" style="background:{block}"></div>'
                 "</div>"]
        if s["kind"] == "cta":
            name = _clip(text, 60)
            go = words["cta"] + (f": {_host(o['link'])}" if o.get("link") else "")
            gsize = max(26, min(64, int(720 / max(_wide(x) for x in go.split()))))
            inner.append(f'<div class="t" style="font-size:{_size(name, 820, 520, 180)}px">'
                         f"{_words(name)}</div>")
            inner.append(f'<div class="go" style="background:{ink};color:{ground};'
                         f'font-size:{gsize}px">{html.escape(go)}</div>')
            small = " ".join(x for x in (o.get("price") or "", DISCLAIMER if o.get("trading")
                                         else "") if x)
            if small:
                fs = 46 if len(small) < 40 else 30
                inner.append(f'<div class="k" style="font-size:{fs}px">'
                             f"{html.escape(small)}</div>")
        else:
            cap = {"hook": 200, "point": 210}.get(s["kind"], 160)
            inner.append(f'<div class="t" style="font-size:{_size(text, 820, 860, cap)}px">'
                         f"{_words(text)}</div>")
        body.append(f'<section id="s{i}" class="clip s" data-start="{s["start"]}" '
                    f'data-duration="{s["secs"]}" data-track-index="0" '
                    f'style="background:{ground};color:{ink}">{"".join(inner)}</section>')
    return (f'<!doctype html><html lang="en"><head><meta charset="UTF-8">'
            f'<meta name="viewport" content="width={W}, height={H}">'
            f"<title>{html.escape(o['name'])}</title><style>{CSS}</style></head><body>"
            f'<div id="root" data-composition-id="main" data-start="0" '
            f'data-duration="{seconds(o, words)}" data-width="{W}" data-height="{H}" '
            f'data-fps="{FPS}">{"".join(body)}</div></body></html>')


# --- the render -----------------------------------------------------------------------------

def render(page: str, timeout_s: float | None = None) -> bytes:
    """The page as MP4 bytes. The whole process group is killed when time runs out."""
    exe = binary()
    if exe is None or browser() is None:
        raise Refused("HyperFrames isn't on this server")
    limit = timeout_s or float(os.environ.get("MOTION_TIMEOUT_SECONDS", "600"))
    with tempfile.TemporaryDirectory(prefix="motion-") as home:
        proj = Path(home) / "video"
        proj.mkdir()
        (proj / "index.html").write_text(page, encoding="utf-8")
        out = Path(home) / "out.mp4"
        cmd = [exe, "render", str(proj), "--output", str(out), "--fps", str(FPS),
               "--workers", "1", "--sdr", "--no-browser-gpu", "--quiet",
               "--refuse-outside-files"]
        p = subprocess.Popen(cmd, cwd=proj, env=_env(home), stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            log, _ = p.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            raise Refused(f"the render took longer than {limit:.0f} seconds") from None
        if p.returncode != 0 or not out.is_file():
            tail = log.decode("utf-8", "replace").strip()[-500:]
            raise Refused(f"HyperFrames couldn't make the video: {tail}")
        data = out.read_bytes()
    if data[4:8] != b"ftyp":
        raise Refused("HyperFrames didn't return an MP4")
    if len(data) > MAX_BYTES:
        raise Refused("the video came out too big to keep")
    return data


# --- the job --------------------------------------------------------------------------------

def request(db, tenant_id, user_id, o: dict) -> str:
    """Queue one motion video for an offer that has none: "queued", "there" or "off"."""
    from sqlalchemy import select

    from . import offer_pipeline as op
    from .models import ContentItem, Task
    from .runs import create_run

    if not installed():
        return "off"
    if db.scalar(select(ContentItem.id).where(
            ContentItem.tenant_id == tenant_id,
            ContentItem.title == op.title(o, PIECE)).limit(1)):
        return "there"
    tries = db.scalars(select(Task).where(
        Task.tenant_id == tenant_id, Task.kind == "motion_video",
        Task.input["offer_id"].as_string() == o["id"])).all()
    if any(t.status in ("queued", "running") for t in tries):
        return "queued"
    b = op._business(db, tenant_id, o)
    create_run(db, tenant_id, user_id, {
        "type": "BUILD", "objective": f"Motion video: {o['name'][:150]}",
        "idempotency_key": f"motion-{o['id']}-{len(tries)}",
        "business_id": b.id if b else None},
        first_task={"kind": "motion_video", "title": "Make a motion video", "tool_scope": [],
                    "input": {"offer_id": o["id"]}})
    return "queued"


def motion_handler(ctx):
    """Words (Claude, or the template), one render, one held draft in Preview. $0 beyond the
    one short model call; nothing is posted."""
    from . import offer_pipeline as op
    from . import playbooks
    from .models import Artifact, ContentItem, RunEvent
    from .models_ai.base import ModelRequest
    from .worker import NonRetryableError, TaskResult

    with ctx.db_session() as db:
        try:
            o = op.get(db, ctx.tenant_id, str((ctx.input or {}).get("offer_id") or ""))
        except LookupError:
            raise NonRetryableError("that offer was removed") from None
        b = op._business(db, ctx.tenant_id, o)
        business_id = b.id if b else None
        db.rollback()
    system, user = ask(o, playbooks.block("ad-creative"))
    resp = ctx.call_model("fast", ModelRequest(system=system, user=user, max_tokens=1500,
                                               json_schema=SCHEMA))
    words, why = ((template_words(o), "Claude isn't connected") if resp.mode != "live"
                  else read_words(resp.text, o))
    try:
        data = render(compose(o, words))
    except Refused as e:
        raise NonRetryableError(str(e)) from None
    key, sha, size = ctx.artifacts.put(ctx.tenant_id, data)
    secs = seconds(o, words)
    by = "the offer's own words" if why else "Claude"
    script = "\n".join([words["hook"], words["what"], *words["points"], words["who"],
                        f"{words['cta']} {o.get('link') or ''}".strip()]
                       + ([DISCLAIMER] if o.get("trading") else []))
    with ctx.db_session() as db:
        art = Artifact(tenant_id=ctx.tenant_id, run_id=ctx.run_id, task_id=ctx.task_id,
                       kind="video", content_type="video/mp4", size_bytes=size, sha256=sha,
                       storage_key=key, meta={"type": "motion_video", "offer": o["id"],
                                              "seconds": secs, "words_by": by,
                                              "maker": f"HyperFrames {VERSION}"})
        db.add(art)
        db.flush()
        c = ContentItem(
            tenant_id=ctx.tenant_id, business_id=business_id, run_id=ctx.run_id,
            channel="tiktok", kind="video", title=op.title(o, PIECE), body=script,
            hashtags=[], status="in_review",
            assets=[{"kind": "video", "artifact_id": str(art.id), "url": None,
                     "rights": "generated", "mock": False,
                     "proof": f"HyperFrames {VERSION}, made on Jackson's server"}],
            review={"passed": False, "template": bool(why), "team": "marketing",
                    "agent": PIECE, "offer": o["id"], "tag": TAG, "held": HELD,
                    "note": f"Words by {by}" + (f" ({why})" if why else "")
                    + f". {secs:.0f} seconds, no sound: add a sound when you post it."})
        db.add(c)
        db.flush()
        out = {"content_id": str(c.id), "artifact_id": str(art.id), "seconds": secs,
               "bytes": size, "words_by": by, "why_template": why, "cost_cents": 0,
               "summary": f"motion video for '{o['name'][:60]}' ({secs:.0f} s) in Preview"}
        db.add(RunEvent(tenant_id=ctx.tenant_id, run_id=ctx.run_id, type="video.generated",
                        data=out))
        db.commit()
    return TaskResult(out)


def selftest() -> int:
    """`python -m jackson_api.motion_video`: one real render on this machine."""
    if not installed():
        print(f"motion video: not installed (program {binary()}, browser {browser()})")
        return 1
    o = {"name": "Make It Command", "price": "", "link": "https://www.makeitcommand.com",
         "audience": "local businesses", "what": "Websites, booking and simple AI tools",
         "trading": False}
    words = template_words(o)
    data = render(compose(o, words))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_bytes(data)
    print(f"motion video: ok, {len(data)} bytes, {seconds(o, words)} seconds")
    return 0


if __name__ == "__main__":
    raise SystemExit(selftest())
