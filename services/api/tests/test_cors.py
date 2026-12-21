"""ADR-260: Jackson's Lovable board calls this API from its own site."""

import os
import subprocess
import sys

from jackson_api import settings

LOVABLE = "https://jackson-command-center.lovable.app"

PROBE = """
from fastapi.testclient import TestClient
from jackson_api.main import app
c = TestClient(app)
r = c.options("/health", headers={"Origin": "%s",
    "Access-Control-Request-Method": "GET",
    "Access-Control-Request-Headers": "authorization"})
print(r.headers.get("access-control-allow-origin"))
print(r.headers.get("access-control-allow-credentials"))
"""


def test_only_exact_https_origins(monkeypatch):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS",
                       f" {LOVABLE}/ ,http://x.com,https://*.lovable.app,https://a.b/c,")
    assert settings.cors_origins() == [LOVABLE]


def test_empty_by_default(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    assert settings.cors_origins() == []


def test_allowed_site_is_an_authorized_party(monkeypatch):
    monkeypatch.setenv("AUTH_AUTHORIZED_PARTIES", "https://jaxon.example")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", LOVABLE)
    assert settings.load_settings().auth_authorized_parties == {"https://jaxon.example",
                                                                LOVABLE}


def test_no_party_list_stays_as_it_was(monkeypatch):
    monkeypatch.delenv("AUTH_AUTHORIZED_PARTIES", raising=False)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", LOVABLE)
    assert settings.load_settings().auth_authorized_parties == frozenset()


def _probe(origin: str, allowed: str | None) -> list[str]:
    env = dict(os.environ)
    env.pop("CORS_ALLOWED_ORIGINS", None)
    if allowed:
        env["CORS_ALLOWED_ORIGINS"] = allowed
    out = subprocess.run([sys.executable, "-c", PROBE % origin], env=env, check=True,
                         capture_output=True, text=True).stdout.split("\n")
    return out[:2]


def test_preflight_allows_the_lovable_board():
    assert _probe(LOVABLE, LOVABLE) == [LOVABLE, "None"]


def test_preflight_refuses_other_sites():
    assert _probe("https://evil.example", LOVABLE)[0] == "None"
    assert _probe(LOVABLE, None)[0] == "None"
