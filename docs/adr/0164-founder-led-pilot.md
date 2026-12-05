# ADR-164: Steady Ventures founder-led pilot (re-scope of ADR-162)

## Context
Steady re-scoped the Steady Ventures plan. Instead of a rep team, Steady himself (or his
buddy) cold calls and closes the first deals. The first 14 days are a founder-led pilot:
- ONE offer: the AI missed-call follow-up bundle (text-back, booking, review requests). The
  price is an ESTIMATE: setup plus monthly.
- ONE niche.
- 20 to 30 calls a day.
- Demo first: a free branded demo per prospect, as a draft only.

Rep onboarding, commissions and training wait until the pilot closes one paid deal.
Jackson never calls, texts, emails or charges anyone.

## Decision
- **A Home card right under the Reality test: "Steady Ventures pilot: you call, Jackson
  preps".**
  - It shows the offer, niche, city and daily call target.
  - The stop rule appears as two progress bars (days of 14, calls of 200), with the text:
    *14 days or 200 calls with no booked consult: change the offer.*
  - The success line: one booked consult proves the pitch; one paid deal ends the pilot and
    opens reps.
- **Call tracker.** It counts calls, answered, interested, consults booked, demos sent and
  closed, as totals and today.
  - Each counter has +1. A -1 through the API undoes a mistake.
  - Revenue comes only from real revenue rows; TEST sales are excluded.
  - Zeros show as zeros.
- **Scored lead list from public listings only.**
  - **Find leads** runs the existing Google Maps search (Apify) for the niche in the city.
  - It waits for Steady's yes on the cost cap: $0.50 for 150 places. It refuses plainly if
    no city is set or APIFY_TOKEN is missing.
  - Listing facts (category, address, website, rating, reviews) are now kept on each lead.
  - Scoring:
    - has a phone: +30;
    - in the niche: +20;
    - small but established (10 to 150 reviews): +20, or fewer than 10 reviews: +10;
    - rating under 4.6 or none: +15;
    - no website: +15.

    Each lead shows why it scored.
  - Buttons on each lead: No answer, Answered, Interested, Consult booked, Demo sent,
    Closed, Not now, Do not call. They set the lead's stage and count in the tracker. Do
    not call sticks, and those leads drop to the bottom.
- **One-page call script.**
  - Rules: dial by hand; no autodialer or recorded voice; no texts to people who didn't
    reach out first; honour "don't call"; no promised results.
  - The call: opener, problem, pitch, demo ask, close, voicemail.
  - Seven objection answers.
  - It can be downloaded as `.md`.
- **Demo builder checklist and Draft demo.** Draft demo writes a free template, with no AI
  cost, using the prospect's name:
  - the missed-call text;
  - the booking page text;
  - the review request;
  - marked placeholders for the link and the price.

  The draft waits in Preview as an email draft. Jackson can never post or send it.
- **Warm lead.** Britney Worthington is recorded once, as interested with a DM already
  sent. No contact details are stored and nothing is researched about her. Steady updates
  her status with the buttons; the call buttons are hidden for her.
- **Niche default:** home services (HVAC and plumbing contractors), with the reason shown.
  Steady can change it and must set the city.
- **Reps deferred.** The "Switch on Steady Sales Team" card now says "Later": reps wait
  until the pilot closes one paid deal (a closed tap or real revenue).
- **The Steady Ventures plan** (Ideas, "What Jackson would do this week") now leads with the
  pilot. The $70 Meta test waits until the pilot closes a paid deal. The earlier posts and
  Instantly email drafts stay in Preview for later.

## Data
There are no migrations:
- leads are `contacts` rows (source `public_business_listing`; the warm lead is `inbound`);
- the pilot settings and tracker taps are owner-written `memory_records`;
- demo drafts are `content_items` (channel `email`, kind `demo`).

## Tests
`tests/test_founder_pilot.py` (10 tests) checks:
- the zeros, and that the warm lead is added once with no contact data;
- that a workspace without Steady Ventures has no pilot;
- the scoring order and reasons;
- that the lead search asks for the city, the key and the cost;
- that marking leads counts real numbers, Do not call sticks, and -1 undoes;
- the stop rule, and that a paid deal opens reps;
- that the demo waits in Preview and is never sent;
- the script;
- the Home card on desktop and phone.

Screenshots: `docs/console-shots/164-pilot/`.
