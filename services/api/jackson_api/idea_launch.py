"""Idea to Launch (ADR-215): one loop from an idea to a running, capped launch.

Steady types an idea (or asks Jackson to find one). Jackson answers on one page:
  1. the Launch Plan: what he builds and runs, the daily loop, cost per month and per unit
     (estimates, with their source), risks and platform rules, and a kill rule;
  2. the Needs List: every account to create, key to get and thing to buy, each with why,
     provider, exact URL, plan and monthly cost, numbered steps, where the value goes
     (the exact Railway variable name; there is no in-app key field) and a status:
     Not started, Steady says done, Verified (or Failed, with the fix in plain words).
When Steady taps Done on a row, Jackson runs a read-only live check (it spends nothing).
When every REQUIRED row is Verified, one approval card shows the scope, the daily and
monthly spend caps and what goes live first. Steady approves once: the plan becomes an
approved Launch (the existing ADR-019/105 object) and the daily loop runs under it.

Rules kept here:
- Steady creates every account and enters every key himself. A key is never asked for,
  received, stored or shown: a row only says whether its variable NAME is set.
- The one text a row accepts (a public handle, a page URL, an affiliate tracking ID) is
  refused when it looks like a key.
- Nothing is posted, sent, charged or published from here. Approval starts a Launch whose
  posts still wait for Preview (no channel is ticked for auto-posting).
- Costs are ESTIMATES with a source. Results come from real launch metrics only.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select

from .flip import Refused
from .models import AuditEvent, Business, Launch, MemoryRecord, Opportunity

log = logging.getLogger(__name__)

KEY = "launchkit:"
STATUSES = ("not_started", "steady_done", "verified", "failed")
LABEL = {"not_started": "Not started", "steady_done": "Steady says done",
         "verified": "Verified", "failed": "Failed"}
KINDS = ("account", "key", "purchase")
MAX_IDEA = 2000
MAX_SETUP = 6  # ADR-218: the wizard asks for at most six required steps
RAILWAY_STEPS = [
    "Open railway.com, then your project, then the jaxon-core service, then Variables.",
    "Press New Variable. Paste the NAME exactly as shown here, then paste your value.",
    "Press Deploy (or Apply changes) and wait about 2 minutes until it says Active.",
    "Come back to this page and press Done on this row. Jackson checks it.",
]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- read-only checks ------------------------------------------------------------------------
# Each takes (row, kit) and returns (ok, message). None of them spends money or posts.

def _check_connector(row: dict, kit: dict) -> tuple[bool, str]:
    from . import connections as C

    cid = row["check"]["connector"]
    if cid not in READONLY_CONNECTORS:
        return False, "Jackson has no read-only check for this one yet"
    c = C.BY_ID[cid]
    miss = C.missing(c)
    if miss:
        return False, (f"{', '.join(miss)} isn't set in Railway yet. Add it (name exactly as "
                       "shown), press Deploy, wait until Active, then press Done again.")
    if cid == "email":  # the Resend Test sends one email; this check only reads
        try:
            C.check_resend_readonly()
        except Exception as e:  # noqa: BLE001
            return False, C.mask_all(str(e))
        return True, "Resend accepted the key (nothing sent)"
    res = C.run_test(c, {})
    if res.get("ok"):
        bits = [f"{k}: {v}" for k, v in (res.get("result") or {}).items()
                if v not in (None, "") and k != "warning"]
        warn = (res.get("result") or {}).get("warning")
        return (not warn), (warn or ("Connected. " + "; ".join(bits[:3])).strip())
    return False, f"{c.name} said no: {res.get('error')}. {row.get('fix') or ''}".strip()


def _check_uploadpost_profile(row: dict, kit: dict) -> tuple[bool, str]:
    """Is a TikTok account linked to the Upload-Post profile Jackson posts with? GET only."""
    import httpx

    from . import connections as C

    key, user = os.environ.get("UPLOADPOST_API_KEY"), os.environ.get("UPLOADPOST_USER")
    platform = row["check"].get("platform", "tiktok")
    if not key or not user:
        return False, ("Connect Upload-Post first (UPLOADPOST_API_KEY and UPLOADPOST_USER in "
                       f"Railway). Jackson reads the {platform} link from there.")
    try:
        with C._new_client() as c:
            r = c.get("https://api.upload-post.com/api/uploadposts/users",
                      headers={"Authorization": f"Apikey {key}"})
    except httpx.HTTPError as e:
        return False, C.mask_all(f"couldn't reach Upload-Post: {e}")
    body = C._json(r)
    if r.status_code != 200:
        return False, f"Upload-Post refused the request: {C._msg(body, r)}"
    profiles = body.get("profiles") or body.get("users") or []
    prof = next((p for p in profiles if isinstance(p, dict) and str(
        p.get("username") or p.get("name") or "") == user), None)
    if prof is None:
        return False, (f"Upload-Post has no profile named {user}. In Upload-Post open Manage "
                       "Users and check the name matches UPLOADPOST_USER exactly.")
    linked = (prof.get("social_accounts") or {}).get(platform)
    if not linked:
        return False, (f"No {platform} account is linked to the Upload-Post profile {user} "
                       f"yet. In Upload-Post, Manage Users, press Connect next to {platform}, "
                       "sign in with the character's account, then press Done again.")
    handle = linked.get("handle") or linked.get("username") if isinstance(linked, dict) else None
    return True, f"{platform} is linked to Upload-Post" + (f" (@{handle})" if handle else "")


def _check_url(row: dict, kit: dict) -> tuple[bool, str]:
    import httpx

    from . import connections as C

    url = (row.get("value") or "").strip()
    if not re.match(r"^https://[^\s/]+\.[^\s]+$", url):
        return False, "Type the page's full address, starting with https://"
    try:
        with C._new_client() as c:
            r = c.get(url, follow_redirects=True)
    except httpx.HTTPError as e:
        return False, f"couldn't open {url}: {e}"
    if r.status_code >= 400:
        return False, f"{url} answered {r.status_code}. Check the address and that it's public."
    return True, f"{url} is live (it answered {r.status_code})"


def _check_format(row: dict, kit: dict) -> tuple[bool, str]:
    rx, what = row["check"]["regex"], row["check"].get("what", "the value")
    v = (row.get("value") or "").strip()
    if not v:
        return False, f"Type {what} in the box, then press Done."
    if not re.fullmatch(rx, v):
        return False, f"That doesn't look like {what} ({row['check'].get('example', '')})."
    return True, (f"{what} looks right. {row['check'].get('limit', '')}").strip()


CHECKS: dict[str, Callable[[dict, dict], tuple[bool, str]]] = {
    "connector": _check_connector, "uploadpost_profile": _check_uploadpost_profile,
    "url": _check_url, "format": _check_format,
}
# Connector tests that only read (ADR-087/151). email uses check_resend_readonly instead.
READONLY_CONNECTORS = {"social", "video", "voice", "models", "research", "whop", "shopify",
                       "firecrawl", "email"}


# --- needs rows -------------------------------------------------------------------------------

def need(key: str, kind: str, title: str, why: str, provider: str, url: str, plan: str,
         monthly_usd: tuple[float, float] | None, steps: list[str], *, railway=(),
         check: dict | None = None, required: bool = True, value_label: str | None = None,
         source: str | None = None, fix: str | None = None) -> dict:
    """One Needs List row. monthly_usd is an ESTIMATE range (low, high) with its source."""
    assert kind in KINDS
    return {"key": key, "kind": kind, "title": title, "why": why, "provider": provider,
            "url": url, "plan": plan, "monthly_usd": list(monthly_usd) if monthly_usd else None,
            "cost_source": source, "steps": steps, "railway": list(railway),
            "goes_to": ("Railway variables: " + ", ".join(railway)) if railway else (
                "nothing to paste: you keep this login" if not value_label else
                f"type {value_label} on this row (it's public, not a key)"),
            "check": check or {"kind": "none"}, "required": required,
            "value_label": value_label, "fix": fix,
            "status": "not_started", "value": None, "last_check": None}


def connector_need(cid: str, *, required=True) -> dict:
    """A row for a connection Jackson already knows (ADR-151 guides where they exist)."""
    from . import connections as C
    from .setup_guides import GUIDES

    c = C.BY_ID[cid]
    g = GUIDES.get(cid)
    steps = []
    if g:
        steps += [f"{v['where']}" for v in g["vars"].values() if not v.get("optional")]
    else:
        steps.append(f"Sign in to the provider's dashboard and create an API key for "
                     f"{c.name}.")
    steps += RAILWAY_STEPS
    return need(f"connect-{cid}", "key", f"Connect {c.name}", c.without or "", c.name,
                (next((v["link"] for v in g["vars"].values() if v.get("link")), "") if g
                 else ""), "", None, steps, railway=c.needs,
                check={"kind": "connector", "connector": cid}, required=required)


def _railway_state(row: dict) -> list[dict]:
    return [{"name": n, "set": bool(os.environ.get(n))} for n in row.get("railway") or []]


# --- storage (MemoryRecord, superseded on every change, like re_market / pilot) ------------

def _row(db, tenant_id, kid):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{KEY}{kid}",
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def load(db, tenant_id, kid) -> dict | None:
    r = _row(db, tenant_id, kid)
    return json.loads(r.content) if r is not None else None


def _write(db, tenant_id, user_id, kit: dict) -> None:
    old = _row(db, tenant_id, kit["id"])
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{KEY}{kit['id']}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(kit),
                        supersedes_id=old.id if old is not None else None))
    db.flush()


def all_kits(db, tenant_id) -> list[dict]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).all()
    return [json.loads(r.content) for r in rows]


def _audit(db, tenant_id, user_id, action, kid, **data):
    from .governance import audit

    audit(db, tenant_id, user_id, f"launchkit.{action}", "LaunchKit", uuid.UUID(kid), **data)


# --- playbooks --------------------------------------------------------------------------------

def playbook_for(text: str):
    """Which playbook answers an idea: a specific one (ADR-216 AI influencer) or the
    general one built from the department the idea belongs to."""
    from . import ai_influencer
    from .lines import BY_KEY, line_of_text

    if ai_influencer.matches(text):
        return ai_influencer
    ln, _ = line_of_text(text)
    return _General(ln or BY_KEY["rnd"])


class _General:
    """The plan for any idea without its own playbook: the department's playbook, rules and
    connections, honest about what Jackson hasn't researched yet."""

    KIND = "general"

    def __init__(self, line):
        self.line = line

    def plan(self, idea: str) -> dict:
        ln = self.line
        cap = (ln.launch or {}).get("budget_monthly_cents")
        return {
            "kind": self.KIND, "department": ln.name,
            "builds": [f"{ln.name}: {ln.summary}"],
            "runs": list(ln.playbook),
            "daily_loop": ["Research what's working (cited sources).",
                           "Draft today's work; each piece waits for your Preview.",
                           "Measure yesterday's results (real numbers only).",
                           "Report in the morning brief."],
            "cost": {"monthly_usd": [0, round(cap / 100)] if cap else None,
                     "basis": "the department's default monthly cap, not a measured cost"
                     if cap else "not estimated yet: Jackson researches it in step 1",
                     "per_unit": None},
            "risks": list(ln.rules),
            "platform_rules": [],
            "kill_rule": {"zero_sales_after_days": 30,
                          "words": "Stop if there is no sale or signup after 30 days, or "
                                   "spend reaches the cap first."},
            "first_live": "The first piece of work, waiting in Preview for your tap.",
            "channels": list(((ln.launch or {}).get("channels") or {}).get(
                "social_accounts") or []),
            "steps": [{"kind": "research", "title": f"Research: {idea[:120]}",
                       "params": {"terms": [idea[:100]]}}],
            "note": "Jackson has no researched playbook for this kind of idea yet: step 1 is "
                    "research, and the plan is filled in from what it finds.",
        }

    def needs(self) -> list[dict]:
        from . import connections as C

        return [connector_need(cid) for cid in ["models", *self.line.connectors]
                if cid in C.BY_ID and cid in READONLY_CONNECTORS][:8]


