"""Runtime configuration from environment variables (names listed in .env.example)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    auth_issuer: str | None
    auth_jwks_url: str | None
    auth_audience: str | None
    auth_authorized_parties: frozenset[str]

    @property
    def auth_configured(self) -> bool:
        return bool(self.auth_issuer and self.auth_jwks_url)


def cors_origins() -> list[str]:
    """ADR-260: exact web origins (scheme + host, no path) allowed to call the API from a
    browser, e.g. Jackson's Lovable board. Empty means same-origin only, as before."""
    out = []
    for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(","):
        o = o.strip().rstrip("/")
        if o.startswith("https://") and "/" not in o[8:] and "*" not in o:
            out.append(o)
    return out


def load_settings() -> Settings:
    parties = os.environ.get("AUTH_AUTHORIZED_PARTIES", "")
    # A site allowed to call the API is also a site whose sign-in tokens are accepted.
    parties = ",".join([parties, *cors_origins()]) if cors_origins() and parties.strip() \
        else parties
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or None,
        auth_issuer=os.environ.get("AUTH_ISSUER") or None,
        auth_jwks_url=os.environ.get("AUTH_JWKS_URL") or None,
        auth_audience=os.environ.get("AUTH_AUDIENCE") or None,
        auth_authorized_parties=frozenset(p.strip() for p in parties.split(",") if p.strip()),
    )
