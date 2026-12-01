# ADR-101: The draft quality gate (rules, no model cost)

## Context
A proposal in docs/STATUS.md: a second check before a draft reaches Approvals. Built as
rules so it costs nothing and runs on every Claude-written draft (ADR-090).

## Decision
`drafting.quality()` runs after Claude writes a draft and before it reaches Approvals:
- every number in the draft must appear in the real facts or the starting draft (dates
  and small counts up to 31 excepted), so Claude can't add "500 members" or "$9,999";
- every link must come from the facts;
- no shouting (three or more all-caps words that aren't codes or names from the facts) and
  no more than two exclamation marks;
- an email whose starting draft has the opt-out (reply STOP) must keep it.

It sits beside the existing checks (required facts kept, banned claims). A draft that fails
falls back to the plain template, and the approval card says exactly why. A passing card
says "quality gate passed (numbers, links, claims, tone)".

## Consequences
No model cost. Stricter than before: a Claude draft that rounds or re-states a number
differently falls back to the template; the card shows the number it tripped on.
