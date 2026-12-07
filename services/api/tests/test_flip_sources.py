"""ADR-189: Pennsylvania lead sources for Akeem (public only, each with its next step) and
the paste-in lead inbox. Nothing is bought, looked up, called, mailed or bid."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api.flip_leads import SOURCES, parse

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "189-flip-sources"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def test_every_source_is_public_with_steps():
    keys = [s["key"] for s in SOURCES]
    assert keys == ["mls", "sheriff", "tax", "probate", "code", "d4d", "wholesalers"]
    for s in SOURCES:
        assert s["steps"] and s["where"] and s["cadence"] and s["note"], s["key"]
        assert all(link.startswith("https://") for link in s["links"])
    text = " ".join(str(s) for s in SOURCES).lower()
    for must in ("bid4assets", "act 52", "right-to-know", "register at the bureau",
                 "pals.pa.gov", "no trespassing", "jackson never bids"):
        assert must in text, must
    for never in ("skip trace them", "buy a list from", "guaranteed"):
        assert never not in text


def test_parse_reads_addresses_only():
    rows = parse("45 Pine Rd, York, PA 17401, $120,000\n9 Elm St Lancaster PA\t99000\n"
                 "no digits here\n3 Main St, Erie, PA 16501\n")
    assert rows == [{"address": "45 Pine Rd, York, PA 17401", "price": 120000},
                    {"address": "9 Elm St Lancaster PA", "price": 99000},
                    {"address": "3 Main St, Erie, PA 16501", "price": None}]
    rows = parse('Address,City,List Price,DOM\n12 Oak St,Reading PA,"$89,900",120\n,x,1,2\n')
    assert rows == [{"address": "12 Oak St, Reading PA", "price": 89900}]
    assert parse("") == []


def test_inbox_checklist_and_roles(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.get(u(world, "/sources"), headers=h).json()
    assert len(r["sources"]) == 7 and r["leads"] == [] and r["sources"][0]["last_done"] is None
    assert any("Do Not Call" in x for x in r["rules"])
    o = client.post(u(world, "/leads"), headers=h, json={
        "source": "sheriff", "text": "45 Pine Rd, York, PA 17401, $120,000\n"
                                     "45 pine rd, york, pa 17401\n3 Main St, Erie, PA"}).json()
    assert o["read"] == 3 and o["added"] == 2 and o["skipped"] == 1
    assert {ld["source"] for ld in o["leads"]} == {"sheriff"}
    assert client.post(u(world, "/leads"), headers=h,
                       json={"source": "batchdata", "text": "1 A St"}).status_code == 422
    done = client.post(u(world, "/sources/mls/done"), headers=h, json={"note": "Bright"}).json()
    mls = done["sources"][0]
    assert mls["last_done"] and mls["last_note"] == "Bright"
    assert client.post(u(world, "/sources/nope/done"), headers=h, json={}).status_code == 404
    lid = o["leads"][0]["id"]
    assert client.delete(u(world, f"/leads/{lid}"), headers=h).status_code == 200
    assert len(client.get(u(world, "/sources"), headers=h).json()["leads"]) == 1
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/sources"), headers=carol).status_code == 200
    assert client.post(u(world, "/leads"), headers=carol,
                       json={"source": "mls", "text": "1 A St, $1"}).status_code == 403
    assert client.post(u(world, "/sources/mls/done"), headers=carol,
                       json={}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_sources_on_the_card(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-src[data-source=wholesalers]")
        page.click("#flip186 .fl-src[data-source=mls] .fl-src-done")
        page.wait_for_selector("#flip186 .fl-src[data-source=mls] >> text=Last done:")
        page.select_option("#flip186 .fl-lead-src", "d4d")
        page.fill("#flip186 .fl-lead-text", "45 Pine Rd, York, PA 17401, $120,000")
        page.click("#flip186 .fl-lead-add")
        page.wait_for_selector("text=1 lead(s) added.")
        page.click("#flip186 .fl-lead-go")
        assert page.input_value("#flip186 input[name=address]") == "45 Pine Rd, York, PA 17401"
        assert page.input_value("#flip186 input[name=asking_price]") == "120000"
        assert page.input_value("#flip186 input[name=arv]") == ""
        page.locator("#flip186 .fl-sources").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors
