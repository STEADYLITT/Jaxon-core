# Jackson's helper

Runs on one Windows computer. When Steady says "go" on Jarvis, it opens Jackson's four browser
windows, two on each monitor below the TV, moves through the pages where people can follow it,
and starts and stops the recordings. Why it works this way: `docs/adr/0265-browsers.md`.

## What it will never do

- Open a site that isn't on the safe on camera list in Jarvis.
- Press anything that sends, posts, buys, pays, saves, changes, deletes, accepts or signs in.
- Type anywhere but a search box. It never types a password.
- Use Steady's own Chrome profile. Each window has a fresh one of its own.
- Keep going on its own: if Jackson can't be reached, the windows close and recording stops.

## Set up, once

1. In Jarvis: **Browsers**, **Set up**, **Get a link code**. It shows one line; run it on the
   computer within 15 minutes.
2. `jackson-helper screens` shows which screen it takes for the TV. Change it in Jarvis.
3. Add the sites that are fine on camera, and a page for each window.
4. For a site that needs a login, press **Sign in there yourself** in Jarvis. The window opens
   uncovered, nothing is recorded, and the login stays in that window's own profile.
5. `jackson-helper` runs it. A shortcut in the Startup folder keeps it running.

## Recording

One OBS for each screen, since one OBS records one picture. For each: a screen capture of that
screen as its only scene, saved under its own profile and scene collection, then started with

    obs64.exe --multi --profile TV --collection TV --websocket_port 4455 --websocket_password ...

and the next two on ports 4456 and 4457. Then `jackson-helper obs 4455 4456 4457` asks for the
password once and keeps it on this computer. If any one of the three can't start, none do.

## Tests

    pip install -e ".[dev]" && python -m playwright install chromium && pytest

They drive a real browser against pages made in the test, with OBS faked at its wire format.
`.github/workflows/helper.yml` runs them on Windows and packs `jackson-helper.exe`.
