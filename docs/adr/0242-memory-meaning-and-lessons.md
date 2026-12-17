# ADR-242: Jackson remembers what happened and finds it by meaning

## Context
Dec 16, Steady: "I want Jackson to be as smart as me. So where he's like, Pat, we should
delete this. There's no point for it, and this is why." Dec 17: "KEEP WORKING ON ALL MY
STUFF HIS STUFF AND JACKSON."

Before this change, two gaps kept Jackson from learning:
- `memory.recall` matched only the exact words of the query (ORed, by stem) and ranked by
  that match alone. "Seller" never found "homeowner", "TikTok" never found "video", a name
  like BIDYARD or PropStream that the stemmer mangles could come back empty, and a launch
  kit's JSON state, which repeats the idea's words many times, outranked a one-line fact
  Steady told Jackson himself.
- Nothing wrote down how a launch ended. A launch killed after 30 days with no sales left an
  audit event and nothing the planner reads, so the next plan for the same kind of idea
  started from zero. The same went for ideas Steady passed on: his note was kept in the
  audit trail only.

## Decision
- **Meaning search.** `recall` still searches any of the query's words, now as a prefix of
  each stem, drops filler words, and adds the words that mean the same thing in Steady's
  businesses (house/home/property, seller/owner/homeowner/lead, deal/flip/wholesale/
  auction/sheriff, video/clip/reel/tiktok, influencer/creator/character/persona and so on).
  If the text search finds nothing, a plain contains-match on content and key catches names
  and codes. The signature is unchanged, so the planner, the worker and `/memory` all get it.
- **Ranking.** Text relevance comes first: the rank is divided by the log of the memory's
  length (so a long dump that repeats a word doesn't win), then scaled by what kind of
  memory it is (Steady's preferences and decisions and Jackson's lessons up, raw tool
  output down), by whether Steady said it himself, and a little by how new it is. A JSON
  state record (a launch kit, a funnel) is read by its key, not recalled, so it is scaled
  down to 0.3. A boost never lifts a poor match over a good one.
- **Lessons.** `lessons.py` turns real audit events into one-sentence lessons:
  - a launch that was killed by a kill rule, used up its budget, reached the end of its
    window or was stopped by Steady: its title, the idea it came from, why it ended, days
    run, spend, sales and revenue from `launches.metrics`, and "change the offer, the
    audience or the channel before trying again" when it made no sales;
  - an idea Steady passed on: its title and category and his note, or "gave no reason".
  Each event makes at most one lesson (key `lesson:auto:<event id>`), so the sweep can run
  any number of times. Passes and his stops are marked as his (source owner); launch
  outcomes as Jackson's run. Nothing is guessed: no event, no lesson.
- The lesson sweep runs in the API process with the app role, right after the kit sweep
  (the worker role cannot write memories, ADR-019), looks back 90 days, skips stopped
  workspaces, and never changes a launch, an idea or a setting.

## Proof
`tests/test_lessons_e2e.py` runs one opportunity end to end on real Postgres with only the
provider checks faked (no keys, no spend): an AI influencer idea Jackson found with two
sourced signals, Steady's kit from it, one standing approval ($3 a day, $75 a month), setup
checked, his Run it tap, a live launch, 31 days with no sales, the kill rule ends it, the
sweep writes one lesson with the real numbers (and nothing on a second run), and a plan
asked in other words ("another creator persona on short videos") recalls that lesson
first, ahead of the kit's own state record and a tool result. A second test does the same
for an idea Steady passed on with a note.

## Not in this change
- No embeddings or vector index. Synonyms are a short, readable list; if recall still
  misses, pgvector is the next step and needs an embeddings key (his to add, his spend).
- Lessons don't yet change a kill rule or a budget by themselves. They are read by the
  planner; any change to money or rules still waits on Steady's yes.
