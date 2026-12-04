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
import re

from sqlalchemy import select

from .models import RunEvent
from .models_ai.base import ModelRequest

SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {"text": {"type": "string"}, "angle": {"type": "string"},
                         "variant_b": {"type": "string"}, "angle_b": {"type": "string"}},
          "required": ["text", "angle", "variant_b", "angle_b"]}

RULES = (
    "You write one short draft for a small business owner to approve, in two versions with "
    "different angles (A and B) so the owner can test which works. Use ONLY the facts "
    "given; never invent numbers, results, reviews, testimonials, scarcity or deadlines. "
    "Keep every required fact exactly as written (codes, dates, names) in BOTH versions. "
    "Each version: a specific first line (the hook: who it's for or the concrete detail, "
    "under 90 characters), the offer in plain words, and one clear next step at the end. "
    "Plain, warm, direct; no hype, no get-rich language, no fake urgency (only a real date "
    "from the facts), no income, profit or win-rate claims; no hashtags unless asked; no "
    "emojis; each under {limit} "
    "characters. angle / angle_b: 2 to 5 words naming each version's angle. Return JSON "
    "{{\"text\": ..., \"angle\": ..., \"variant_b\": ..., \"angle_b\": ...}}.")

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


NUM_RE = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?%?")
URL_RE = re.compile(r"https?://\S+")


def _nums(s: str) -> set[str]:
    return {n.strip("$%").replace(",", "").rstrip(".") for n in NUM_RE.findall(s or "")}


def quality(text: str, facts: dict, template: str, email: bool = False) -> list[str]:
    """ADR-101, the draft quality gate (rules, no model cost): every number and link must
    come from the real facts or the starting draft; no shouting; a sane length; emails keep
    an opt-out. Returns the problems (empty = passed)."""
    known = json.dumps(facts, default=str) + " " + (template or "")
    have = _nums(known) | {n.lstrip("0") or "0" for n in _nums(known)}
    out = []
    for n in sorted(_nums(text)):
        if n and n not in have and (n.lstrip("0") or "0") not in have \
                and not (len(n) <= 2 and n.isdigit() and int(n) <= 31):  # dates, small counts
            out.append(f"number '{n}' isn't in the real facts")
    for u in URL_RE.findall(text or ""):
        if u.rstrip(".,)!?") not in known:
            out.append(f"link '{u[:60]}' isn't from the facts")
    words = re.findall(r"[A-Za-z]{3,}", text or "")
    caps = [w for w in words if w.isupper() and w not in known]
    if len(caps) >= 3:
        out.append("shouting (several words in capitals)")
    if (text or "").count("!") > 2:
        out.append("more than two exclamation marks")
    if email and "stop" in (template or "").lower() and "stop" not in (text or "").lower():
        out.append("the opt-out (reply STOP) was dropped")
    return out


def gate(text: str, facts: dict, template: str, must_keep: list[str]) -> list[str]:
    """Both versions pass the same checks: required facts kept, no claims, numbers and
    links only from the facts, tone, the opt-out kept."""
    if not text:
        return ["empty"]
    return problems(text, must_keep) + quality(text, facts, template,
                                               email="stop" in template.lower())


def ab_text(d: dict) -> str:
    """ADR-147: version B for an approval card (empty when there is none)."""
    if not d.get("variant_b"):
        return ""
    return (f"\n\nVersion B to test ({d.get('angle_b') or 'another angle'}; version A above "
            f"is {d.get('angle') or 'the first angle'}):\n{d['variant_b']}")


def problems(text: str, must_keep: list[str]) -> list[str]:
    low = text.lower()
    from .connectors.claims import check_claims

    out = [f"dropped '{k}'" for k in must_keep if k and k.lower() not in low]
    out += [f"claim '{b}'" for b in BANNED if b in low]
    return out + check_claims(text)  # ADR-160: claims + house rules (hype, income, urgency)


def write(ctx, key: str, *, purpose: str, template: str, facts: dict,
          must_keep: list[str], limit: int = 900, voice: str = "", tail: str = "") -> dict:
    """{"text", "by": "claude"|"template", "why", "model"}; stable for this task.
    ADR-160: `voice` is added to the prompt (Steady's voice for trading); `tail` (the risk
    line) is added by code to both versions after the gate."""
    prev = _prior(ctx, key)
    if prev is not None:
        return {k: prev.get(k) for k in ("text", "by", "why", "model", "gate", "angle",
                                         "variant_b", "angle_b", "b_why")}
    from .worker import ModelBudgetExhausted

    out = {"text": template, "by": "template", "why": "", "model": None}
    try:
        resp = ctx.call_model("fast", ModelRequest(
            system=RULES.format(limit=limit) + (f"\n{voice}" if voice else "")
            + (f"\n{lessons}" if (lessons := _lessons(ctx)) else ""),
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
                got = json.loads(resp.text)
            except ValueError:
                got = {}
            text = str(got.get("text") or "").strip()[:limit + 200]
            bad = gate(text, facts, template, must_keep)
            if bad:
                out["why"] = "Claude's version failed the quality gate (" \
                    + "; ".join(bad)[:200] + ")"
            else:
                out = {"text": text, "by": "claude", "why": "", "model": resp.model,
                       "gate": "passed", "angle": str(got.get("angle") or "")[:60]}
                # ADR-147: version B passes the same gate, or it isn't offered
                b = str(got.get("variant_b") or "").strip()[:limit + 200]
                bad_b = gate(b, facts, template, must_keep)
                if bad_b or b == text:
                    out["b_why"] = ("same as A" if b == text and b else
                                    "version B failed the quality gate ("
                                    + "; ".join(bad_b)[:160] + ")")
                else:
                    out["variant_b"] = b
                    out["angle_b"] = str(got.get("angle_b") or "")[:60] or "another angle"
    if tail:
        from .house_rules import DISCLAIMER, with_disclaimer

        for k in ("text", "variant_b"):
            if out.get(k):
                out[k] = with_disclaimer(out[k]) if tail == DISCLAIMER \
                    else f"{out[k].rstrip()}\n\n{tail}"
    _keep(ctx, key, out)
    return out


def _lessons(ctx) -> str:
    from .preview import lessons_note

    return lessons_note(ctx)


def label(d: dict) -> str:
    """One line for the approval card: who wrote this draft."""
    if d["by"] == "claude":
        return f"Written by Claude ({d.get('model') or 'live'}) from the real numbers above; " \
               "quality gate passed (numbers, links, claims, tone)."
    return f"Template draft: {d.get('why') or 'Claude not used'}."
