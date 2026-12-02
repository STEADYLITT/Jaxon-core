"""ADR-128: selling on Whop starts now, so the first real sale must show on Home within
seconds. A signed Whop payment.succeeded webhook arrives while Home is open: Home shows it
(the City lights up from the same event)."""

import time

from test_console_ui import console
from test_whop import courses_biz, signed, whop  # noqa: F401


def test_a_real_whop_sale_shows_on_home_within_seconds(client, world, make_token, owner_db,
                                                        whop):  # noqa: F811
    biz = courses_biz(owner_db, world, name="Steady Trades University")
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#reality44, #tab-home .kpi44")
        page.wait_for_timeout(1500)  # the listener connects from now (no replay of old events)
        pay = {**whop.payments[0], "id": "pay_live", "metadata": {
            "jackson_business_id": str(biz)}}
        raw, h = signed({"id": "msg_live", "type": "payment.succeeded", "api_version": "v1",
                         "timestamp": "2026-12-02T00:00:00Z", "data": pay})
        t0 = time.monotonic()
        assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                           headers=h).status_code == 200
        page.wait_for_selector("#toast44.ok:has-text('New sale: $49.00')", timeout=15_000)
        assert time.monotonic() - t0 < 15
        assert errors == [], errors
