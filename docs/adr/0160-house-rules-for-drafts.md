# ADR-160: House rules for every draft (no hype, Steady's voice, trading compliance)

## Context
Steady wants every draft to read like him and to stay inside trading-education rules:
- no hype, no get-rich language and no fake urgency;
- no income, profit or win-rate claims;
- plain, direct, about price action and execution ("scored on execution, not profit").

The drafts audit for `docs/draft-preview-2026-12-04.md` also found a real bug. Track A,
the week-plan "tip" topic and the new say-week set described Steady Trades University as
"online trade lessons" for "tradespeople and people starting a trade". That means
construction trades; STU is stock trading education. The live Track A week was written
for the wrong audience.

## Decision
- **New `jackson_api/house_rules.py`:**
  - `hype()` catches, by rule:
    - income/profit claims ("make $500 a day", "quit your job", "financial freedom",
      "grow your account", "double your account");
    - win-rate/accuracy claims;
    - get-rich language;
    - fake urgency ("act now", "hurry", "last chance", "3 spots left"). A real end date
      from the facts is still allowed.
    - hype/guru talk.

    "Scored on execution, not profit" is allowed.
  - `VOICE` (Steady's voice), `STU_WHAT` / `STU_AUDIENCE` / `STU_OFFER` (what STU really
    is), and `DISCLAIMER`: "Education only, not financial advice. Trading involves risk of
    loss."
- **Enforced everywhere:**
  - `check_claims` now includes `hype()`. That covers `content.review`, so the **Post**
    button refuses a hyped draft, plus copywriting checks, the Track A/B and say-week
    claims checks, and community/Reddit posts.
  - `drafting.gate` now runs `check_claims` too, so money posts, offer push, sales emails,
    Shopify text and the week plan keep the template instead of a hyped model version.
- **In every prompt:**
  - `drafting.RULES` and `copywriting.RULES` gain the no-hype line.
  - Trading drafts (Track A, say-week, money posts, offer push, week plan) also get `VOICE`.
- **The risk line is added by code**, never by the model, to STU posts (Track A,
  say-week, weekend promo posts, week-plan post) and STU emails (offer push, say-week).
  DMs are short personal notes that Steady sends himself, so they don't get it.
- **STU audience fixed:**
  - Track A now asks for price action, entries and exits, risk, sticking to the plan and
    replay review, for people learning to trade.
  - The week plan drops "member win" (it reads as a trading-win claim) and "trade tip".
  - say-week was fixed inside ADR-157 before it shipped.
- **The wrong-audience week is redrafted once:**
  - On the next start or deploy, a Track A run written before these rules has its
    unposted drafts held (`review.held`).
  - A new week is queued with the new rules (`reality-a160-<id>`), drafts only.
  - New installs write with the rules from the start, so nothing is held.
- **A held draft can never go out:** `POST /content/{id}/post` refuses with 409 `held`,
  and the Posts card shows why, with no Post button. This applies to the stop rule's held
  drafts too.
- `docs/draft-preview-2026-12-04.md`: every draft source with its exact fixed wording,
  the model instructions, an honest rating and rewrites.

## Not changed
Nothing is posted, sent or charged. No new tables, migrations or Railway changes.

## Tests
`tests/test_house_rules.py` (19):
- 10 hype, income, win-rate and urgency phrases are caught by `hype`, `check_claims` and
  `drafting.gate`;
- plain lessons and real end dates pass;
- the risk line is added once;
- Track A asks for stock trading in Steady's voice, and every post ends with the risk
  line, with B kept;
- the old week is held and redrafted once, a held draft is refused at Post and shown
  blocked, and a week already written with the rules is left alone;
- a hyped Claude draft falls back to the plain template, with the risk line;
- no week-plan topic asks for wins.
