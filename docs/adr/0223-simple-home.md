# ADR-223: the simple Home, and the daily run that needs no button

## Context
Dec 11, 2026, Steady: "look how big jackson is and all the shit you gotta type i want it to
be stupid simple, like stupid simple. But I want it to have all that shit in the background
actually running and running good."

Where it stood:
- The app opened on Home, which held about 30 cards: real estate intake, brief, pipeline,
  outcomes, Deal Desk, Lead Hub, team, then the other businesses, launch, pilot, preview,
  week, kit and more. The bottom bar had five tabs.
- The deal finder (ADR-221) and the daily real-estate run (ADR-197) only ran when someone
  opened Home or pressed a button. "Find automatically" was off by default. Nothing ran on a
  timer.

## Decision
**One simple Home (`console/simple.js`, tab `start`).** The app opens on it. It shows:
1. whether Jackson is running (Global Stop) and one line on where things stand;
2. one big **Find deals** button: reads the sheriff sale lists now and scores every lead
   (`POST /app/simple/find`);
3. **Today's best deals**: the five best leads by score, each with its county, sale date,
   judgment and the plain reasons for its score, and one **Work it up** button that opens
   its property record (ADR-221);
4. **Send to investor**: the deals ready for her portal, each with one **Send** button and
   an in-page yes (ADR-209). If the portal link isn't set, it says so;
5. **Running on its own**: each background job, on or off, when it last ran, what it did,
   and when it runs next. One switch turns daily finding off or on;
6. **Everything else**: opens More.

Nothing on it needs typing. The bottom bar has two buttons: Home and More. The old Home
(tab `home`, every card it had), Ideas, Ops and Spend still open, from four big buttons at
the top of More, and every old link (`#home/...`) still works. Nothing was deleted.

**The daily run needs no button (`jackson_api/simple.py`, the autopilot).**
- It runs in the API process, because the daily run rewrites lead rows and only the API's
  database role may (ADR-019: the worker role may only add memory).
- It checks every 15 minutes. After 7 AM New York time, once a day per workspace that isn't
  on Global Stop, it reads the sheriff sale lists (when daily finding is on) and runs the
  daily pipeline: score, trace queue, letter drafts for Steady's yes. It does only the
  pipeline's free steps. Nothing is bought, sent, called, mailed or shared by it.
- Daily finding is now on unless Steady turns it off. The deployed image sets
  `AUTOPILOT=1` and `DEAL_FINDER_AUTO=1`; tests and local runs have both off, so no county
  site is called there.
- `/health` (public) shows `autopilot`: on or off, when it last checked and ran, whether it
  worked, and which county lists weren't read. Times and county names only, no lead data.

## Consequences
- Steady opens Jackson to one screen with three things to do. The rest is one tap away.
- The deal finder reads at most three pages per county once a day on its own (ADR-221's
  rule), plus any time he presses Find deals.
- The autopilot's last check lives in memory: after a restart `/health` shows no last run
  until the next check. The run records themselves stay in the database.
