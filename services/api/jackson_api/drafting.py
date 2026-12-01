"""Claude writes the draft when Claude is LIVE (ADR-090).

Drafts built from real numbers (weekend posts, offer emails, thank-you and welcome emails)
used to be fixed templates even with ANTHROPIC_API_KEY set. Now `write()` asks Claude to
write the draft from the same facts, and keeps the template only when:
- the model is MOCK (no key), or the model budget is used up, or the call fails;
- Claude's version drops a required fact (a code, a date, a name) or makes a claim the
  QA check rejects.

Every result says who wrote it ("claude" or "template" + why), and the text is recorded
once per task (run event `draft.written`), so a re-run after Steady's yes shows exactly
the approved words, never a fresh rewrite.
"""

import json

from sqlalchemy import select

from .models import RunEvent
from .models_ai.base import ModelRequest

SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {"text": {"type": "string"}}, "required": ["text"]}

RULES = (
    "You write one short draft for a small business owner to approve. Use ONLY the facts "
    "given; never invent numbers, results, reviews, testimonials, scarcity or deadlines. "
    "Keep every required fact exactly as written (codes, dates, names). Plain, warm, "
    "direct; no hashtags unless asked; no emojis; under {limit} characters. Return JSON "
    "{{\"text\": ...}}.")

BANNED = ("guarantee", "guaranteed", "risk-free", "#1", "best in", "testimonial",
          "only a few left", "spots left")


def _prior(ctx, key: str) -> dict | None:
    with ctx.db_session() as db:
        rows = db.scalars(select(RunEvent.data).where(
            RunEvent.run_id == ctx.run_id, RunEvent.type == "draft.written")
            .order_by(RunEvent.id.desc())).all()
        db.rollback()
    for d in rows:
        if d.get("task_id") == str(ctx.task_id) and d.get("key") == key:
            return d
    return None


def _keep(ctx, key: str, out: dict) -> None:
    with ctx.db_session() as db:
        db.add(RunEvent(tenant_id=ctx.tenant_id, run_id=ctx.run_id, type="draft.written",
                        data={"task_id": str(ctx.task_id), "key": key, **out}))
        db.commit()


def problems(text: str, must_keep: list[str]) -> list[str]:
    low = text.lower()
    out = [f"dropped '{k}'" for k in must_keep if k and k.lower() not in low]
    out += [f"claim '{b}'" for b in BANNED if b in low]
    return out


def write(ctx, key: str, *, purpose: str, template: str, facts: dict,
          must_keep: list[str], limit: int = 900) -> dict:
    """{"text", "by": "claude"|"template", "why", "model"}; stable for this task."""
    prev = _prior(ctx, key)
    if prev is not None:
        return {k: prev.get(k) for k in ("text", "by", "why", "model")}
    from .worker import ModelBudgetExhausted

    out = {"text": template, "by": "template", "why": "", "model": None}
    try:
        resp = ctx.call_model("fast", ModelRequest(
            system=RULES.format(limit=limit),
            user=json.dumps({"purpose": purpose, "required_facts": must_keep,
                             "facts": facts, "starting_draft": template}, default=str),
            max_tokens=1500, json_schema=SCHEMA))
    except ModelBudgetExhausted as e:
        out["why"] = f"model budget used up ({str(e)[:120]})"
    except Exception as e:  # noqa: BLE001 - a draft is never lost to a model error
        out["why"] = f"Claude call failed ({type(e).__name__})"
    else:
        if resp.mode != "live":
            out["why"] = "Claude not connected (MOCK): set ANTHROPIC_API_KEY"
        else:
            try:
                text = str(json.loads(resp.text).get("text") or "").strip()[:limit + 200]
            except ValueError:
                text = ""
            bad = problems(text, must_keep) if text else ["empty"]
            if bad:
                out["why"] = "Claude's version failed QA (" + "; ".join(bad)[:200] + ")"
            else:
                out = {"text": text, "by": "claude", "why": "", "model": resp.model}
    _keep(ctx, key, out)
    return out


def label(d: dict) -> str:
    """One line for the approval card: who wrote this draft."""
    if d["by"] == "claude":
        return f"Written by Claude ({d.get('model') or 'live'}) from the real numbers above."
    return f"Template draft: {d.get('why') or 'Claude not used'}."
