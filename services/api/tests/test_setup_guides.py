"""ADR-151: guided setup cards for Upload-Post, Resend and Telegram while keys are missing.
Names only, never values; the card goes away once every needed name is set."""

import os
from pathlib import Path

import pytest
from conftest import auth

from jackson_api import setup_guides as G

SHOTS = os.environ.get("CITY_SHOTS")
NAMES = {"UPLOADPOST_API_KEY", "UPLOADPOST_USER", "RESEND_API_KEY", "RESEND_FROM",
         "RESEND_WEBHOOK_SECRET", "TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET",
         "OWNER_TELEGRAM_ID", "TELEGRAM_CHAT_ID"}


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture()
def no_keys(monkeypatch):
    for n in NAMES:
        monkeypatch.delenv(n, raising=False)


def test_every_guide_names_real_connector_variables():
    from jackson_api.connections import CONNECTORS

    by_id = {c.id: c for c in CONNECTORS}
    for cid, g in G.GUIDES.items():
        c = by_id[cid]
        known = set(c.needs + [v for grp in c.any_of for v in grp] + c.optional)
        assert set(g["vars"]) <= known, cid
        required = {n for n, v in g["vars"].items() if not v.get("optional")}
        assert required == set(c.needs), cid  # the card asks for exactly what's needed
        for v in g["vars"].values():
            assert v["where"] and v["looks_like"]


def test_card_shows_what_is_left_and_disappears_when_done():
    g = G.guide("social", {})
    assert g["left"] == ["UPLOADPOST_API_KEY", "UPLOADPOST_USER"]
    assert g["summary"] == "2 of 2 to set, about 10 minutes"
    assert "Deploy" in " ".join(g["railway"]["steps"]) and "Test" in g["railway"]["steps"][-1]
    half = G.guide("social", {"UPLOADPOST_API_KEY": "secret-value-123"})
    assert half["left"] == ["UPLOADPOST_USER"]
    assert [v["set"] for v in half["vars"]] == [True, False]
    assert "secret-value-123" not in str(half)  # never a value
    assert G.guide("social", {"UPLOADPOST_API_KEY": "x", "UPLOADPOST_USER": "y"}) is None
    # an optional one (Resend's webhook secret) doesn't keep the card open
    assert G.guide("email", {"RESEND_API_KEY": "re_x", "RESEND_FROM": "a@b.c"}) is None
    assert G.guide("shopify", {}) is None  # no guide for that one


def test_connections_api_carries_the_card_without_values(client, world, h, no_keys,
                                                         monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_supersecretvalue_000")
    rows = {r["id"]: r for r in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=h).json()}
    assert rows["social"]["setup"]["left"] == ["UPLOADPOST_API_KEY", "UPLOADPOST_USER"]
    assert rows["email"]["setup"]["left"] == ["RESEND_FROM"]
    assert rows["gateway_telegram"]["setup"]["after"].startswith("Then press Connect")
    assert rows["telegram"]["setup"] is not None and rows["shopify"]["setup"] is None
    assert "re_supersecretvalue_000" not in str(rows)


def test_console_shows_the_card_with_copy_and_railway_steps(client, world, make_token,
                                                           no_keys):
    from test_console_ui import console

    with console(client, world, make_token(world.alice),
                 viewport={"width": 390, "height": 844}) as (page, errors):
        page.evaluate("location.hash = 'more'")
        card = page.wait_for_selector("#connections li[data-connector=social] .su51",
                                      timeout=15_000)
        text = card.inner_text()
        assert "UPLOADPOST_API_KEY" in text and "Copy name" in text
        assert "Press Deploy" in text and "press Test" in text
        assert "app.upload-post.com" in text
        assert page.locator("#connections li[data-connector=email] .su51 "
                            "li[data-var=RESEND_API_KEY]").count() == 1
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            card.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            card.screenshot(path=str(Path(SHOTS) / "phone-uploadpost-setup.png"))
            page.locator("#connections li[data-connector=gateway_telegram]").screenshot(
                path=str(Path(SHOTS) / "phone-telegram-setup.png"))
        assert not errors, errors
