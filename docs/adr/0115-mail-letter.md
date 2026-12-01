# ADR-115: The mail letter (City V3, part 4)

## Context
City V3 part 4: the envelopes that fly between Steady, Jaxon, departments and agents should
open into the real message they carry.

## Decision
Clicking a flying envelope (or the ✉ beside any ticker line) opens a Letter panel built
from that one event in the log:
- From, To and When: the event's real endpoints (Steady, Jaxon, a department, an agent,
  the Agent Factory) and its timestamp;
- the subject: the same wording as the ticker;
- the body: the event's own fields, labelled (question, why, amount, error, task, tool,
  model…). Ids, keys, tokens, secrets and hashes are never shown, and nested data is left
  out;
- "Open the run →" (the trace back to the command) and, for an approval, "Review in your
  inbox →". Approval and alert letters have a red seal.
If the event is no longer in the log, the letter says so; nothing is reconstructed.
Opening a letter sends nothing anywhere.
