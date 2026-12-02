"""ADR-077: Shopify (drafts only), YouTube and Follower analytics show LIVE everywhere Steady
looks: Connections, the City and the morning page. Follower analytics is LIVE only when a
platform it reads is really configured; the rest are named with their missing keys."""

import pytest
from conftest import auth

LIVE_ENV = {"SHOPIFY_STORE_DOMAIN": "steady.myshopify.com",
            "SHOPIFY_ADMIN_API_TOKEN": "shpat_" + "s" * 30,
            "YOUTUBE_API_KEY": "yt-" + "k" * 30, "YOUTUBE_CHANNEL_IDS": "UC1",
            "PLATFORM_ANALYTICS": "youtube,instagram"}


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture()
def live_env(monkeypatch):
    for k in ("META_ACCESS_TOKEN", "INSTAGRAM_USER_IDS", "TIKTOK_DISPLAY_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    for k, v in LIVE_ENV.items():
        monkeypatch.setenv(k, v)


def modes(client, world, alice):
    rows = client.get(f"/tenants/{world.tenant_a}/admin/connectors", headers=alice).json()
    return {r["id"]: r for r in rows}


def test_connections_show_the_three_live_and_name_instagrams_keys(client, world, alice,
                                                                   live_env):
    m = modes(client, world, alice)
    assert m["shopify"]["mode"] == "LIVE" and "drafts only" in m["shopify"]["note"]
    assert m["youtube"]["mode"] == "LIVE"
    a = m["analytics"]
    assert a["mode"] == "LIVE" and a["note"].startswith("reads YouTube")
    assert "Instagram (META_ACCESS_TOKEN + INSTAGRAM_USER_IDS)" in a["note"]
    assert "shpat_" not in str(m) and "yt-kkk" not in str(m)  # names only, never values


def test_analytics_is_not_live_on_the_platform_list_alone(client, world, alice, monkeypatch):
    for k in ("YOUTUBE_API_KEY", "YOUTUBE_CHANNEL_IDS", "META_ACCESS_TOKEN",
              "INSTAGRAM_USER_IDS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PLATFORM_ANALYTICS", "youtube")
    a = modes(client, world, alice)["analytics"]
    assert a["mode"] == "MOCK" and a["missing"] == ["YOUTUBE_API_KEY", "YOUTUBE_CHANNEL_IDS"]


def test_city_and_morning_page_list_whats_live(client, world, alice, live_env):
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    ids = {c["id"] for c in s["connected"]}
    assert {"shopify", "youtube", "analytics"} <= ids
    m = client.get(f"/tenants/{world.tenant_a}/companies-morning", headers=alice).json()
    first = m["text"].splitlines()[0]
    assert first.startswith("CONNECTED (LIVE): ")
    for name in ("Shopify store (drafts)", "YouTube (clip scouting)", "Follower analytics"):
        assert name in first
    b = client.get(f"/tenants/{world.tenant_a}/ideas/brief/preview", headers=alice).json()
    assert "CONNECTED (LIVE): " in b["text"] and "Follower analytics" in b["text"]


def test_a_failed_test_is_not_live_in_the_city(client, world, alice, live_env, monkeypatch):
    from jackson_api import connections as C

    def boom(ctx):
        raise C.TestFailed("Shopify refused the token")
    monkeypatch.setattr(C.BY_ID["shopify"], "test", boom)
    client.post(f"/tenants/{world.tenant_a}/admin/connectors/shopify/test", headers=alice)
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    assert "shopify" not in {c["id"] for c in s["connected"]}


def test_the_city_hud_shows_live_services(client, world, make_token, maker, owner_db, drain,
                                          live_env):
    from test_city_ui import city

    with city(client, world, make_token(world.alice)) as (page, problems):
        page.click("#live-drawer > summary")  # ADR-122: the LIVE list is a drawer
        el = page.wait_for_selector("#live-drawer")
        assert {"shopify", "youtube", "analytics"} <= set(el.get_attribute("data-live").split(","))
        assert "Shopify store (drafts)" in el.text_content()
        assert problems == [], problems


def test_share_link_never_sees_connections(client, world, alice, live_env, monkeypatch):
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "s" * 40)
    r = client.post(f"/tenants/{world.tenant_a}/city/shares", headers=alice,
                    json={"business_id": str(world.biz_a), "days": 7})
    s = client.get(f"/city/share/{r.json()['token']}/state").json()
    assert "connected" not in s
