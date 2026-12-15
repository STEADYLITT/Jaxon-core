"""Secrets never logged (ADR-148).

Found in the Dec 5 security pass: the worker logs at INFO, and httpx logs every request URL
at INFO. Some APIs take the key in the URL (YouTube `?key=`, Meta `access_token=`, the
Telegram bot token in the path), so those keys could reach Railway's logs. Also, uvicorn's
access log prints capability links (City share links, unsubscribe links).

Three layers:
1. httpx / httpcore request lines are turned off (WARNING and up only).
2. A logging filter on every handler redacts: the value of any secret-looking environment
   variable (names ending in KEY, TOKEN, SECRET, PASSWORD, ...), secret query parameters,
   Telegram bot tokens, credentials inside database URLs, and capability tokens in our own
   share / unsubscribe links.
3. The same `redact()` runs on every task error before it is saved (task rows, run events,
   the City log), because those are shown in the Console.
Only names are ever shown ("[redacted: YOUTUBE_API_KEY]"), never values.
"""

from __future__ import annotations

import logging
import os
import re

SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASS|DSN|PRIVATE|CREDENTIALS?|AUTH)$|"
                         r"(_KEY_|_TOKEN_|_SECRET_)|^DATABASE_URL$|_DATABASE_URL$")
MIN_LEN = 8  # shorter values are too likely to match ordinary text
QUERY = re.compile(r"(?i)([?&](?:key|api_key|apikey|token|access_token|refresh_token|"
                   r"client_secret|secret|password|sig|signature|auth)=)(?!\[redacted)[^&\s\"'#]+")
TELEGRAM = re.compile(r"/bot\d{5,}:[A-Za-z0-9_-]{20,}")
DB_CREDS = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^:/\s@]+:)[^@\s/]+@")
BEARER = re.compile(r"(?i)\b(bearer|token|basic)\s+[A-Za-z0-9._~+/=-]{16,}")
CAPABILITY = re.compile(r"(/city\?share=|/city/share/|/u/)[A-Za-z0-9._~-]{12,}")


def _secret_values(env=os.environ) -> list[tuple[str, str]]:
    out = []
    for k, v in env.items():
        if v and len(v) >= MIN_LEN and SECRET_NAME.search(k.upper()):
            out.append((k, v))
    return sorted(out, key=lambda kv: -len(kv[1]))  # longest first: no partial leftovers


def redact(text, env=os.environ) -> str:
    """The text with every secret value and secret-looking token replaced by a label."""
    if text is None:
        return text
    s = str(text)
    for name, value in _secret_values(env):
        if value in s:
            s = s.replace(value, f"[redacted: {name}]")
    s = TELEGRAM.sub("/bot[redacted]", s)
    s = QUERY.sub(r"\1[redacted]", s)
    s = DB_CREDS.sub(r"\1[redacted]@", s)
    s = BEARER.sub(lambda m: f"{m.group(1)} [redacted]", s)
    s = CAPABILITY.sub(r"\1[redacted]", s)
    return s


class SecretFilter(logging.Filter):
    """Redacts the message, its arguments and the exception text of every log record.

    ADR-240: the arguments keep their shape. uvicorn's access formatter unpacks
    record.args as a 5-tuple, so setting it to None broke every access line (about 60
    lines of "--- Logging error ---" per request, burying the worker's real logs)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        args = record.args
        if isinstance(args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in args)
        elif isinstance(args, dict):
            record.args = {k: redact(v) if isinstance(v, str) else v for k, v in args.items()}
        if record.name != "uvicorn.access":  # its formatter needs the 5-tuple untouched
            try:
                msg = record.getMessage()
            except Exception:  # noqa: BLE001 - a bad format string must not drop the log
                msg = str(record.msg)
            clean = redact(msg)
            if clean != msg:  # a secret appeared only once formatted (e.g. inside an object)
                record.msg, record.args = clean, None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


_FILTER = SecretFilter()


def install() -> None:
    """Call once at startup (API and worker), after logging is configured."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    loggers = [logging.getLogger(), *(logging.getLogger(n) for n in
                                      ("uvicorn", "uvicorn.access", "uvicorn.error"))]
    for lg in loggers:
        if _FILTER not in lg.filters:
            lg.addFilter(_FILTER)
        for h in lg.handlers:
            if _FILTER not in h.filters:
                h.addFilter(_FILTER)
