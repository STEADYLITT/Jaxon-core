"""ADR-148, the Dec 5 reliability and security pass: secrets never reach logs or saved
errors; every connector times out, retries 429/5xx and stops on 4xx; Global Stop also
holds for what was added since it was built (proposals, the reality test, posting, idea
scans, settling approvals); the backup check passes at the new schema head."""

import ast
import logging
import re
import uuid
from pathlib import Path

import pytest
from conftest import auth, run_state
from sqlalchemy import select

from jackson_api import redact as R
from jackson_api.worker import Worker

CONNECTORS = Path(__file__).resolve().parents[1] / "jackson_api" / "connectors"
YT = "AIzaSyFAKE-not-a-real-key-000000000000"
TG = "123456789:AAFakeTelegramBotToken_not_real_0000"


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


# --- secrets never logged --------------------------------------------------------------

def test_redact_names_never_values():
    env = {"YOUTUBE_API_KEY": YT, "TELEGRAM_BOT_TOKEN": TG, "SHORT_KEY": "abc",
           "PUBLIC_BASE_URL": "https://jackson.example", "WHOP_WEBHOOK_SECRET": "whsec_" + "z" * 20}
    s = R.redact(f"GET https://www.googleapis.com/youtube/v3/search?part=id&key={YT}&q=x "
                 f"POST https://api.telegram.org/bot{TG}/sendMessage "
                 f"secret whsec_{'z' * 20} short abc base https://jackson.example", env)
    assert YT not in s and TG not in s and "whsec_" not in s
    assert "[redacted: YOUTUBE_API_KEY]" in s and "[redacted: WHOP_WEBHOOK_SECRET]" in s
    assert "abc" in s and "https://jackson.example" in s  # short values and non-secrets stay
    # patterns, even when the value isn't in this environment
    other = R.redact("https://graph.facebook.com/v19.0/me?fields=id&access_token=EAAB123456789 "
                     "https://api.telegram.org/bot987654321:ZZfakefakefakefakefakefake1/getMe "
                     "postgresql+psycopg://jackson_app:hunter2hunter2@db:5432/jackson "
                     "Authorization: Bearer abcdefghijklmnopqrstuvwxyz "
                     "/city?share=Abcdefghijklmnop123 /u/Zyxwvutsrqponm987", {})
    for leaked in ("EAAB123456789", "ZZfakefake", "hunter2", "abcdefghijklmnopqrstuvwxyz",
                   "Abcdefghijklmnop123", "Zyxwvutsrqponm987"):
        assert leaked not in other, (leaked, other)
    assert "fields=id" in other and "jackson_app:[redacted]@db" in other


