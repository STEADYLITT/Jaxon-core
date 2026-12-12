"""ADR-209: the investor portal API. MOCK until both variables are set; one token, one
tenant; only shared deals and only her side of the numbers; her yes/no; money she reports
waits for Steady to check the bank. Fixture data only."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "209-portal"
TOKEN = "test-portal-token-0123456789abcdef"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}
H = {"Authorization": f"Bearer {TOKEN}"}


def u(world, p, t=None):
    return f"/tenants/{t or world.tenant_a}/app/flip{p}"


@pytest.fixture
def live(monkeypatch, world):
    monkeypatch.setenv("INVESTOR_PORTAL_TOKEN", TOKEN)
    monkeypatch.setenv("INVESTOR_PORTAL_TENANT_ID", str(world.tenant_a))


def _shared(client, world, h, **kw):
    did = client.post(u(world, "/deals"), headers=h, json={**DEAL, **kw}).json()["id"]
    r = client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": True})
    assert r.status_code == 200, r.text
    return did


def test_mock_until_both_variables_are_set(client, world, make_token, monkeypatch):
    monkeypatch.delenv("INVESTOR_PORTAL_TOKEN", raising=False)
    monkeypatch.delenv("INVESTOR_PORTAL_TENANT_ID", raising=False)
    r = client.get("/portal/v1/deals", headers=H)
    assert r.status_code == 503 and r.json()["detail"]["mode"] == "MOCK"
    monkeypatch.setenv("INVESTOR_PORTAL_TOKEN", TOKEN)
    assert client.get("/portal/v1/deals", headers=H).status_code == 503
    h = auth(make_token, world.alice)
    st = client.get(u(world, "/portal"), headers=h).json()
    assert st["mode"] == "MOCK" and st["vars"] == ["INVESTOR_PORTAL_TOKEN",
                                                   "INVESTOR_PORTAL_TENANT_ID"]
    assert TOKEN not in str(st)  # names only, never values


def test_token_and_sharing(client, world, make_token, live):
    assert client.get("/portal/v1/deals").status_code == 401
    assert client.get("/portal/v1/deals",
                      headers={"Authorization": "Bearer wrong"}).status_code == 401
    h = auth(make_token, world.alice)
    assert client.get(u(world, "/portal"), headers=h).json()["mode"] == "LIVE"
    unshared = client.post(u(world, "/deals"), headers=h, json=DEAL).json()["id"]
    assert client.get("/portal/v1/deals", headers=H).json()["deals"] == []
    assert client.get(f"/portal/v1/deals/{unshared}", headers=H).status_code == 404
    split = client.post(u(world, "/deals"), headers=h, json={
        **DEAL, "investor_terms": "split", "investor_split_pct": 50}).json()["id"]
    assert client.put(u(world, f"/deals/{split}/portal"), headers=h,
                      json={"share": True}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, f"/deals/{unshared}/portal"), headers=carol,
                      json={"share": True}).status_code == 403
    did = _shared(client, world, h)
    ds = client.get("/portal/v1/deals", headers=H).json()["deals"]
    assert [d["id"] for d in ds] == [did]
    p = ds[0]["projected"]
    # ADR-213: what she funds as two lines, her return, the amount returned, when, status
    assert p["funds_you_provide"] == 150_000 and p["amount_returned"] == 172_500
    assert p["price_line"] == {"label": "Purchase, rehab and buffer", "amount": 140_000}
    assert p["fee_line"]["label"] == "Jackson sourcing service fee"
    assert p["fee_line"]["amount"] == 10_000 and p["adds_up"] == "$140,000 + $10,000 = $150,000"
    assert "No contract is assigned or sold to you" in p["fee_line"]["what"]
    assert p["return_pct"] == 15 and p["expected_return_date"] is None
    assert ds[0]["status"] == "Found" and ds[0]["fee_release"]["date"] is None
    # her side only: no ARV, comps, sale price or team profit; no team names
    one = client.get(f"/portal/v1/deals/{did}", headers=H)
    for word in ("team", "llc", "tax", "ledger", "solver", "akeem", "steady", "notes", "arv",
                 "comps", "sale_price", "240,000", "240000", "margin", "breakeven", "profit"):
        assert word not in one.text.lower(), word
    client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": False})
    assert client.get(f"/portal/v1/deals/{did}", headers=H).status_code == 404


def test_tenant_isolation(client, world, make_token, live):
    bob = auth(make_token, world.bob)
    b = client.post(u(world, "/deals", world.tenant_b), headers=bob, json=DEAL).json()["id"]
    client.put(u(world, f"/deals/{b}/portal", world.tenant_b), headers=bob,
               json={"share": True})
    assert client.get("/portal/v1/deals", headers=H).json()["deals"] == []
    assert client.get(f"/portal/v1/deals/{b}", headers=H).status_code == 404
    # tenant B's console says MOCK: the token belongs to tenant A
    assert client.get(u(world, "/portal", world.tenant_b), headers=bob).json()[
        "mode"] == "MOCK"


def test_her_answer_and_money_landed(client, world, make_token, live):
    h = auth(make_token, world.alice)
    did = _shared(client, world, h)
    today = datetime.now(UTC).date().isoformat()
    landed = {"amount": 150_000, "date": today, "reference": "WIRE-001"}
    assert client.post(f"/portal/v1/deals/{did}/money-landed", headers=H,
                       json=landed).status_code == 409  # her yes first
    assert client.post(f"/portal/v1/deals/{did}/decision", headers=H,
                       json={"decision": "maybe"}).status_code == 409
    r = client.post(f"/portal/v1/deals/{did}/decision", headers=H,
                    json={"decision": "yes", "note": "Go"})
    assert r.status_code == 200 and r.json()["your_answer"] == "yes"
    assert r.json()["your_answer_via"] == "investor portal"
    d = client.get(u(world, f"/deals/{did}"), headers=h).json()
    assert d["decision"] == "yes" and d["decision_via"] == "investor portal"
    x = client.post(f"/portal/v1/deals/{did}/money-landed", headers=H, json=landed)
    assert x.status_code == 201 and x.json()["status"] == "reported"
    again = client.post(f"/portal/v1/deals/{did}/money-landed", headers=H, json=landed)
    assert again.json()["id"] == x.json()["id"]  # same reference: no duplicate
    # nothing touches the ledger until Steady checks the bank
    m = client.get(u(world, f"/deals/{did}/money"), headers=h).json()
    assert m["ledger"]["entries"] == []
    st = client.get(u(world, "/portal"), headers=h).json()
    assert len(st["waiting"]) == 1
    carol = auth(make_token, world.carol)
    lid = x.json()["id"]
    assert client.post(u(world, f"/deals/{did}/landed/{lid}"), headers=carol,
                       json={"received": True}).status_code == 403
    st = client.post(u(world, f"/deals/{did}/landed/{lid}"), headers=h,
                     json={"received": True}).json()
    assert st["waiting"] == []
    m = client.get(u(world, f"/deals/{did}/money"), headers=h).json()
    assert m["ledger"]["balance"] == 150_000
    e = m["ledger"]["entries"][0]  # ADR-213: confirmed by the owner who checked the bank
    assert e["kind"] == "escrow_funds_confirmed" and e["status"] == "confirmed"
    assert client.get(u(world, f"/deals/{did}"), headers=h).json()["deployed"] == 150_000
    assert client.post(u(world, f"/deals/{did}/landed/{lid}"), headers=h,
                       json={"received": True}).status_code == 422
    y = client.post(f"/portal/v1/deals/{did}/money-landed", headers=H,
                    json={**landed, "reference": "WIRE-002", "amount": 5}).json()
    client.post(u(world, f"/deals/{did}/landed/{y['id']}"), headers=h,
                json={"received": False})
    got = client.get(f"/portal/v1/deals/{did}", headers=H).json()["money_landed"]
    assert [i["status"] for i in got] == ["confirmed", "not received"]


def test_manual_deals_sync_too(client, world, make_token, live):
    h = auth(make_token, world.alice)
    o = client.post(f"/tenants/{world.tenant_a}/app/re/intake/manual", headers=h, json={
        "address": "77 Cherry St, Lancaster, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000}).json()
    # ADR-213: with Jackson's PA cost defaults this one fails the worst case: no push
    assert o["gate"]["status"] == "BLOCKED"
    r = client.put(u(world, f"/deals/{o['deal']['id']}/portal"), headers=h,
                   json={"share": True})
    assert r.status_code == 422 and "BLOCKED" in r.text
    o = client.post(f"/tenants/{world.tenant_a}/app/re/intake/manual", headers=h, json={
        "address": "78 Cherry St, Lancaster, PA", "asking_price": 90_000, "arv": 240_000,
        "rehab": 40_000}).json()
    assert o["gate"]["status"] == "PROTECTED"
    client.put(u(world, f"/deals/{o['deal']['id']}/portal"), headers=h, json={"share": True})
    ds = client.get("/portal/v1/deals", headers=H).json()["deals"]
    assert [d["source"] for d in ds] == ["manual"]


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_portal_on_home(client, world, make_token, live, where):
    h = auth(make_token, world.alice)
    did = client.post(u(world, "/deals"), headers=h, json=DEAL).json()["id"]
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-deal .fl-share")
        page.click("#flip186 .fl-deal .fl-share")
        page.wait_for_selector("#flip186 .fl-deal .fl-share.on")
        client.post(f"/portal/v1/deals/{did}/decision", headers=H, json={"decision": "yes"})
        client.post(f"/portal/v1/deals/{did}/money-landed", headers=H, json={
            "amount": 150_000, "date": datetime.now(UTC).date().isoformat(),
            "reference": "WIRE-9"})
        page.evaluate("window.flipReload()")
        page.wait_for_selector("#flip186 .fl-portal summary >> text=1 waiting")
        page.click("#flip186 .fl-portal summary")
        page.click("#flip186 .fl-landed-yes")
        page.wait_for_selector("#flip186 .fl-portal summary >> text=0 waiting")
        assert "LIVE" in page.inner_text("#flip186 .fl-portal summary")
        page.locator("#flip186 .fl-portal").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
