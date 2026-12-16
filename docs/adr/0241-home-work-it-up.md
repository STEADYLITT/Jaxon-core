# ADR-241: Find deals, then a tap that does something

## Context
Dec 16, Steady (voice): "I always hit find a deal and then I just see a bunch of bullshit
come up on my screen and then I hit approve and then nothing happens."

What the live app and its logs showed that day:
- The CEO tab, the first screen since ADR-240, answered 500 on every load once the kit
  sweep had run: `ceo_board.board` called `.isoformat()` on the sweep's last check, which
  `idea_launch` keeps as an ISO string.
- The daily run's comps step stopped after one lead: RentCast answered 403, "The provided
  API key is not associated with an active API subscription." So no lead in Dauphin,
  Cumberland, Perry, Lancaster or Franklin got an ARV, no rehab could be sized, and all 466
  leads were MAYBE. The Home listed the MAYBEs and nothing said why.
- With no BUY, the Home never shows Send to investor or Approve and send (no request to
  those routes in 7 days of logs). The only button on a lead was Work it up, which opened a
  record on another tab and scrolled to the empty intake form: the lead looked untouched.
  The logs show it pressed twice on the same lead a minute apart.

## Decision
- The CEO board reads the sweep's last check whether it is a string or a datetime.
- Work it up opens the numbers on the lead's own card: what's missing (the verdict's own
  list), ARV, size and an optional rehab. Check it saves them on the lead and the Home
  answers BUY, PASS or what's still missing at once. A typed size gives the same mid-scope
  rehab ESTIMATE ($50/sqft) the daily run makes from a recorded size, labelled as from the
  size he typed; a typed rehab wins and is labelled his. The full record is still one tap
  away on the card.
- The Home carries a blocker when comps can't come: RentCast off, no monthly limit, or a
  settings refusal (401/402/403) kept by ADR-227. It says what RentCast answered, the steps
  to fix it, the Railway variable names (never a value), a Test RentCast button (one counted
  lookup, ADR-227) and what to do meanwhile. A good lookup clears it.
- Approve and send says what it did, in order: record opened, on the Deal Desk at what
  price, sent to her portal or marked for it (with the two portal variable names), and offers
  Draft buyer emails (drafts only).

## Consequences
- Every tap on the Home now ends in a visible answer on the same screen.
- Nothing new is sent, called, mailed or bought. The investor gate (ADR-213) still decides
  what can be sent.
- The RentCast plan is Steady's to turn on; Jackson can't, and says so instead of showing
  466 MAYBEs.
