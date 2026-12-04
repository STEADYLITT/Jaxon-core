"""Verification (Dec 4): (c) every Connections row: its Test works (or is plainly disabled
with the names it needs), the words are plain and MOCK is clearly labelled; (d) Approve,
Execute and Reject respond everywhere, on desktop and phone (Approve and Execute are also
in test_console_actions; Reject is added here)."""

import re

import pytest
from conftest import auth
from test_app_ideas import idea
from test_connections import configure_all, net, rows  # noqa: F401
from test_console_actions import SIZES, waiting_approvals
from test_console_ui import console
from test_whop import courses_biz

from jackson_api import connections as C


def said(out: dict) -> str:
    """What the Console shows for a test: the error, or the result's words."""
    if out.get("error"):
        return str(out["error"])
    r = out.get("result")
    if isinstance(r, dict):
        return " ".join(str(v) for v in r.values() if isinstance(v, str | int | float))
    return str(r or "")


UGLY = re.compile(r"Traceback|Exception|Error\(|\bNone\b|object at 0x|\{'|\[\]|undefined|NaN")


def test_every_test_button_answers_in_plain_words_without_keys(client, world, make_token,
                                                                net):  # noqa: F811
    h = auth(make_token, world.alice)
    for c in C.CONNECTORS:
        r = client.post(f"/tenants/{world.tenant_a}/admin/connectors/{c.id}/test", headers=h)
        assert r.status_code == 200, (c.id, r.status_code, r.text)
        out = r.json()
        words = said(out)
        assert words and len(words) < 400, (c.id, words)
        assert not UGLY.search(words), (c.id, words)
        if not out["ok"] and C.missing(c):  # says which names are missing
            assert any(n in words for n in C.missing(c)), (c.id, words)
    assert {v["mode"] for v in rows(client, world, h).values()} == {"MOCK"}


def test_with_keys_each_faked_service_tests_ok(client, world, make_token, net,  # noqa: F811
                                               monkeypatch):
    configure_all(monkeypatch)
    h = auth(make_token, world.alice)
    for cid in ("models", "shopify", "social", "email", "video"):
        out = client.post(f"/tenants/{world.tenant_a}/admin/connectors/{cid}/test",
                          headers=h).json()
        assert out["ok"], (cid, out)
        assert not UGLY.search(said(out)), (cid, out)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_every_connections_row_reads_plainly(client, world, make_token, net,  # noqa: F811
                                             monkeypatch, where):
    configure_all(monkeypatch)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'more'")
        page.wait_for_selector("#connections li[data-connector]")
        ids = page.eval_on_selector_all("#connections li[data-connector]",
                                        "els => els.map(e => e.dataset.connector)")
        assert set(ids) >= {c.id for c in C.CONNECTORS if c.id in ids} and len(ids) >= 15
        for cid in ids:
            row = page.locator(f"#connections li[data-connector='{cid}']").first
            text = row.inner_text()
            assert not UGLY.search(text), (cid, text)
            assert re.search(r"\b(LIVE|MOCK|ERROR)\b", text), (cid, text)  # the mode is said
            btn = row.locator("button.cx-test")
            if btn.count() and not btn.first.is_disabled():
                btn.first.click()
                page.wait_for_function(
                    "(id) => /last test (OK|failed)|ok|couldn't|failed/i.test("
                    "document.querySelector(`#connections li[data-connector='${id}']`)"
                    ".innerText)", arg=cid, timeout=15_000)
            elif btn.count():
                assert "MOCK" in text and "needs" in text, (cid, text)  # why it's disabled
        assert errors == [], errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_reject_an_approval_responds(client, world, make_token, maker, owner_db, drain, where):
    waiting_approvals(client, world, owner_db, maker, make_token)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.on("dialog", lambda d: d.dismiss())
        page.wait_for_selector("#approvals li button:has-text('Reject')")
        before = page.locator("#approvals li").count()
        page.locator("#approvals li button:has-text('Reject')").first.click()
        page.wait_for_selector("#ask44[open] button.ok", timeout=5000)
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.ok:has-text('Rejected')", timeout=15_000)
        page.wait_for_timeout(1500)
        assert page.locator("#approvals li").count() == before - 1
        assert errors == [], errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_reject_an_idea_responds(client, world, make_token, owner_db, drain, where):
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.on("dialog", lambda d: d.dismiss())
        page.evaluate(f"location.hash = 'ideas/{oid}'")
        page.wait_for_selector("#idea-reject")
        page.click("#idea-reject")
        page.wait_for_selector("#ask44[open]:has-text('Reject')", timeout=5000)
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.ok:has-text('Rejected')", timeout=15_000)
        r = client.get(f"/tenants/{world.tenant_a}/app/ideas",
                       headers=auth(make_token, world.alice)).json()
        assert r["counts"]["rejected"] == 1
        assert errors == [], errors
