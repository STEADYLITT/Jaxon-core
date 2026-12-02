# ADR-122: A calmer City (declutter pass)

## Context
Steady looked at the live /city. The left-hand LIVE list, the edge gauges ("50/50 AGENTS
ONLINE", "1% BUDGET USED"), the five buttons (What did I spend on, Work timeline, Live
data, Safety, Launch readiness), the FOR LEASE signs and the CEO label all overlapped.
FOR LEASE signs were everywhere and read as noise.

## Decision
- **LIVE drawer.** The LIVE list collapses into one small "● LIVE n" chip, top left
  (amber dot when the worker is offline or restarted; "AI paused" when the cost guard
  holds work). Opening it shows the live connections, the worker/deploy line, AI spend
  and the five links. Closed by default.
- **Edge gauges are bars only.** Their numbers repeated the top HUD; now they are thin
  lit bars low on the edges, the value on hover (title and aria-label). Red still only
  for failures.
- **FOR LEASE only in a neighborhood view**, and only that neighborhood's empty lots;
  the neighborhood camera frames its blocks and its lots. The world view shows none.
- **Districts read as districts.** Each block has a lit kerb outline in its district's
  colour and a slightly stronger tint; one glowing name per district. Back Bay's name
  sits beside the CEO tower rather than on its label; the side names stay on-screen on
  phones.
- A screenshot test checks that nothing on the left (drawer, gauges, clock), the HUD
  stats, the yes ring and the toggles overlap, and that the world view has no lease
  signs.
