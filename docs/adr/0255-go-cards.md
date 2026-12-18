# ADR-255: GO cards, and the Command board is the first screen

Status: accepted (Dec 18 2026)

## Context

Steady, Dec 18: "I don't like it so much reading. I need to know what it wants to do, why,
and then I hit go and it says okay, sending emails now, posting this now, making this now,
simple, then when done a link to whatever it did." His live home was the CEO board: a gold
brain map showing only the four agents with jobs in the last day, beside a "Hey Steady"
plan card that printed every step, cap and rule as one wall of text. The Command board
(ADR-254), with all seven legs and 47 agents, sat one tab over.

## Decision

- The app opens on the Command board (`#galaxy`), first in the tab bar. CEO is one tap away.
- `console/gocard.js` turns what `GET /app/ceo` proposes into cards: "Jackson wants to",
  one line, one line of why, chips (the dollar caps when it can spend, and that emails, DMs
  and posts still wait for his yes), GO and Skip. The full plan sits behind "Full plan".
- GO on a launch is his existing Run it tap (`POST /app/ceo/kits/{id}/run`, owner only, caps
  already set when he approved it). The card then follows the real job
  (`GET /jobs/{run_id}`): "Starting it now", "Working on: ...", and on done "Done." with a
  link to what it is doing. A job that waits on a yes says so and links to Approvals.
- Ideas and deals get a card whose button opens the plan or the deal; nothing runs from them.
- Skip hides a card on that device until the next day. It changes nothing on the server.
- The Command board shows up to three cards in an "Up next" strip under its numbers. The CEO
  board leads with the same cards in place of the brain map and the long plan card.

## Not done here

GO for drafted posts and emails still goes through the existing Preview and Approvals
screens; each team's drafts have their own approve rules. Moving those onto GO cards is a
next step, one leg at a time, because each send needs its own live line and result link.
