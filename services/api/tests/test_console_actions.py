"""Approve and EXECUTE in the console always give visible feedback (ADR-124).

Steady clicked APPROVE and EXECUTE on the live console and nothing happened. Two causes:
EXECUTE used the browser's native confirm(), which embedded/automated browsers suppress
(it returns false at once, so the click silently did nothing), and Approve swallowed every
failed request (an async handler with no catch). These tests run the real console in a
browser that dismisses native dialogs, on desktop and phone sizes, and assert a visible
in-page confirm, then a visible result or a visible error with its reason."""

from pathlib import Path

import pytest
from conftest import auth
from test_app_ideas import idea
from test_console_ui import console
from test_drafting import ends
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.worker import Worker

OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "124-click-feedback"
SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}


def waiting_approvals(client, world, owner_db, maker, make_token):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=auth(make_token, world.alice),
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_approve_shows_a_confirm_then_approved(client, world, make_token, maker, owner_db,
                                              drain, where):
    waiting_approvals(client, world, owner_db, maker, make_token)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.on("dialog", lambda d: d.dismiss())  # an embedded browser: native dialogs never show
        page.wait_for_selector("#approvals li button:has-text('Approve')")
        before = page.locator("#approvals li").count()
        page.locator("#approvals li button:has-text('Approve')").first.click()
        page.wait_for_selector("#ask44[open] button.ok", timeout=5000)  # a visible confirm
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-approve-confirm.png"))
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.ok:has-text('Approved')", timeout=15_000)
        page.screenshot(path=str(OUT / f"{where}-approved-toast.png"))
        page.wait_for_timeout(1500)
        assert page.locator("#approvals li").count() == before - 1
        assert errors == [], errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_a_failed_approve_says_why(client, world, make_token, maker, owner_db, drain, where):
    waiting_approvals(client, world, owner_db, maker, make_token)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.wait_for_selector("#approvals li button:has-text('Approve')")
        # the server refuses (e.g. it was already decided elsewhere): the reason must show
        page.route("**/decision", lambda route: route.fulfill(
            status=409, content_type="application/json",
            body='{"detail": {"code": "already_decided", '
                 '"message": "approval is already approved"}}'))
        page.locator("#approvals li button:has-text('Approve')").first.click()
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.err:has-text('already approved')", timeout=10_000)
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-approve-error.png"))
        assert errors == [], errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_execute_shows_a_confirm_then_executing(client, world, make_token, owner_db, drain,
                                                where):
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.on("dialog", lambda d: d.dismiss())
        page.evaluate(f"location.hash = 'ideas/{oid}'")
        page.wait_for_selector("#idea-execute")
        page.click("#idea-execute")
        page.wait_for_selector("#ask44[open]:has-text('Execute')", timeout=5000)
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-execute-confirm.png"))
        page.click("#ask44 button.ok")
        page.wait_for_selector("#tab-ops .pipe-head", timeout=20_000)  # the pipeline opens
        assert "#ops/launch/" in page.evaluate("location.hash")
        assert errors == [], errors


def test_cancelling_the_confirm_changes_nothing(client, world, make_token, owner_db, drain):
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate(f"location.hash = 'ideas/{oid}'")
        page.click("#idea-execute")
        page.click("#ask44 button.cancel")
        page.wait_for_selector("#ask44:not([open])", state="attached")
        page.wait_for_timeout(800)
        assert page.evaluate("location.hash").startswith("#ideas/")
        r = client.get(f"/tenants/{world.tenant_a}/app/ideas/{oid}",
                       headers=auth(make_token, world.alice)).json()
        assert r["launch"] is None  # nothing was executed
        assert errors == [], errors
