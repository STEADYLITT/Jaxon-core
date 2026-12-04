# ADR-146: Track B-style ideas for every line; Jackson's top pick today on Home

Status: accepted (Dec 5)

## Context
The daily scan (ADR-061/091) returned up to 12 sourced ideas, often bunched in a few lines.
Only the Reality Test (ADR-126) ranked ideas the "can we sell it in 14 days" way, and only
for its one Track B pick. Home had no single "here is today's best bet".

## Decision
- The scan asks Claude to cover **every line** (at least one idea per line when the evidence
  supports one, at most 3 per line, 24 in total). Lines with no sourced idea are counted and
  said ("no sourced idea in today's scan"), never filled with unsourced ideas (Rule Zero).
- Each idea carries a **Track B-style test**: the offer (one sentence: what, to whom) and the
  first 3 drafts to make. The goal (1 real sale in 14 days), the $20 cap, no ad spend and the
  stop rule are fixed in code, not taken from the model. Real estate stays research only.
- `reality.score_idea` is the Track B scoring, now shared. `picks.today` ranks the ideas the
  latest scan touched (last 36 hours) and returns the top pick, the best idea per line and
  the coverage. If today's scan has nothing, the last pick is shown labelled with its date.
- Home shows **"Jackson's top pick today"**: title, line, price, odds, the offer, why (top 3
  reasons), anything blocking it, the test, sources (links), "Open the idea", and an
  expandable "Every line today: N of 11". The morning email carries the same block.

## Consequences
- One Claude call per scan still; the output is larger (more ideas, a small test per idea).
- Nothing new is posted, sent or charged: the pick is a suggestion; starting it still goes
  through the Reality Test / Launch approvals.
