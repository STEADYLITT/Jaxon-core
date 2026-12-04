# ADR-148: Reliability and security pass (Dec 5)

## Context
Steady asked for an error-handling and retry audit of every connector, a Global Stop test,
a backup check, and a security pass making sure secrets are never logged.

## What we found
1. **Keys could reach the logs.** The worker logs at INFO, and the `httpx` library logs every
   request URL at INFO. YouTube takes its key in the URL (`?key=`), Meta takes
   `access_token=`, and Telegram puts the bot token in the path. Uvicorn's access log also
   printed City share links and unsubscribe links (which work like passwords).
2. **Task errors were saved as-is.** A connector error that quoted a URL with a key would be
   saved on the task and shown in the Console's failed-work inbox and the City log.
3. **Firecrawl never retried.** Every HTTP error (including 429 rate limits and 5xx outages)
   was marked "never retry". Every other connector (18 of 19) already retried 429/5xx and
   stopped on other 4xx.
4. **Starting the Reality test while Global Stop is on crashed (HTTP 500)** instead of
   refusing in plain words. Other features already returned 423.

## Decision
- `jackson_api/redact.py`: `redact()` replaces the value of any secret-looking environment
  variable with `[redacted: NAME]` (names only, never values), plus secret query parameters,
  Telegram bot tokens, database URL passwords, Bearer tokens and our capability links.
  `install()` turns off httpx/httpcore request lines and adds a filter to every log handler
  (API and worker). Task errors and their run events are redacted before they are saved,
  and the failed-work inbox redacts again when shown (for errors saved before this change).
- Firecrawl: 429 and 5xx are retried later; other refusals stop with plain words.
- One app-wide handler turns any `CommandError` (Global Stop, caps) into its own status
  with plain words instead of a crash.

## Tests (`tests/test_security_pass.py`)
- Redaction: env values, patterns, short values and non-secrets left alone.
- Log records (including tracebacks) redacted; httpx request lines off.
- A failing task whose error contains a key: the saved error and run events don't have it.
- Every connector module that makes HTTP calls: a timeout on every client, a 429/5xx retry
  branch, NonRetryableError for other 4xx, no network error made non-retryable, no `print()`,
  no key/token variable inside an error or log message (19 modules).
- Global Stop drill for features added since the first Stop test: one-tap agent approval,
  Reality start, Post now, idea scan all refused in plain words (423/409); the worker runs
  nothing; reading the proposal cards switches nothing on; Resume brings it all back.
- The backup check passes at the new schema head (0038).

## Not changed
No Railway settings, no keys rotated. If Steady ever saw a key in Railway's logs before this
deploy, rotating that one key is the safe move; we have no evidence any key was exposed.
