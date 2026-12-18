"""ADR-258: Jackson is a marketing agency for now (Steady, Dec 18 2026).

"It needs to be where I put the offer in and he markets it for me." Everything that isn't
the Marketing team is parked, not deleted: the ideas engine (scans, research, the plan
ideas), Launch kits and venture runs, and the six other legs (Sales, Delivery, Research,
Offers, Retention, Data). Their code, rows and switches stay exactly as they are.

Bring it all back by setting JACKSON_MODE=full on the service. Anything else (or nothing)
means marketing-only.
"""

from __future__ import annotations

import os

PARKED_LEGS = ("sales", "delivery", "research", "offers", "retention", "data")
# worker jobs that belong to the parked parts: a queued one ends as "parked" instead of
# running (nothing is deleted; the job's row says why)
PARKED_KINDS = ("venture_step", "idea_scan", "opportunity_research")
MESSAGE = ("Parked: Jackson is marketing-only right now (ideas, ventures and the other "
           "legs are switched off, not deleted). Add an offer and the Marketing team "
           "works it.")


def full() -> bool:
    return os.environ.get("JACKSON_MODE", "").strip().lower() == "full"


def marketing_only() -> bool:
    return not full()


def parked_leg(leg: str) -> bool:
    return marketing_only() and leg in PARKED_LEGS


def parked_kind(kind: str) -> bool:
    return marketing_only() and kind in PARKED_KINDS


def view() -> dict:
    return {"mode": "full" if full() else "marketing", "parked_legs": list(PARKED_LEGS)
            if marketing_only() else [], "message": MESSAGE if marketing_only() else None}


def refuse_parked(leg: str, on: bool) -> None:
    """A parked leg's switch can still go off, never on (HTTP 409)."""
    if on and parked_leg(leg):
        from fastapi import HTTPException

        raise HTTPException(409, {"code": "parked", "message": MESSAGE})