# --- the kit ----------------------------------------------------------------------------------

def _business(db, tenant_id, line_key: str, title: str):
    b = db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                         Business.line == line_key).limit(1))
    if b is None:
        b = Business(tenant_id=tenant_id, name=title[:200], kind=line_key, line=line_key,
                     description=f"Created by Idea to Launch for: {title}"[:2000])
        db.add(b)
        db.flush()
    return b


def create(db, tenant_id, user_id, idea: str, *, opp: Opportunity | None = None,
           source="steady") -> dict:
    """Jackson's answer to an idea: a Launch Plan and a Needs List, saved as a kit."""
    from . import connections as C
    from .opportunities import upsert

    idea = (idea or "").strip()
    if len(idea) < 8:
        raise Refused("tell Jackson a bit more about the idea (one or two sentences)")
    if len(idea) > MAX_IDEA:
        raise Refused(f"keep the idea under {MAX_IDEA} characters")
    if C.looks_like_secret(idea):
        raise Refused("that looks like a key or password: never type keys here. Keys go "
                      "into Railway variables only.")
    pb = playbook_for(idea)
    plan = pb.plan(idea)
    title = plan.get("title") or idea.split("\n")[0][:120]
    line_key = getattr(pb, "LINE", None) or pb.line.key
    if opp is None:
        opp, _ = upsert(db, tenant_id=tenant_id, title=title, signals=[], summary=idea,
                        category=line_key, created_by="owner", source_ref="idea-to-launch")
    kid = str(opp.id)
    old = load(db, tenant_id, kid)
    if old and (old.get("status") in ("approved", "running", "setup") or old.get("standing")):
        raise Refused("this idea is already launched: open it from Ideas")
    # the step plan the existing propose/execute path reads (ADR-083)
    opp.scores = {**(opp.scores or {}), "plan": {
        "budget_usd": (plan["cost"]["monthly_usd"] or [0, 0])[1],
        "days": 30, "steps": plan["steps"]}, "launchkit": True}
    kit = {"id": kid, "title": title, "idea": idea, "source": source,
           "playbook": plan["kind"], "line": line_key, "plan": plan,
           "needs": _cap(pb.needs()), "status": "needs", "launch_id": None, "approved": None,
           "created_at": _now()}
    _write(db, tenant_id, user_id, kit)
    _audit(db, tenant_id, user_id, "created", kid, source=source, playbook=plan["kind"],
           needs=len(kit["needs"]))
    return view(db, tenant_id, kit)


