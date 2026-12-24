"""ADR-261: the marketing know-how each worker reads before it does its job.

The playbooks are shortened from Marketing Skills by Corey Haines (MIT; see
`playbooks/LICENSE.md`), copied in rather than fetched, so nothing outside can change what a
worker is told. `infra/playbooks/refresh.py` rebuilds them from a newer copy.

`for_worker()` picks one playbook by the worker's own job, then its department. It is method
only: the rules in the worker's own instructions win, and the fixed checks and the
Compliance gate still run on whatever comes back.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).with_name("playbooks")
SOURCE = "Marketing Skills by Corey Haines (MIT)"

# department -> playbook
DEPTS = {
    "offer.offer_build": "offers", "offer.offer_package": "offers",
    "offer.positioning": "customer-research", "research.audience": "customer-research",
    "research.competitors": "competitor-profiling", "research.ideas": "customer-research",
    "research.trends": "social", "marketing.content": "social", "marketing.emails": "emails",
    "marketing.ads": "ads", "marketing.page": "copywriting",
    "marketing.creative_testing": "ad-creative", "marketing.search": "ai-seo",
    "marketing.engagement": "social", "sales.cold_email": "cold-email",
    "sales.followup": "emails", "retention.winback": "emails",
}
# a worker whose own job has a better one than its department's
WORKERS = {
    "pricing_tester": "pricing", "price_checker": "pricing", "bundle_builder": "pricing",
    "faq_writer": "copywriting", "content_planner": "content-strategy",
    "idea_scorer": "content-strategy", "angle_writer": "ad-creative",
    "ad_creator": "ad-creative", "page_planner": "cro", "page_results": "cro",
    "test_runner": "ab-testing", "winner_scaler": "ab-testing",
    "keyword_researcher": "content-strategy", "email_drafter": "emails",
}

RULE = ("PLAYBOOK ({name}, from {source}). Use its method where it fits your one job. Your "
        "own rules above always win over it: only facts from the offer, no invented numbers, "
        "reviews or customers, drafts only. Its examples are examples, never facts about "
        "this offer. Don't ask questions; if something is missing, write [NEED: what].")


def on() -> bool:
    return os.environ.get("PLAYBOOKS", "on").strip().lower() not in ("off", "0", "no")


def names() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.md") if p.stem != "LICENSE")


@lru_cache(maxsize=64)
def read(name: str) -> str:
    p = DIR / f"{name}.md"
    return p.read_text(encoding="utf-8").strip() if name in names() and p.is_file() else ""


def name_for(worker_key: str, dept: str) -> str | None:
    """Which playbook a worker reads; `dept` is "leg.department"."""
    got = WORKERS.get(worker_key) or DEPTS.get(dept)
    return got if got and read(got) else None


def block(name: str | None) -> str:
    """The text that goes after a worker's own instructions, or "" for none."""
    if not name or not on() or not read(name):
        return ""
    return f"{RULE.format(name=name, source=SOURCE)}\n\n{read(name)}"


def for_worker(worker_key: str, dept: str) -> str:
    return block(name_for(worker_key, dept))
