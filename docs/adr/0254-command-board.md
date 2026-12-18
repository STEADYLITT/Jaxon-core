# ADR-254: The Command board (Jackson's whole company as one live Jarvis board)

## Context
Steady (Dec 18): Jackson "needs to look way cooler", "top of the line so I can promote
this", "a Jarvis futuristic style board" with lines webbing through it; "not just 3D". Each
leg has three sub-legs. He sent five style references (a Jarvis HUD with a glowing core, a
tiered agent workflow, a hologram assistant, an agent orchestration board, a network graph)
and asked that when he talks to Jackson "an AI holo person comes up and I talk with it".

All seven legs were already built and merged (ADR-247 to ADR-253, 47 agents, all off). They
looked missing because their cards only live under More > Everything, and the CEO board's
brain map only shows agents that had a job in the last 24 hours.

## Decision
- `galaxy.py` maps every agent of every leg to its leg's Lead and one of three sub-legs
  (taken from Steady's whiteboard: Research = Trends, Competitors, Ideas; Offers = Offer
  sheets, Pages, Checkout; Marketing = Ads, Emails & DMs, Content; Sales = Cold email,
  Booking calls, Checkout; Delivery = Onboarding, Access, Support; Retention = Upsell,
  Follow-up, Community; Data = Revenue, Ad spend, Converting). No agent was missing; no new
  agents were made. A test fails if a leg gains an agent that isn't placed.
- `GET /tenants/{t}/app/galaxy` reads each leg's own board (real switches, keys as NAMES
  only, drafts waiting) and the last 7 days of what agents really wrote: drafts in Preview
  tagged by their agent, and the Research and Data reports.
- A **Command** tab next to CEO draws it on a 2D canvas (no WebGL, smooth on a laptop):
  Jackson as a glowing orb at the core, the seven legs, their sub-legs and agents webbed by
  light, keys at the rim (green set, red missing), HUD panels (agents on by leg, runs per
  day, keys set and missing, what's waiting on Steady), a command box, a live activity list,
  a **Tiers** view (Jackson, then legs and leads, sub-legs, agents in bands), and leg tiles.
  Tapping a leg opens its Lead and three sub-legs with each agent's real Switch.
- Real data vs decoration: a beam runs from an agent to Jackson only when that agent wrote
  something; "Replay week" replays this week's real runs and says so on screen; flow along a
  leg only runs while one of its agents is switched on. The spin, sweep, rings, dust, orbit
  arcs and scan lines are decoration and carry no data.
- **Talk to Jackson** (`holo.js`): a holographic figure (drawn from simple shapes, our own
  design) stands up, listens through the browser's speech recognition, answers from
  `POST /jarvis/ask` (read-only, real rows; it now also answers about legs, agents and
  missing keys) and speaks while its mouth and a voice ring move. A proposed command is
  shown, never sent.
- Voice: the browser's built-in voice by default, free. The ElevenLabs voice is offered only
  when `GET /jarvis/voice` says it's already set up in Railway, and stays off until Steady
  ticks it (it uses his ElevenLabs credits on every reply). No new paid service.

## Consequences
- Nothing new can post, send, spend or switch anything on except the existing owner-only
  switches. The board polls every 15 seconds while it's open.
- CI keeps the board's screenshots (`command-board-shots`); they are of test data.