def from_idea(db, tenant_id, user_id, opp_id) -> dict:
    o = db.get(Opportunity, opp_id)
    if o is None or o.tenant_id != tenant_id:
        raise LookupError("idea not found")
    if o.category == "realestate":
        raise Refused("real estate ideas are research only")
    text = f"{o.title}. {o.summary or ''}".strip()
    return create(db, tenant_id, user_id, text, opp=o, source="jackson")


def _cap(rows: list[dict]) -> list[dict]:
    """ADR-218: at most MAX_SETUP required steps; any more become optional."""
    n = 0
    for r in rows:
        if r["required"]:
            n += 1
            if n > MAX_SETUP:
                r["required"] = False
    return rows


def wizard(kit: dict) -> dict:
    """ADR-218: ONE setup step at a time: 'Setup 2 of 6', or the building message."""
    steps = setup_steps(kit)
    total = len(steps)
    done = sum(r["status"] == "verified" for r in steps)
    cur = next((r for r in steps if r["status"] != "verified"), None)
    if cur is None:
        msg = kit.get("building") or ("Setup is complete. Approve once and Jackson starts."
                                      if not kit.get("standing") else READY_TO_RUN)
        return {"done": done, "total": total, "complete": True, "message": msg}
    return {"done": done, "total": total, "complete": False,
            "n": steps.index(cur) + 1, "label": f"Setup {steps.index(cur) + 1} of {total}",
            "key": cur["key"]}


