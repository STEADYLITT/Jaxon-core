# ADR-260: Jackson's board on Lovable reads the Railway API

Status: accepted (Steady, Dec 21 2026: "leave the brain on Railway, but build the interface where I see everything on Lovable")

## Decision
- The brain (245 agents, keys, database, tests) stays on Railway. Lovable only draws screens.
- `CORS_ALLOWED_ORIGINS` lists the exact `https://` origins (no wildcards, no paths) that may
  call the API from a browser. Empty means same-origin only, exactly as before.
- Requests carry the Clerk bearer token; no cookies, so `allow_credentials` stays off.
- Each allowed origin is also added to `AUTH_AUTHORIZED_PARTIES` when that list is set, so a
  token minted on the Lovable site passes the `azp` check. Every other rule (registered
  user, tenant membership, owner-only runs, drafts-only) is unchanged.

## Why not wildcards
Anyone can host a page on `*.lovable.app`. Only Steady's own project origin is allowed.