def test_log_records_are_redacted_and_httpx_request_lines_are_off(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", YT)
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    h = Keep()
    root = logging.getLogger()
    root.addHandler(h)
    try:
        R.install()
        assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
        logging.getLogger("jackson_api.test").warning("HTTP Request: GET %s",
                                                      f"https://x/search?key={YT}")
        try:
            raise RuntimeError(f"boom with {YT}")
        except RuntimeError:
            logging.getLogger("jackson_api.test").exception("failed")
    finally:
        root.removeHandler(h)
    text = "\n".join(lines)
    assert YT not in text and "key=[redacted: YOUTUBE_API_KEY]" in text
    assert "boom with [redacted: YOUTUBE_API_KEY]" in text


def test_a_failed_task_never_saves_the_key(client, world, alice, maker, owner_db, drain,
                                           monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", YT)

    def leaky(ctx):
        raise RuntimeError(f"YouTube said no to https://x/search?key={YT}")

    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=alice, json={
        "type": "PLAN", "objective": "leak test", "idempotency_key": uuid.uuid4().hex})
    w = Worker(maker, handlers={"plan": leaky}, retry_base_seconds=0)
    w.run_once()
    _, tasks = run_state(owner_db, r.json()["id"])
    assert tasks[0].error and YT not in tasks[0].error
    assert "[redacted" in tasks[0].error
    from jackson_api.models import RunEvent

    for ev in owner_db.scalars(select(RunEvent).where(RunEvent.run_id == tasks[0].run_id)):
        assert YT not in str(ev.data)


# --- every connector: timeout, retry 429/5xx, stop on 4xx, no secrets in messages --------

def _modules():
    return sorted(p for p in CONNECTORS.glob("*.py")
                  if "httpx.Client(" in p.read_text())


@pytest.mark.parametrize("path", _modules(), ids=lambda p: p.stem)
def test_connector_error_handling(path):
    src = path.read_text()
    tree = ast.parse(src)
    # 1. every client has a timeout
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Client" \
                and getattr(getattr(node.func, "value", None), "id", "") == "httpx":
            assert any(k.arg == "timeout" for k in node.keywords), f"{path.stem}: no timeout"
    # 2. rate limits and server errors are retried (a plain exception), 4xx stops for good
    assert re.search(r"status_code == 429 or [\w.]*status_code >= 500", src), path.stem
    assert "NonRetryableError" in src, path.stem
    # 3. no network error is turned into "never retry"
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is not None:
            names = ast.unparse(node.type)
            if "httpx" in names and any(isinstance(n, ast.Raise) and "NonRetryable"
                                        in ast.unparse(n) for n in ast.walk(node)):
                pytest.fail(f"{path.stem}: a network error is made non-retryable")
    # 4. no print(), and no key / token variable put into an error or log message
    assert not re.search(r"(?m)^\s*print\(", src), f"{path.stem}: print()"
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                if isinstance(v, ast.FormattedValue):
                    expr = ast.unparse(v.value).lower()
                    if re.search(r"(^|[._])(api_key|_key|token|secret|password)$", expr) \
                            and "environ" not in expr:
                        line = src.splitlines()[node.lineno - 1]
                        assert not re.search(r"raise|log\.|Error\(", line), \
                            f"{path.stem}:{node.lineno}: {line.strip()}"


# --- Global Stop holds for the newer features ------------------------------------------

def test_global_stop_drill_for_newer_features(client, world, alice, maker, owner_db, drain):
    from test_agents import create
    from test_whop import courses_biz

    from jackson_api.db import bind_tenant
    from jackson_api.models import AgentSpec, ContentItem

    t = f"/tenants/{world.tenant_a}"
    spec = create(client, world, alice)
    courses_biz(owner_db, world, name="Steady Trades University")
    bind_tenant(owner_db, world.tenant_a)
    post = ContentItem(tenant_id=world.tenant_a, channel="facebook", kind="post", title="t",
                       body="hello https://example.com", hashtags=[], assets=[],
                       status="in_review", review={})
    owner_db.add(post)
    owner_db.commit()
    assert client.post(f"{t}/agents/{spec['id']}/approve", headers=alice).json()["status"] \
        == "testing"

    r = client.post(f"{t}/stop", headers=alice, json={"reason": "drill"})
    assert r.status_code == 200 and r.json()["runs_canceled"]
    refused = {
        "approve an agent": client.post(f"{t}/agents/{spec['id']}/approve", headers=alice),
        "start the reality test": client.post(f"{t}/app/reality/start", headers=alice),
        "post now": client.post(f"{t}/content/{post.id}/post", headers=alice, json={}),
        "scan for ideas": client.post(f"{t}/ideas/scan", headers=alice,
                                      json={"idempotency_key": uuid.uuid4().hex}),
    }
    for what, resp in refused.items():
        assert resp.status_code in (409, 423), (what, resp.status_code, resp.text)
        assert "stop" in resp.text.lower(), (what, resp.text)
    assert Worker(maker, retry_base_seconds=0).run_once() is False  # nothing runs
    # reading the cards doesn't switch anything on while stopped
    client.get(f"{t}/app/agent-proposals", headers=alice)
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, spec["id"]).status == "draft"

    assert client.post(f"{t}/resume", headers=alice).json() == {"stopped": False}
    assert client.post(f"{t}/agents/{spec['id']}/approve", headers=alice).json()["status"] \
        == "testing"


# --- backup check at the new head --------------------------------------------------------

def test_backup_check_passes_at_the_new_head(client, world, alice):
    from jackson_api.verify_restore import head_revision

    assert head_revision() == "0046_linkedin_channel"
    r = client.get(f"/tenants/{world.tenant_a}/safety", headers=alice)
    assert r.status_code == 200, r.text
    b = r.json()["backup"]
    assert b["ok"], b["checks"]
    assert {c["check"] for c in b["checks"]} >= {"schema_at_head", "row_level_security",
                                                  "guard_triggers", "append_only_grants"}


def test_uvicorn_access_lines_keep_their_args_and_stay_redacted(monkeypatch):
    """ADR-240: the filter used to set record.args to None, which broke uvicorn's access
    formatter on every request ("cannot unpack non-iterable NoneType object")."""
    from uvicorn.logging import AccessFormatter

    monkeypatch.setenv("YOUTUBE_API_KEY", YT)
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                            '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", f"/x?key={YT}", "1.1", 200), None)
    assert R.SecretFilter().filter(rec)
    out = AccessFormatter(fmt="%(client_addr)s %(request_line)s %(status_code)s",
                          use_colors=False).format(rec)
    assert YT not in out and "key=[redacted" in out and "200" in out