def _find(kit: dict, key: str) -> dict:
    for r in kit["needs"]:
        if r["key"] == key:
            return r
    raise LookupError("no such row on this Needs List")


POLICY = {  # ADR-219: what one standing approval allows Jackson to do on his own
    "ai_label": True, "ftc_disclosure": True, "no_income_claims": True,
    "no_testimonials": True, "no_ownership_claims": True,
    "banned_topics": ["finance and investing advice", "medical or health claims",
                      "politics", "explicit content"],
    "posting": "Posts go out in weekly batches you approve in Preview (one tap a week).",
    "interrupts": ["spend would pass a cap", "a new kind of claim the rules can't clear",
                   "a reply or DM to a real person", "anything that moves money or changes "
                   "an account"],
}
BUILDING = "Building your business now. Check back tomorrow."
READY_TO_RUN = "Setup is complete. Tap Run it on the CEO board to start."


def _uid(who):
    return getattr(who, "user_id", who)


def mark_done(db, tenant_id, writer, kid, key, value: str | None = None) -> dict:
    """Steady says a row is done. Jackson checks it right away (read-only)."""
    from . import connections as C

    kit = load(db, tenant_id, kid)
    if kit is None:
        raise LookupError("no such launch plan")
    row = _find(kit, key)
    if value is not None:
        value = value.strip()[:300]
        if C.looks_like_secret(value):
            raise Refused("that looks like a key or password. Never type keys here: paste "
                          "them into the Railway variable this row names.")
        if not row.get("value_label"):
            raise Refused("this row takes no text: just press Done")
        row["value"] = value
    row["status"] = "steady_done"
    _audit(db, tenant_id, _uid(writer), "need_done", kid, row=key)
    _verify(kit, row)
    _audit(db, tenant_id, _uid(writer), "need_verified" if row["status"] == "verified"
           else "need_failed", kid, row=key, message=row["last_check"]["message"])
    return _settle(db, tenant_id, writer, kit)


def recheck(db, tenant_id, writer, kid, key) -> dict:
    kit = load(db, tenant_id, kid)
    if kit is None:
        raise LookupError("no such launch plan")
    row = _find(kit, key)
    if row["status"] == "not_started":
        raise Refused("press Done first, when you've finished the steps")
    _verify(kit, row)
    _audit(db, tenant_id, _uid(writer), "need_rechecked", kid, row=key,
           ok=row["status"] == "verified")
    return _settle(db, tenant_id, writer, kit)


def undo(db, tenant_id, writer, kid, key) -> dict:
    kit = load(db, tenant_id, kid)
    if kit is None:
        raise LookupError("no such launch plan")
    row = _find(kit, key)
    row.update(status="not_started", last_check=None, value=None)
    _audit(db, tenant_id, _uid(writer), "need_reset", kid, row=key)
    _refresh_status(kit)
    _write(db, tenant_id, _uid(writer), kit)
    return view(db, tenant_id, kit)


def _settle(db, tenant_id, writer, kit) -> dict:
    """After a check: save it. A green setup no longer starts the launch by itself
    (Steady, Dec 16): it waits on the Jarvis board for his Run it tap (run_now)."""
    _refresh_status(kit)
    _write(db, tenant_id, _uid(writer), kit)
    return view(db, tenant_id, kit)


def _verify(kit: dict, row: dict) -> None:
    kind = (row.get("check") or {}).get("kind", "none")
    fn = CHECKS.get(kind)
    if fn is None:
        ok, msg = False, "Jackson can't check this one by himself yet"
    else:
        try:
            ok, msg = fn(row, kit)
        except Exception as e:  # noqa: BLE001 - shown in plain words, masked
            from . import connections as C

            ok, msg = False, C.mask_all(f"the check failed: {e}")
    row["status"] = "verified" if ok else "failed"
    row["last_check"] = {"ok": ok, "message": msg, "at": _now()}


