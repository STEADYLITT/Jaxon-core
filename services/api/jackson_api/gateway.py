"""ADR-138: talk to Jackson from Telegram or Discord (the chat gateway).

Only Steady is listened to: his Telegram user id (OWNER_TELEGRAM_ID) or Discord user id
(OWNER_DISCORD_ID). Anyone else gets one polite line and nothing happens. What he can do:

- `status`  -> what's waiting on his yes, what's working, today's AI spend (real rows)
- `stop`    -> Global Stop, the same as the red button (stopping is always safe; resuming
               is only in the Console)
- anything else -> a new command, exactly like typing it in the City's command bar: Jackson
               plans it and routes it to the right agent; every action still goes through
               policy, caps and approvals.

Approvals are never given in chat: the reply links to the Console. Every message in is a real
event (`gateway.message`) and in the audit log.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

NOT_OWNER = "Jackson only takes commands from its owner here."
HELP = ("Send me a command in plain words and I'll plan it (nothing is posted, sent or paid "
        "without your yes). Also: 'status' (what's waiting), 'stop' (Global Stop).")


def owner_ids() -> dict:
    return {"telegram": os.environ.get("OWNER_TELEGRAM_ID", "").strip(),
            "discord": os.environ.get("OWNER_DISCORD_ID", "").strip()}


def is_owner(channel: str, user_id) -> bool:
    want = owner_ids().get(channel, "")
    return bool(want) and str(user_id) == want


def console_link(path: str = "") -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return f"{base}/console{path}" if base else "the Console"


def _owner_user(db, tenant_id):
    from .models import Membership

    return db.scalar(select(Membership.user_id).where(
        Membership.tenant_id == tenant_id, Membership.role == "owner").limit(1))


def status_text(db, tenant_id) -> str:
    from .models import Approval, ModelUsage, Tenant, WorkflowRun

    t = db.get(Tenant, tenant_id)
    waiting = db.scalar(select(func.count()).select_from(Approval).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")) or 0
    working = db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.status == "running")) or 0
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    micros = db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.created_at >= day)) or 0
    lines = []
    if t is not None and t.stopped_at is not None:
        lines.append("GLOBAL STOP is ON: nothing runs until you resume in the Console.")
    lines += [f"Waiting on your yes: {waiting}", f"Working now: {working}",
              f"AI spend today: ${micros / 1_000_000:.2f}",
              f"Approve or look closer: {console_link()}"]
    return "\n".join(lines)


def handle(db, tenant_id, channel: str, user_id, text: str) -> dict:
    """One message from chat. Returns {"reply": str, "action": str, ...}. The caller commits."""
    from .city import emit
    from .models import AuditEvent

    text = " ".join((text or "").split())[:2000]
    if not is_owner(channel, user_id):
        return {"reply": NOT_OWNER, "action": "ignored"}
    owner = _owner_user(db, tenant_id)
    low = text.lower().lstrip("/")
    emit(db, tenant_id, "gateway.message", from_=("ceo", "steady"), to=("jaxon", "jaxon"),
         payload={"channel": channel, "text": text[:300]})
    if not text or low in ("help", "start"):
        return {"reply": HELP, "action": "help"}
    if low in ("status", "what's waiting", "whats waiting"):
        return {"reply": status_text(db, tenant_id), "action": "status"}
    if low in ("stop", "global stop", "stop everything"):
        from .dashboard import global_stop

        r = global_stop(db, tenant_id, owner, f"Global Stop from {channel}")
        db.add(AuditEvent(tenant_id=tenant_id, actor_user_id=owner, action="gateway.stop",
                          entity_type="Tenant", entity_id=tenant_id,
                          data={"channel": channel}))
        n = len(r.get("runs_canceled") or [])
        return {"reply": f"GLOBAL STOP is on. {n} run(s) stopped. Resume only in the Console: "
                         f"{console_link()}", "action": "stop"}
    from .runs import CommandError, create_run

    try:
        run, _ = create_run(db, tenant_id, owner, {
            "type": "PLAN", "objective": text, "route": True,
            "idempotency_key": f"gw-{channel}-{uuid.uuid4().hex}"}, announce=True)
    except CommandError as e:
        return {"reply": f"I can't start that: {e.message}", "action": "refused"}
    db.add(AuditEvent(tenant_id=tenant_id, actor_user_id=owner, action="gateway.command",
                      entity_type="WorkflowRun", entity_id=run.id,
                      data={"channel": channel}))
    return {"reply": f"Got it: \"{text[:200]}\". I'm planning it now and will route it to the "
                     "right agent. Anything that posts, sends or spends waits for your yes in "
                     f"the Console: {console_link('#ops')}", "action": "command",
            "run_id": str(run.id)}


# --- Discord interactions (slash command /jackson) -----------------------------------------

def discord_verify(public_key_hex: str, signature_hex: str, timestamp: str, body: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        key.verify(bytes.fromhex(signature_hex), timestamp.encode() + body)
        return True
    except (InvalidSignature, ValueError):
        return False


SLASH_COMMAND = {"name": "jackson", "type": 1, "description": "Talk to Jackson",
                 "options": [{"type": 3, "name": "text", "required": True,
                              "description": "A command, or: status, stop"}]}
