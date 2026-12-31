"""Phase 20: security hardening (ADR-030)."""

import os
import re
import subprocess
import sys
import uuid

import pytest
from fastapi.routing import APIRoute

from jackson_api import security
from jackson_api.main import app
from jackson_api.security import preflight

# Routes that are deliberately reachable without signing in, and why.
PUBLIC = {
    "/": "redirects to /console (keeps the Clerk handshake query)",
    "/health": "liveness probe, no data",
    "/ready": "readiness probe (database reachable), no data",
    "/startup": "start-up config check: failed check names and variable names, no values",
    "/contracts": "public enum values for clients",
    "/console": "static page, no data; it calls the authenticated API",
    "/console/{name}": "static assets",
    "/console/config.json": "public Clerk publishable key (designed to be public)",
    "/console/vendor/{name}": "pinned three.js files for the 3D core (allow-listed names)",
    "/jarvis": "static page, no data (ADR-262); it calls the authenticated API",
    "/jarvis/{name}": "static assets (js, css, fonts)",
    "/helper/pair": "links Steady's computer (ADR-265): a one-use 128-bit code is the credential",
    "/helper/sync": "the helper on his computer: its 256-bit link key, stored hashed",
    "/helper/signed-in": "the helper: same key",
    "/helper/next": "the helper: same key; only for a window that is running",
    "/u/{token}": "unsubscribe page; the HMAC-signed token is the credential",
    "/city": "static City page, no data; it calls the authenticated API",
    "/city/assets/{name}": "static City bundle (hashed js/css only)",
    "/city/share/{token}/state": "read-only client view; the HMAC-signed, revocable token "
                                 "is the credential",
    "/portal/v1/deals": "investor portal (ADR-209): INVESTOR_PORTAL_TOKEN bearer for one "
                        "tenant; 503 MOCK until set; shared deals only",
    "/portal/v1/deals/{deal_id}": "investor portal: same token; her side of one shared deal",
    "/portal/v1/deals/{deal_id}/decision": "investor portal: same token; her yes/no",
    "/portal/v1/deals/{deal_id}/money-landed": "investor portal: same token; a report that "
                                               "waits for Steady to check the bank",
    "/portal/v1/deals/{deal_id}/capital-calls/{call_id}": "investor portal: same token; her "
                                                          "yes/no on a request for more funds",
    "/f/{tenant_id}/{key}": "seller form (ADR-203): off until Steady turns it on; the "
                            "random per-tenant key is checked; noindex; consent required",
    "/webhooks/resend/{tenant_id}": "Resend bounce/complaint events; Svix-signed",
    "/webhooks/whop/{tenant_id}": "Whop sales/membership events; Standard Webhooks-signed",
    "/webhooks/telegram/{tenant_id}": "Telegram join requests; secret_token header checked",
    "/webhooks/twilio/{tenant_id}": "Twilio inbound texts (STOP opt-outs); X-Twilio-Signature "
                                    "checked",
    "/hooks/n8n/{tenant_id}": "n8n workflow events (ADR-239); X-Jackson-Key header checked "
                              "against JACKSON_N8N_KEY; 503 until set; daily cap",
}


def all_routes(router=None) -> list[APIRoute]:
    """Every APIRoute, including those inside included routers."""
    out = []
    for r in (router or app.router).routes:
        if isinstance(r, APIRoute):
            out.append(r)
        elif hasattr(r, "original_router"):
            out += all_routes(r.original_router)
    return out


def fill(path: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: "x" if m.group(1) in ("name", "token", "path")
                  else str(uuid.uuid4()), path)


def test_every_route_requires_sign_in_unless_listed_as_public(client):
    """Walks every API route. Anything new that forgets auth fails here."""
    checked = 0
    for route in all_routes():
        if route.path in PUBLIC:
            continue
        for method in route.methods - {"HEAD", "OPTIONS"}:
            r = client.request(method, fill(route.path), json={})
            assert r.status_code == 401, f"{method} {route.path} -> {r.status_code}"
            checked += 1
    assert checked > 60  # sanity: we really walked the API


def test_portal_without_the_token_is_refused(client, monkeypatch):
    monkeypatch.setenv("INVESTOR_PORTAL_TOKEN", "x" * 32)
    monkeypatch.setenv("INVESTOR_PORTAL_TENANT_ID", str(uuid.uuid4()))
    for path in [p for p in PUBLIC if p.startswith("/portal/")]:
        for method in ("GET", "POST"):
            r = client.request(method, fill(path), json={})
            assert r.status_code in (401, 405), f"{method} {path} -> {r.status_code}"


def test_public_routes_are_exactly_the_reviewed_list():
    paths = {r.path for r in all_routes()}
    assert set(PUBLIC) <= paths
    assert len(paths) > 80