def _refresh_status(kit: dict) -> None:
    if kit["status"] in ("approved", "running", "setup"):
        return
    kit["status"] = "ready" if ready(kit) else "needs"


def ready(kit: dict) -> bool:
    req = [r for r in kit["needs"] if r["required"]]
    return all(r["status"] == "verified" for r in req)


def setup_steps(kit: dict) -> list[dict]:
    """ADR-218: the wizard's steps: the required rows, in order, at most MAX_SETUP."""
    return [r for r in kit["needs"] if r["required"]][:MAX_SETUP]


def approval_card(kit: dict) -> dict | None:
    """The one standing approval (ADR-219): scope, caps, policy. Given once, up front;
    the launch then waits for his Run it tap on the board (Dec 16)."""
    if kit.get("standing") or kit["status"] in ("approved", "running"):
        return None
    p = kit["plan"]
    caps = p.get("caps") or {}
    return {"scope": p.get("scope") or p["runs"],
            "channels": p.get("channels") or [],
            "daily_cap_usd": caps.get("daily_usd", 5),
            "monthly_cap_usd": caps.get("monthly_usd", (p["cost"]["monthly_usd"] or [0, 50])[1]),
            "first_live": p.get("first_live"),
            "kill_rule": p["kill_rule"]["words"],
            "policy": POLICY,
            "posting": POLICY["posting"],
            "starts": "now" if ready(kit) else "when you tap Run it after setup is green",
            "optional_open": [r["title"] for r in kit["needs"]
                              if not r["required"] and r["status"] != "verified"]}


def approve(db, tenant_id, writer, kid, daily_cap_usd: float, monthly_cap_usd: float) -> dict:
    """Steady's one standing approval: scope, caps and the policy (ADR-219). The approve tap
    starts it now if setup is complete; otherwise it waits for his Run it tap on the board."""
    from .jobs import dispatch
    from .jobs import view as job_view

    kit = load(db, tenant_id, kid)
    if kit is None:
        raise LookupError("no such launch plan")
    if kit.get("standing") or kit["status"] in ("approved", "running"):
        raise Refused("already approved")
    if not (0 < daily_cap_usd <= monthly_cap_usd <= 100_000):
        raise Refused("set a daily cap above $0 and no bigger than the monthly cap")
    kit["standing"] = {"by": str(writer.user_id), "at": _now(), "daily_cap_usd": daily_cap_usd,
                       "monthly_cap_usd": monthly_cap_usd, "policy": POLICY,
                       "scope": kit["plan"].get("scope") or kit["plan"]["runs"]}
    kit["approved"] = {k: kit["standing"][k] for k in ("by", "at", "daily_cap_usd",
                                                       "monthly_cap_usd")}
    _audit(db, tenant_id, writer.user_id, "approved", kid, daily_cap_usd=daily_cap_usd,
           monthly_cap_usd=monthly_cap_usd, standing=True)
    if ready(kit):
        _write(db, tenant_id, writer.user_id, kit)
        return _go(db, tenant_id, writer, kid)
    kit["status"] = "setup"
    run = dispatch(db, tenant_id, writer.user_id, "kit", kid, f"standing approval: "
                   f"{kit['title']}"[:150])  # ADR-217: the yes is a queued job too
    kit["job_run_id"] = str(run.id)
    _write(db, tenant_id, writer.user_id, kit)
    out = view(db, tenant_id, kit)
    out["job"] = job_view(db, tenant_id, run.id)
    db.commit()
    from .db import bind_tenant

    bind_tenant(db, tenant_id)
    return out


