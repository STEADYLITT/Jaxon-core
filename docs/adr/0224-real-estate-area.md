# ADR-224: real estate as its own area, with its own login

## Context
Dec 11, 2026, Steady: "we need to separate the real estate. Each job has to be separated with
Jackson. Like right now, everything is all on one long page... I need to build it out so that I
can let somebody else log in and use it. It needs to do everything from finding us real estate
deals, running the rehabs, telling me how much we're going to make... I should be able to plug
an address in, or it gives me an address with all of the profit and everything right then and
there. Plus, it needs to be separated. I need to be able to give somebody a login for the real
estate side of things to use the pipeline."

Where it stood:
- Real estate lived inside Home and More, next to every other business.
- Roles were owner, admin, member and viewer, each seeing the whole workspace. There was no way
  to add a person: no invite route, no member route.
- The pieces to check a house existed separately: the lead hub (asking price or sheriff
  judgment, sale date), free comps for Philadelphia (public records), rehab by scope and size,
  and the Deal Desk math (profit, 70% max offer).

## Decision
**A Real estate tab (`console/desk.js`, tab `re`).** One screen:
1. **Check any house**: type an address (and, optionally, what they want, sqft, ARV, rehab,
   how much work). One tap returns what they want, rehab, ARV, nearby sales, max offer (70%
   rule) and profit low/base/high, each number with where it came from
   (`POST /app/re/desk/check`, `re_desk.check`). Typed numbers win over the lead's, which win
   over Jackson's estimates. What's missing is listed in plain words with what fills it.
2. **Best deals right now**: the ten best live leads, each with **See the numbers**
   (`GET /app/re/desk`).
3. For the owner only: **Give someone a real estate login**.

**An area login: role `realestate`** (migration 0044 widens the membership role check).
`areas.py` holds an allow-list of the real estate and Deal Desk routes this role may use;
`deps.tenant_membership`, the one place every `/tenants/{id}/...` route goes through, refuses
everything else with 403 "this login is for Real estate only". It is an allow-list so a new
route is closed to this role until it is added on purpose. Denied: dashboard, other
businesses, Home, investor money and portal, paid data (BatchData), spend, settings,
approvals, anything that sends or posts, and the team page. The role may write inside its
area (import lists, edit leads, property records, deals).

**One-time login links** (`team.py`, `routes_team.py`). The owner types a name; Jackson makes
a link `/console#join=<workspace>.<code>` that works once, for 7 days. Only the code's hash is
stored (owner-only memory record). **Jackson never sends the link**: the owner hands it over
himself. The person opens it, signs in (or signs up), and `POST /join` gives that account the
area login. The owner sees who has a login and unused links, and can cancel a link or remove
a login. Someone already in the workspace can't use a link to change their own role.

**A real estate login opens on the Real estate screen only** (`body.re-only`): no tab bar, no
Global Stop or City buttons, no other loaders run. The server refuses the rest anyway.

## What it does not do
- No new data source. Outside Philadelphia there is still no free comp source: the desk says
  so and asks for the ARV, or BatchData comps (paid; each run waits for the owner's yes, and a
  real estate login can't start one).
- No asking-price lookup from a bare address: it comes from a list Jackson reads (sheriff
  judgment, a pasted MLS list) or is typed.
- Jackson sends no invite email or text.

## Tests
`tests/test_real_estate_area.py`: the allow-list; a joined login reaches the desk and the hub
and gets 403 everywhere else (and in other workspaces); links work once, expire, can be
cancelled; removing a login shuts it out; only the owner makes links; the desk's math with
typed numbers, with a lead's numbers, and what it says is missing; the phone and desktop
screens for a real estate login and the owner's link maker.