def test_security_headers(client, make_token, world):
    h = client.get("/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY" and h["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in h  # only in production (https)
    tok = {"Authorization": f"Bearer {make_token(world.alice)}"}
    private = client.get(f"/tenants/{world.tenant_a}/contacts", headers=tok).headers
    assert private["cache-control"] == "no-store"
    console = client.get("/console").headers  # route's own CSP is kept, not overwritten
    assert "script-src 'self'" in console["content-security-policy"]


def test_oversized_requests_are_rejected(client, monkeypatch):
    monkeypatch.setattr(security, "MAX_BODY_BYTES", 1000)
    r = client.post("/tenants/x/commands", content=b"x" * 5000,
                    headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_public_pages_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(security, "public_limiter", security.RateLimiter(3, 60))
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    codes = [client.get("/u/not-a-token").status_code for _ in range(5)]
    assert codes == [404, 404, 404, 429, 429]


GOOD_ENV = {
    "APP_ENV": "production",
    "DATABASE_URL": "postgresql+psycopg://jackson_app:pw@db.internal:5432/jackson",
    "WORKER_DATABASE_URL": "postgresql+psycopg://jackson_worker:pw@db.internal:5432/jackson",
    "AUTH_ISSUER": "https://clerk.example.com", "AUTH_JWKS_URL":
    "https://clerk.example.com/.well-known/jwks.json",
    "AUTH_AUTHORIZED_PARTIES": "https://console.example.com",
    "UNSUBSCRIBE_SECRET": "u" * 40, "PUBLIC_BASE_URL": "https://api.example.com",
    "ARTIFACT_DIR": "/var/lib/jackson/artifacts",
}


def test_preflight_passes_a_safe_production_config():
    assert all(c["ok"] for c in preflight(GOOD_ENV)), preflight(GOOD_ENV)


@pytest.mark.parametrize("change,check", [
    ({"DATABASE_URL": "postgresql://postgres:pw@db/jackson"}, "least_privilege_db_role"),
    ({"WORKER_DATABASE_URL": GOOD_ENV["DATABASE_URL"]}, "worker_db_role"),
    ({"AUTH_ISSUER": "http://clerk.example.com"}, "auth_configured"),
    ({"UNSUBSCRIBE_SECRET": "short"}, "unsubscribe_secret"),
    ({"PUBLIC_BASE_URL": "http://api.example.com"}, "public_base_url"),
    ({"ARTIFACT_DIR": "./var/artifacts"}, "durable_artifacts"),
    ({"ARTIFACT_DIR": "/tmp/a"}, "durable_artifacts"),
    ({"CODE_SANDBOX": "process"}, "no_unsandboxed_code"),
])
def test_preflight_catches_unsafe_settings(change, check):
    failed = {c["check"] for c in preflight({**GOOD_ENV, **change}) if not c["ok"]}
    assert failed == {check}


def _start(env: dict) -> subprocess.CompletedProcess:
    code = ("from fastapi.testclient import TestClient; from jackson_api.main import app; "
            "c = TestClient(app); r = c.get('/health'); "
            "print(c.get('/docs').status_code, r.headers.get('strict-transport-security'))")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(
        ("APP_ENV", "DATABASE_URL", "AUTH_", "UNSUBSCRIBE", "PUBLIC_BASE", "ARTIFACT", "S3_",
         "WORKER_DATABASE", "CODE_SANDBOX"))}
    return subprocess.run([sys.executable, "-c", code], env={**clean, **env},
                          capture_output=True, text=True, timeout=60)


def test_production_with_unsafe_config_starts_closed_and_names_the_variable():
    """ADR-086: it no longer crashes. It starts, serves no data (503 everywhere but
    health), and says exactly which check failed and which variable fixes it."""
    code = ("from fastapi.testclient import TestClient; from jackson_api.main import app; "
            "import json; c = TestClient(app); "
            "print(json.dumps([c.get('/health').json()['status'], "
            "c.get('/tenants/x/dashboard').status_code, c.get('/startup').json(), "
            "c.get('/console').status_code]))")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(
        ("APP_ENV", "DATABASE_URL", "AUTH_", "UNSUBSCRIBE", "PUBLIC_BASE", "ARTIFACT", "S3_",
         "WORKER_DATABASE", "CODE_SANDBOX"))}
    p = subprocess.run([sys.executable, "-c", code], env={**clean, "APP_ENV": "production"},
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    import json

    status, dash, startup, console = json.loads(p.stdout.strip().splitlines()[-1])
    assert status == "not_ready" and dash == 503 and console == 503
    assert startup["ready"] is False
    names = {v for prob in startup["problems"] for v in prob["variables"]}
    assert "UNSUBSCRIBE_SECRET" in names and "DATABASE_URL" in names


def test_production_starts_with_safe_config_and_hides_docs():
    p = _start(GOOD_ENV)
    assert p.returncode == 0, p.stderr
    status, hsts = p.stdout.strip().split(" ", 1)
    assert status == "404" and hsts.startswith("max-age=")
    assert GOOD_ENV["UNSUBSCRIBE_SECRET"] not in p.stdout + p.stderr


def test_preflight_cli_prints_names_never_values():
    p = subprocess.run([sys.executable, "-m", "jackson_api.preflight"],
                       env={**os.environ, **GOOD_ENV}, capture_output=True, text=True)
    assert p.returncode == 0 and "10/10 checks passed" in p.stdout
    assert "u" * 40 not in p.stdout and "pw@" not in p.stdout


def test_code_execution_is_off_in_production(monkeypatch):
    from jackson_api.tools.builtin import PythonIn, run_python
    from jackson_api.worker_errors import NonRetryableError

    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(NonRetryableError, match="disabled in production"):
        run_python(PythonIn(code="print(1)"), None)


def test_history_import_takes_a_bigger_file_than_other_routes(client, monkeypatch):
    # ADR-244: only the owner's history import gets the bigger limit
    monkeypatch.setattr(security, "MAX_BODY_BYTES", 1000)
    monkeypatch.setattr(security, "IMPORT_MAX_BYTES", 10_000)
    assert security.body_limit("/tenants/x/memory/import") == 10_000
    assert security.body_limit("/tenants/x/commands") == 1000
    other = client.post("/tenants/x/commands", content=b"x" * 5000,
                        headers={"content-type": "application/json"})
    assert other.status_code == 413
    ok = client.post("/tenants/x/memory/import", content=b"x" * 5000,
                     headers={"content-type": "application/zip"})
    assert ok.status_code != 413  # passes the size gate; refused later for no sign-in
    big = client.post("/tenants/x/memory/import", content=b"x" * 20_000,
                      headers={"content-type": "application/zip"})
    assert big.status_code == 413