def _go(db, tenant_id, writer, kid) -> dict:
    """Setup is green and the standing approval is there: start the Launch (propose +
    approve_proposal, ADR-105; no channel auto-posts) or resume its waiting steps."""
    from .db import bind_tenant
    from .routes_jackson import ProposeIn, propose
    from .routes_launches import Channels, KillRules, Scope, _resume, approve_proposal

    kit = load(db, tenant_id, kid)
    st = kit["standing"]
    pb = playbook_for(kit["idea"])
    b = _business(db, tenant_id, kit["line"], kit["title"])
    if kit.get("launch_id"):  # started by EXECUTE (ADR-217): resume what waited for setup
        la = db.get(Launch, uuid.UUID(kit["launch_id"]))
        run_id = _resume(db, la, writer.user_id, "setup is complete")
        lid = kit["launch_id"]
    else:
        out = propose(tenant_id, uuid.UUID(kid), ProposeIn(business_id=b.id), writer, db)
        bind_tenant(db, tenant_id)
        kr = kit["plan"]["kill_rule"]
        scope = Scope(total_budget_cents=int(round(st["monthly_cap_usd"] * 100)),
                      daily_cap_cents=int(round(st["daily_cap_usd"] * 100)), duration_days=30,
                      channels=Channels(),  # posts go out in Preview-approved weekly batches
                      kill_rules=KillRules(zero_sales_after_days=kr.get(
                          "zero_sales_after_days")))
        la_out = approve_proposal(tenant_id, uuid.UUID(out["id"]), scope, writer, db)
        bind_tenant(db, tenant_id)
        lid, run_id = la_out["id"], la_out.get("run_id")
    kit = load(db, tenant_id, kid)
    kit.update(status="running", launch_id=lid, building=BUILDING, job_run_id=run_id,
               started_at=_now())
    hook = getattr(pb, "on_approved", None)
    if hook is not None and not kit.get("started"):  # ADR-216: persona + first drafts
        kit["started"] = hook(db, tenant_id, writer.user_id, kit, b.id)
    loop = getattr(pb, "on_ready", None)
    if loop is not None:  # ADR-218: the daily loop's first real job
        kit["loop_run_id"] = loop(db, tenant_id, writer.user_id, kit, b.id)
    _write(db, tenant_id, writer.user_id, kit)
    _audit(db, tenant_id, writer.user_id, "started", kid, launch_id=lid,
           daily_cap_usd=st["daily_cap_usd"], monthly_cap_usd=st["monthly_cap_usd"])
    db.commit()
    bind_tenant(db, tenant_id)  # the commit ended the tenant-scoped transaction
    from .jobs import view as job_view

    out = view(db, tenant_id, kit)
    out["job"] = job_view(db, tenant_id, run_id)
    return out


def attach(db, tenant_id, writer, opp, launch_id, daily_cap_usd, monthly_cap_usd) -> dict:
    """ADR-217: approving an idea (EXECUTE) also starts its Launch Plan and Needs flow.
    The launch is already approved; the kit shows the plan and the setup steps, and the
    steps that wait for a connection resume when the last required one is green."""
    kid = str(opp.id)
    kit = load(db, tenant_id, kid)
    if kit is None:
        text = f"{opp.title}. {opp.summary or ''}".strip()
        pb = playbook_for(text)
        plan = pb.plan(text)
        kit = {"id": kid, "title": opp.title[:120], "idea": text, "source": "jackson",
               "playbook": plan["kind"], "line": opp.category or plan.get("line", "rnd"),
               "plan": plan, "needs": _cap(pb.needs()), "created_at": _now()}
        _audit(db, tenant_id, writer.user_id, "created", kid, source="execute",
               playbook=plan["kind"], needs=len(kit["needs"]))
    kit.update(status="running", launch_id=str(launch_id),
               building=BUILDING if ready(kit) else None,
               standing={"by": str(writer.user_id), "at": _now(), "policy": POLICY,
                         "daily_cap_usd": daily_cap_usd, "monthly_cap_usd": monthly_cap_usd,
                         "scope": kit["plan"].get("scope") or kit["plan"]["runs"]})
    _write(db, tenant_id, writer.user_id, kit)
    return {"id": kid, "setup_left": sum(r["required"] and r["status"] != "verified"
                                         for r in kit["needs"])}


def report(db, tenant_id, kit: dict) -> dict | None:
    """The weekly report: real numbers from the Launch only (nothing estimated here)."""
    from .launches import metrics
    from .models import ContentItem

    if not kit.get("launch_id"):
        return None
    la = db.get(Launch, uuid.UUID(kit["launch_id"]))
    if la is None:
        return None
    m = metrics(db, la)
    started = kit.get("started") or {}
    ids = [uuid.UUID(i) for i in started.get("content_ids") or []]
    counts = {"waiting_preview": 0, "published": 0, "draft": 0}
    for c in db.scalars(select(ContentItem).where(ContentItem.id.in_(ids))) if ids else []:
        k = ("published" if c.status == "published" else "waiting_preview" if c.status in (
            "in_review", "approved", "scheduled") else "draft")
        counts[k] += 1
    return {"launch_status": la.status, "days_running": m["days_running"],
            "days_left": m["days_left"], "spend_usd": m["spend_cents"] / 100,
            "spend_today_usd": m["spend_today_cents"] / 100,
            "budget_left_usd": m["budget_left_cents"] / 100, "sales": m["sales"],
            "revenue_usd": m["revenue_cents"] / 100, "posts": counts,
            "note": "Real numbers from the launch ledger and posts. Followers and views show "
                    "once follower analytics is LIVE."}


# --- ADR-240: Jackson checks the hands that are already connected, by himself ------------
# The Dec 11 EXECUTE launch stalled because every setup row waited for a Done tap, though
# most keys were already in Railway. Rows Jackson can check read-only, whose Railway
# variables are all set, are now checked by the worker every KIT_SWEEP_SECONDS. A failed
# check is retried at most every AUTO_RETRY_MIN minutes. Nothing here posts, sends, spends
# or opens an account: the same read-only checks as the Done button.

AUTO_KINDS = {"connector", "uploadpost_profile"}
AUTO_RETRY_MIN = 30
UPLOADPOST_VARS = ("UPLOADPOST_API_KEY", "UPLOADPOST_USER")


