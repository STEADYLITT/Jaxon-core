"""The REALITY TEST card on Home and Jackson's top 3 on Ideas (ADR-126), desktop and phone.
Test data is a sandbox: every number on the card comes from these rows."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_reality import idea, live_hands, netlify_fake  # noqa: F401
from test_whop import courses_biz

from jackson_api.connectors import hosting
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "126-reality"


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_reality_card_and_pick(client, world, make_token, maker, owner_db, drain, where,
                               live_hands, monkeypatch):  # noqa: F811
    import httpx

    monkeypatch.setattr(hosting, "_new_client", lambda: httpx.Client(
        transport=httpx.MockTransport(netlify_fake([]))))
    courses_biz(owner_db, world, name="Steady Trades University")
    idea(owner_db, world, "Estimating mini-course", "courses", 29, prob=0.6)
    idea(owner_db, world, "Pricing calculator app", "factory", 19, prob=0.4)
    idea(owner_db, world, "Handmade tool rolls", "ecommerce", None, prob=0.9)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    OUT.mkdir(parents=True, exist_ok=True)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#reality44 [data-track=a] [data-num='Real sales'] b")
        page.wait_for_selector("#reality44 [data-track=b] [data-step=preview].done")
        assert page.text_content("#reality44 [data-track=a] [data-num='Real $ in'] b") == "$0.00"
        assert "PLACEHOLDER" in page.text_content("#reality44 [data-track=a]")
        assert "Estimating mini-course" in page.text_content("#reality44 [data-track=b]")
        page.locator("#reality44").screenshot(path=str(OUT / f"{where}-home-reality.png"))
        page.fill("#rt-checkout-url", "https://steady.example/enroll")
        page.click("#reality44 .rt-checkout button")
        page.wait_for_selector("#toast44.ok:has-text('Checkout link set')")
        page.evaluate("location.hash = 'ideas'")
        page.wait_for_selector("#pick44 .pick-row.picked")
        assert "PICK · Estimating mini-course" in page.text_content("#pick44 .pick-row.picked")
        page.locator("#pick44").screenshot(path=str(OUT / f"{where}-ideas-pick.png"))
        assert errors == [], errors
