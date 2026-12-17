"""ADR-243: one table that says which model does which job.

Off unless JACKSON_MODEL_ROUTER=1 and OPENROUTER_API_KEY is set. Off, every call goes
exactly where it went before (router.py: Claude direct, the local cheap lane).

Each job has a first-choice model and the models OpenRouter tries next if that one fails
(rate limit, outage, too long). If OpenRouter itself fails (down, out of credits), the
worker falls back to Claude direct, the lane Jackson already uses, and logs why.

Change a job without a deploy: JACKSON_ROUTE_<JOB>="model,fallback,fallback", e.g.
JACKSON_ROUTE_BULK="google/gemini-2.5-flash-lite,anthropic/claude-haiku-5-5".

List prices, USD per 1M tokens (input, output), from the providers' own pages, read
2026-12-17. OpenRouter charges these list prices with no markup (openrouter.ai/pricing.md).
- Claude: claude-api reference (cached 2026-11-03) and docs.perplexity.ai agent-api models
  page, which lists the same figures.
- Gemini 2.5 Flash / Flash-Lite / Flash Image: ai.google.dev/pricing; Flash Image is
  $0.039 a picture (1,290 output tokens at $30/1M), and openrouter.ai shows the same rates.
- Perplexity Sonar: docs.perplexity.ai agent-api models page, $0.25 / $2.50. Sonar can
  also charge per search; OpenRouter's own `usage.cost` covers that when it is sent.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

PRICES: dict[str, tuple[float, float]] = {
    "anthropic/claude-opus-5-5": (4.00, 20.00),
    "anthropic/claude-sonnet-5-5": (2.00, 10.00),
    "anthropic/claude-haiku-5-5": (0.10, 0.50),
    "google/gemini-2.5-flash": (0.30, 2.50),
    "google/gemini-2.5-flash-lite": (0.10, 0.40),
    "google/gemini-2.5-flash-image": (0.30, 30.00),
    "perplexity/sonar": (0.25, 2.50),
}
IMAGE_PRICE_USD: dict[str, float] = {"google/gemini-2.5-flash-image": 0.039}


@dataclass(frozen=True)
class Job:
    name: str
    models: tuple[str, ...]  # first choice, then OpenRouter's fallbacks in order
    effort: str
    why: str
    claude_fallback: bool = True  # if OpenRouter is down, may Claude direct do it instead?


JOBS: dict[str, Job] = {j.name: j for j in (
    Job("reasoning", ("anthropic/claude-opus-5-5", "anthropic/claude-sonnet-5-5",
                      "google/gemini-2.5-flash"), "high",
        "CEO calls, plans, deal verdicts: the strongest model"),
    Job("coding", ("anthropic/claude-opus-5-5", "anthropic/claude-sonnet-5-5"), "high",
        "building and fixing code"),
    Job("writing", ("anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5",
                    "google/gemini-2.5-flash"), "medium",
        "drafts, emails, posts, summaries: half Opus's price"),
    Job("fast", ("anthropic/claude-haiku-5-5", "google/gemini-2.5-flash"), "low",
        "quick answers and routing"),
    Job("bulk", ("google/gemini-2.5-flash-lite", "anthropic/claude-haiku-5-5"), "low",
        "sorting, tagging, first passes over lots of rows: the cheapest lane"),
    Job("search", ("perplexity/sonar",), "medium",
        "answers from the live web with sources", claude_fallback=False),
    Job("image", ("google/gemini-2.5-flash-image",), "low",
        "pictures and graphics (Nano Banana), $0.039 each", claude_fallback=False),
)}

# What each existing worker profile becomes when the router is on.
PROFILE_TO_JOB = {"planning": "reasoning", "standard": "writing", "fast": "fast",
                  "bulk": "bulk"}

# Jobs Jackson already does with its own connectors, shown in the table for the full picture.
OTHER_LANES = {
    "voice": "ElevenLabs (connectors/voice.py, ELEVENLABS_API_KEY)",
    "video": "fal.ai (connectors/video.py, FAL_KEY)",
}


def enabled() -> bool:
    return os.environ.get("JACKSON_MODEL_ROUTER", "").strip().lower() in ("1", "true", "on") \
        and bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def job(name: str) -> Job:
    base = JOBS[name]
    env = os.environ.get(f"JACKSON_ROUTE_{name.upper()}", "").strip()
    if not env:
        return base
    models = tuple(m.strip() for m in env.split(",") if m.strip())
    return Job(base.name, models or base.models, base.effort, base.why, base.claude_fallback)


def job_for(profile: str) -> str | None:
    if profile in JOBS:
        return profile
    return PROFILE_TO_JOB.get(profile)


def table() -> list[dict]:
    """The routing table in plain words, for the Console and the CEO board."""
    out = []
    for name in JOBS:
        j = job(name)
        p = PRICES.get(j.models[0])
        out.append({"job": name, "model": j.models[0], "then": list(j.models[1:]),
                    "why": j.why, "usd_per_mtok": list(p) if p else None,
                    "usd_per_image": IMAGE_PRICE_USD.get(j.models[0]),
                    "if_openrouter_down": "Claude direct" if j.claude_fallback else "stops"})
    for name, where in OTHER_LANES.items():
        out.append({"job": name, "model": where, "then": [], "why": "own connector",
                    "usd_per_mtok": None, "usd_per_image": None, "if_openrouter_down": "n/a"})
    return out


def price_for(model: str) -> tuple[float, float] | None:
    """List price for a model, also when OpenRouter names a dated version of it."""
    if model in PRICES:
        return PRICES[model]
    for k in sorted(PRICES, key=len, reverse=True):
        if model.startswith(k + "-") or model.startswith(k + ":"):
            return PRICES[k]
    return None
