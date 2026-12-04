# ADR-162: Marketing mode (Steady Ventures first)

## Context
Steady asked for marketing plans per offer, in this order: the dev agency (Steady Ventures),
then the Replay trainer (sold as a practice tool), then the stock trading classes and the
free-class webinar. Two corrections followed:
- Steady Ventures already exists. Bookings go through Atom Labs Studio (Quinton's calendar),
  cold email runs in Instantly, and reps are 1099 at $1,000 commission per closed deal.
  Jackson is the marketing layer only: no outreach engine. The AI sales coach is a fourth
  offer.
- Steady Sales Team has not been used. Its numbers are real zeros. The coach is piloted with
  Steady himself, his first reps, or one friendly local business. Nothing here sends or
  calls.

## Decision
- **The plans (`marketing_plans.py`).** Each plan has:
  - goal, audience, offer ladder, funnel, channels and a weekly calendar;
  - 10 hooks and 3 funnels;
  - ad concepts with a small test budget that needs Steady's yes;
  - lead magnets, outreach drafts, partners, how to scale, and the rules it follows.
- **Steady Ventures** has four offers. All prices are ESTIMATES for Steady to confirm:
  - a fast local website with booking;
  - AI lead follow-up and booking;
  - done-for-you social content;
  - an AI sales coach (a free pilot first).
- **The Steady Ventures 14-day plan** has one success metric and one stop rule. Its ad test
  is $10 a day for 7 days ($70) on Meta, created paused and live only after Steady's yes.
- **Sources** are cited on each plan and never copied:
  - the playbook follows Wojo Media's public posts (offer, landing page, creative and KPIs
    together; test, promote, kill; judge ads on lead quality);
  - ad rules follow Meta's ad standards, TikTok's financial-services policy and Google's
    financial-services verification;
  - claims follow the FTC on earnings claims and fake reviews;
  - email follows CAN-SPAM (postal address, opt-out) and Instantly's slow ramp for new
    domains;
  - there are no cold texts (FCC/TCPA).
- **Ideas.** Each plan is a pending idea with its cost to execute. It shows "no estimate yet
  (no data)" instead of a made-up chance. The idea page shows the whole plan section by
  section.
- **Preview.** Steady Ventures' first drafts wait in Preview: 3 Facebook posts and 3
  Instantly emails.
  - Posts carry a marked `[BOOKING LINK: PLACEHOLDER ...]`. Any marked placeholder link now
    blocks Post, not only the checkout one.
  - Email drafts can never be posted by Jackson (`409 email_is_yours`). Steady loads them
    into Instantly himself.
- **Home cards.**
  - **What Jackson would do this week**: each item says "You" or "Jackson".
  - **Steady Ventures: 14-day plan**:
    - real counts of booked calls (Steady logs them; the calendar is Atom Labs'), paid
      projects (real revenue rows only, test sales excluded), posts out and drafts waiting;
    - the success metric and the stop rule;
    - **Start**, **I got a booked call**, and **Download the offer page (draft)**.
  - **Switch on Steady Sales Team**: six counters that are real zeros and an 8-step
    checklist Steady ticks.
- **The offer page** is a one-page draft that is downloaded, not published. It is marked
  `noindex` and shows a DRAFT banner. Its only examples are placeholders for Steady's real
  builds (the tattoo shop and Lana McKenna sites) until he sends the URLs.

## Consequences
- Nothing posts, sends, calls or pays. Posts still need the Preview yes and a real booking
  link. Ads are drafted paused. Email stays in Instantly under Steady's hand.
- The Replay trainer and classes plans wait in Ideas until Steady Ventures has run its 14
  days.

## Tests
`tests/test_marketing.py` (8 tests) checks:
- the plans are added once, in order, with their cost;
- the drafts wait in Preview, and Post is refused for the placeholder link and for email;
- the sprint counts are real, and the success and stop-rule states show;
- the Sales Team numbers are zeros and the checklist ticks;
- the offer page is a noindex draft;
- the week card;
- the Home cards on desktop and phone.

Screenshots: `docs/console-shots/162-marketing/`.