def _auto_vars(row: dict) -> list[str]:
    kind = (row.get("check") or {}).get("kind")
    if kind == "uploadpost_profile":
        return list(row.get("railway") or UPLOADPOST_VARS)
    if kind == "connector" and row["check"].get("connector") in READONLY_CONNECTORS:
        return list(row.get("railway") or [])
    return []


def auto_check(kit: dict, now: datetime | None = None) -> list[str]:
    """Check every row Jackson can check alone. Returns the keys that turned green.
    A row Steady never touched stays 'not_started' if its check fails (the reason is kept
    on last_check), so the setup list never shows red for something he hasn't done."""
    now = now or datetime.now(UTC)
    turned = []
    for row in kit.get("needs") or []:
        if row["status"] == "verified":
            continue
        names = _auto_vars(row)
        if not names or not all(os.environ.get(n) for n in names):
            continue
        last = (row.get("last_check") or {}).get("at")
        if last and (now - datetime.fromisoformat(last)).total_seconds() < AUTO_RETRY_MIN * 60:
            continue
        before = row["status"]
        _verify(kit, row)
        row["last_check"]["auto"] = True
        if row["status"] == "verified":
            row["auto"] = True
            turned.append(row["key"])
        elif before == "not_started":
            row["status"] = "not_started"
    return turned


def _writer_for(kit: dict):
    """Who the sweep acts as: the person who gave the standing approval. Only the owner
    can give one (approve and EXECUTE are owner-only), so this acts on the owner's yes,
    inside the scope and caps they set. Without a standing approval nothing starts."""
    from types import SimpleNamespace

    by = (kit.get("standing") or {}).get("by")
    return SimpleNamespace(user_id=uuid.UUID(by), role="owner") if by else None


def sweep(maker, now: datetime | None = None, only: list | None = None) -> list[dict]:
    """Auto-check open kits and turn rows green whose keys are in Railway. It never starts
    or resumes a launch (Steady, Dec 16: nothing starts by itself): a kit whose setup turns
    green waits on the Jarvis board for his Run it tap. One transaction per tenant; a stopped
    tenant (Global Stop) is skipped. Returns what changed."""
    from .db import bind_tenant
    from .models import Tenant

    with maker() as db:
        q = select(Tenant.id).where(Tenant.stopped_at.is_(None))
        if only is not None:
            q = q.where(Tenant.id.in_(only))
        tids = list(db.scalars(q))
    out = []
    for tid in tids:
        with maker() as db:
            bind_tenant(db, tid)
            for kit in all_kits(db, tid):
                if kit.get("status") not in ("needs", "ready", "setup", "running"):
                    continue
                if ready(kit):
                    continue
                try:
                    before = json.dumps(kit["needs"], sort_keys=True)
                    turned = auto_check(kit, now)
                    if json.dumps(kit["needs"], sort_keys=True) == before:
                        continue
                    w = _writer_for(kit)
                    for key in turned:
                        _audit(db, tid, _uid(w) if w else None, "need_verified", kit["id"],
                               row=key, auto=True)
                    _refresh_status(kit)
                    _write(db, tid, None, kit)  # keeps check times (retry pacing)
                    db.commit()
                    bind_tenant(db, tid)
                    if turned:
                        out.append({"kit": kit["id"], "tenant": str(tid), "verified": turned,
                                    "started": False, "ready": ready(kit)})
                except Exception:  # noqa: BLE001 - one bad kit never stops the others
                    log.exception("kit sweep failed for %s", kit["id"])
                    db.rollback()
                    bind_tenant(db, tid)
    return out


def run_now(db, tenant_id, writer, kid: str) -> dict:
    """Steady's Run it tap on the Jarvis board: start (or resume) a launch whose setup is
    green, under the standing approval and caps he already gave. Owner only."""
    kit = load(db, tenant_id, kid)
    if kit is None:
        raise LookupError("launch not found")
    if not kit.get("standing"):
        raise Refused("approve this idea first (Ideas, EXECUTE) so it has caps")
    if kit.get("building"):
        raise Refused("it is already running")
    if kit.get("status") not in ("needs", "ready", "setup", "running"):
        raise Refused(f"this launch is {kit.get('status')}")
    left = [r["title"] for r in kit["needs"] if r["required"] and r["status"] != "verified"]
    if left:
        raise Refused("still waiting on: " + "; ".join(left))
    _audit(db, tenant_id, _uid(writer), "run_tapped", kid)
    return _go(db, tenant_id, writer, kid)


SWEEP_SECONDS = float(os.environ.get("KIT_SWEEP_SECONDS", "600"))
SWEEP_FIRST_DELAY = float(os.environ.get("KIT_SWEEP_FIRST_DELAY", "90"))
SWEEP_STATE: dict = {"on": False, "last_check": None, "last_changed": []}
_sweep_thread = None
_sweep_stop = None


