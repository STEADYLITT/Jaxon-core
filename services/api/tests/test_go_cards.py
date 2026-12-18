"""ADR-255: GO cards. Steady (Dec 18): "I need to know what it wants to do, why, and then I
hit go, and it says okay ... doing this now ... then when done a link to whatever it did."
Each card: what Jackson wants to do, one line of why, the dollar caps when it can spend, GO
and Skip; GO shows a live line from the real job and ends on a link. The board's own JSON is
read from the API; the test adds one runnable launch to it (a ready launch needs the full
setup flow, which test_idea_launch covers) and answers the run and the job itself, so this
checks the card, not the launch machinery. Screenshots go to GALAXY_SHOTS when set."""

import json
import os
import re
from pathlib import Path

from conftest import auth
from test_console_ui import console

SHOTS = os.environ.get("GALAXY_SHOTS")
PHONE = {"width": 390, "height": 844}
KIT = "11111111-2222-3333-4444-555555555555"


def launch():
    return {
        "id": KIT, "title": "TEST launch: get the first booked calls", "status": "ready",
        "department": "sales", "thin": False, "can_run": True, "running": False,
        "caps": {"daily_usd": 3, "monthly_usd": 3, "set_at": None,
                 "words": "$3 a day, $3 a month, set when you approved it"},
        "does": ["Pick the pilot city (pending)", "Call 20 a day from the scored list (pending)"],
        "every_day": ["Research what's working", "Draft today's work"],
        "contacts": "Nobody on its own. Every email, DM or reply to a real person waits.",
        "posts": "Posts nowhere yet: no channel is set.",
        "money": "Sells: TEST website build.", "stop_rule": "Stops after 30 days with no sale.",
        "waiting_on": [],
    }


def board_with_launch(client, world, make_token):
    b = client.get(f"/tenants/{world.tenant_a}/app/ceo",
                   headers=auth(make_token, world.alice)).json()
    b["launches"] = [launch()] + b["launches"]
    b["pitches"] = [{"id": "22222222-3333-4444-5555-666666666666", "title": "TEST idea",
                     "verdict": "BEST", "say": "Hey Steady, TEST idea sells. More words.",
                     "why": "x"}] + b["pitches"]
    return b


def wire(page, board, job_states):
    """Serve the board, the Run it tap and the job it starts."""
    calls = {"run": 0, "job": 0}

    def ceo(route, request):
        if request.method == "GET":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(board))
        else:
            route.fallback()

    def run(route, request):
        calls["run"] += 1
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"id": KIT, "job": {"run_id": "run-1", **job_states[0]}}))

    def job(route, request):
        i = min(calls["job"], len(job_states) - 1)
        calls["job"] += 1
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"run_id": "run-1", **job_states[i]}))

    page.route(re.compile(r".*/app/ceo$"), ceo)
    page.route(re.compile(rf".*/app/ceo/kits/{KIT}/run$"), run)
    page.route(re.compile(r".*/jobs/run-1$"), job)
    return calls


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{SHOTS}/{name}.png")


QUEUED = {"state": "queued", "label": "Queued", "reason": "starts in a moment", "title": "x"}
RUNNING = {"state": "running", "label": "Running", "reason": "working on: drafting the first "
           "emails", "title": "x"}
DONE = {"state": "done", "label": "Done", "reason": "finished", "title": "x"}


def test_go_card_says_what_why_cost_then_live_line_then_link(client, world, make_token):
    b = board_with_launch(client, world, make_token)
    with console(client, world, make_token(world.alice),
                 viewport={"width": 1600, "height": 1000}) as (page, errors):
        calls = wire(page, b, [QUEUED, RUNNING, RUNNING, RUNNING, DONE])  # two pollers read it
        page.evaluate("localStorage.removeItem('go255.skip'); location.hash = 'galaxy'")
        card = "#gx-go .go[data-kind=launch]"
        page.wait_for_selector(card)
        text = page.inner_text(card)
        assert "Jackson wants to".lower() in text.lower()
        assert "Start: TEST launch: get the first booked calls" in text
        assert "Sells: TEST website build." in text  # the one line of why
        assert "Spends up to $3 a day, $3 a month" in text  # money shows before GO
        assert "wait for your yes" in text
        assert not page.is_visible(f"{card} .go-more dl")  # the full plan sits behind a tap
        assert page.locator("#gx-go .go[data-kind=idea] a.go-go[href='#ideas/"
                            "22222222-3333-4444-5555-666666666666']").count() == 1
        shot(page, "go-cards-desktop")
        assert calls["run"] == 0  # nothing runs before GO
        page.click(f"{card} .go-go")
        page.wait_for_selector(f"{card} .go-live.run")
        page.wait_for_selector(f"{card} .go-live:has-text('Working on: drafting the first')")
        shot(page, "go-cards-running")
        # ADR-257: done says what finished and links to what it made (the launch plan)
        page.wait_for_selector(f"{card} .go-live.ok:has-text('Done: Finished') "
                               "a.go-link[href^='#ops']:has-text('See what it made')",
                               timeout=20_000)
        shot(page, "go-cards-done")
        assert calls["run"] == 1
        # Skip hides a card on this device and changes nothing on the server
        page.click("#gx-go .go[data-kind=idea] button:has-text('Skip')")
        assert page.locator("#gx-go .go[data-kind=idea]").count() == 0
        assert "idea:22222222" in page.evaluate("localStorage.getItem('go255.skip')")
        assert errors == []


def test_ceo_board_leads_with_go_cards_not_the_long_plan(client, world, make_token):
    b = board_with_launch(client, world, make_token)
    with console(client, world, make_token(world.alice), viewport=PHONE) as (page, errors):
        wire(page, b, [DONE])
        page.evaluate("localStorage.removeItem('go255.skip'); location.hash = 'ceo'")
        page.wait_for_selector("#tab-ceo .jv-up .go[data-kind=launch]")
        assert page.locator("#tab-ceo .jv-hey").count() == 0  # the wall of text is gone
        assert page.locator("#tab-ceo .jv-map").count() == 0  # and so is the 4-agent map
        page.click("#tab-ceo .go[data-kind=launch] .go-more summary")
        assert page.is_visible("#tab-ceo .go[data-kind=launch] .go-more dl")
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1
        shot(page, "go-cards-ceo-phone")
        assert errors == []