def start_sweep() -> bool:
    """Start the kit sweep once per API process (it runs as the app role, like the
    autopilot: starting a Launch needs the same rights as Steady's Done tap)."""
    global _sweep_thread, _sweep_stop
    import threading

    from .simple import enabled

    if not enabled() or (_sweep_thread and _sweep_thread.is_alive()):
        return False
    from .db import make_sessionmaker
    from .settings import load_settings

    url = load_settings().database_url
    if not url:
        return False
    maker = make_sessionmaker(url)
    _sweep_stop = threading.Event()

    def loop():
        if _sweep_stop.wait(SWEEP_FIRST_DELAY):
            return
        while not _sweep_stop.is_set():
            try:
                changed = sweep(maker)
                SWEEP_STATE.update(last_check=_now(), last_changed=changed)
                for c in changed:
                    log.warning("launch kit %s: verified %s%s", c["kit"],
                                ", ".join(c["verified"]) or "nothing new",
                                "; started" if c["started"] else "")
            except Exception:  # noqa: BLE001 - a missed check waits for the next one
                log.exception("kit sweep error")
            try:  # ADR-242: lessons from launches that ended and ideas Steady passed on
                from . import lessons

                wrote = lessons.sweep(maker)
                SWEEP_STATE["lessons_written"] = SWEEP_STATE.get("lessons_written", 0) + wrote
                if wrote:
                    log.warning("lessons: wrote %s", wrote)
            except Exception:  # noqa: BLE001
                log.exception("lesson sweep error")
            _sweep_stop.wait(SWEEP_SECONDS)

    SWEEP_STATE["on"] = True
    _sweep_thread = threading.Thread(target=loop, name="kit-sweep", daemon=True)
    _sweep_thread.start()
    log.info("kit sweep started: every %ss", int(SWEEP_SECONDS))
    return True


def activity(db, tenant_id, kid, limit=40) -> list[dict]:
    rows = db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.entity_type == "LaunchKit",
        AuditEvent.entity_id == uuid.UUID(kid)).order_by(AuditEvent.created_at.desc())
        .limit(limit)).all()
    return [{"at": r.created_at.isoformat(), "what": r.action.split(".", 1)[1],
             "data": r.data} for r in rows]


def view(db, tenant_id, kit: dict) -> dict:
    needs = []
    for r in kit["needs"]:
        needs.append({**{k: v for k, v in r.items() if k != "check"},
                      "check": (r.get("check") or {}).get("kind", "none"),
                      "status_label": LABEL[r["status"]], "railway": _railway_state(r)})
    req = [r for r in needs if r["required"]]
    monthly = [r["monthly_usd"] for r in needs if r.get("monthly_usd")]
    return {**{k: v for k, v in kit.items() if k != "needs"}, "needs": needs,
            "progress": {"required": len(req),
                         "verified": sum(r["status"] == "verified" for r in req),
                         "optional_open": sum(not r["required"] and r["status"] != "verified"
                                              for r in needs)},
            "needs_monthly_usd": [round(sum(m[0] for m in monthly), 2),
                                  round(sum(m[1] for m in monthly), 2)] if monthly else None,
            "approval": approval_card(kit), "wizard": wizard(kit),
            "standing": kit.get("standing"),
            "report": report(db, tenant_id, kit) if kit.get("launch_id") else None}


def summary(db, tenant_id) -> list[dict]:
    """For Home and the morning brief: each kit with its progress and next step."""
    out = []
    for k in all_kits(db, tenant_id):
        req = setup_steps(k)
        done = sum(r["status"] == "verified" for r in req)
        nxt = next((r["title"] for r in req if r["status"] != "verified"), None)
        out.append({"id": k["id"], "title": k["title"], "status": k["status"],
                    "verified": done, "required": len(req), "next": nxt,
                    "launch_id": k.get("launch_id"), "source": k.get("source")})
    return out


def brief_lines(db, tenant_id) -> list[str]:
    """Morning brief lines (ADR-215): what each launch needs from Steady, or how it ran."""
    lines = []
    for s in summary(db, tenant_id):
        if s["next"] and s["status"] in ("setup", "running"):
            lines.append(f"{s['title']}: approved; setup {s['verified']} of {s['required']} "
                         f"done. Next: {s['next']}. Jackson starts when it's green.")
        elif s["status"] == "running":
            kit = load(db, tenant_id, s["id"])
            r = report(db, tenant_id, kit) or {}
            p = r.get("posts") or {}
            lines.append(f"{s['title']}: running day {r.get('days_running', 0)}; "
                         f"{p.get('waiting_preview', 0)} posts wait for your Preview; spent "
                         f"${r.get('spend_usd', 0):,.2f} of the cap.")
        elif s["status"] == "ready":
            lines.append(f"{s['title']}: setup is complete. Approve it once on Home to "
                         "start.")
        else:
            lines.append(f"{s['title']}: {s['verified']} of {s['required']} required steps "
                         f"Verified. Next: {s['next']}.")
    return lines
