"""ADR-222: Jackson pushes her side of funded, shared deals to the Base44 portal and reads
its seller-form leads into the Lead Hub. MOCK until both variables are set; never sends
ARV, split or profit; nothing while Global Stop is on. Fixture data only, mocked HTTP."""

import json

import httpx
import pytest
from conftest import auth

from jackson_api import portal_push

TOKEN = "test-sync-token-0123456789abcdef"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if req.url.path.endswith("/seller-leads"):
            return httpx.Response(200, json={"leads": [
                {"property_address": "9 Oak Ave, Camp Hill, PA", "condition": "Needs work",
                 "how_soon": "30 days", "name": "Never stored", "phone": "555-0100"},
                {"property_address": ""}]})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(portal_push, "_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return calls


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("BASE44_SYNC_URL", "https://portal.example.test/")
    monkeypatch.setenv("JACKSON_SYNC_TOKEN", TOKEN)


def _funded(client, world, h):
    did = client.post(u(world, "/deals"), headers=h, json=DEAL).json()["id"]
    assert client.put(u(world, f"/deals/{did}/portal"), headers=h,
                      json={"share": True}).status_code == 200
    return did


def test_mock_until_set_and_names_only(client, world, make_token, monkeypatch, sent):
    monkeypatch.delenv("BASE44_SYNC_URL", raising=False)
    monkeypatch.setenv("JACKSON_SYNC_TOKEN", TOKEN)
    h = auth(make_token, world.alice)
    st = client.get(u(world, "/portal/push"), headers=h).json()
    assert st["mode"] == "MOCK" and st["vars"] == ["BASE44_SYNC_URL", "JACKSON_SYNC_TOKEN"]
    assert TOKEN not in json.dumps(st)
    r = client.post(u(world, "/portal/push/sync"), headers=h)
    assert r.status_code == 409 and sent == []


def test_sync_sends_only_funded_deals_and_her_numbers(client, world, make_token, live,
                                                      sent):
    h = auth(make_token, world.alice)
    did = _funded(client, world, h)
    assert client.post(u(world, "/portal/push/sync"), headers=h).status_code == 409  # no id
    assert client.put(u(world, "/portal/push"), headers=h,
                      json={"investor_id": "inv_123"}).status_code == 200
    # shared but not funded: skipped, nothing sent
    out = client.post(u(world, "/portal/push/sync"), headers=h).json()
    assert out["sent"] == [] and "not funded" in out["skipped"][0]["why"] and sent == []
    assert client.put(u(world, f"/deals/{did}/stage"), headers=h, json={
        "stage": "under_contract", "decision": "yes", "committed": 150000,
        "deployed": 150000}).status_code == 200
    out = client.post(u(world, "/portal/push/sync"), headers=h).json()
    assert [r["ok"] for r in out["sent"]] == [True] and len(sent) == 1
    req = sent[0]
    assert str(req.url) == "https://portal.example.test/api/public-routes/jackson-sync"
    assert req.headers["X-Jackson-Token"] == TOKEN
    body = json.loads(req.content)
    assert body["stage"] == "Funded" and body["investor_id"] == "inv_123"
    d = client.get(u(world, f"/deals/{did}"), headers=h).json()
    w = d["analysis"]["waterfall"]
    # Base44 adds these three up; it must match what Jackson shows her
    assert round(body["purchase_price"] + body["rehab_budget"] + body["sourcing_fee"],
                 2) == w["funds_required"]
    assert body["sourcing_fee"] == w["fee"]["amount"]
    assert body["return_percent"] == w["return"]["pct"]
    for k in ("arv", "sale_price", "profit", "split", "team_profit", "comps"):
        assert k not in body
    assert "240000" not in req.content.decode() and "240,000" not in req.content.decode()
    st = client.get(u(world, "/portal/push"), headers=h).json()
    assert st["last"]["sent"][0]["deal_id"] == did and TOKEN not in json.dumps(st)


def test_stage_map():
    assert portal_push.stage({"stage": "under_contract"}) is None
    assert portal_push.stage({"stage": "under_contract", "deployed": 1}) == "Funded"
    assert portal_push.stage({"stage": "rehab"}) == "Rehab"
    assert portal_push.stage({"stage": "listed"}) == "Listed"
    assert portal_push.stage({"stage": "sold"}) == "Sold"
    assert portal_push.stage({"stage": "sold", "returned": 5}) == "Paid out"


def test_seller_leads_land_in_the_hub(client, world, make_token, live, sent):
    h = auth(make_token, world.alice)
    out = client.post(u(world, "/portal/push/leads"), headers=h).json()
    assert out == {"read": 2, "added": 1, "merged": 0}
    assert sent[0].url.params["limit"] == "100"
    hub = client.get(f"/tenants/{world.tenant_a}/app/re/hub", headers=h).json()
    lead = next(x for x in hub["leads"] if "Oak Ave" in x["address"])
    assert "Needs work" in json.dumps(lead) and "555-0100" not in json.dumps(hub)
    again = client.post(u(world, "/portal/push/leads"), headers=h).json()
    assert again["added"] == 0 and again["merged"] == 1


def test_carol_cannot_and_stop_blocks(client, world, make_token, live, sent):
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/portal/push/sync"), headers=carol).status_code == 403
    h = auth(make_token, world.alice)
    assert client.post(f"/tenants/{world.tenant_a}/stop", headers=h,
                       json={"reason": "test"}).status_code in (200, 201)
    r = client.post(u(world, "/portal/push/leads"), headers=h)
    assert r.status_code == 423 and sent == []


def test_under_cap_ranks_by_profit(client, world, make_token):
    h = auth(make_token, world.alice)
    base = {"selling_pct": 8, "months": 6}
    a = client.post(u(world, "/deals"), headers=h, json={
        **base, "address": "1 A St, Carlisle, PA", "asking_price": 75_000, "rehab": 73_500,
        "arv": 240_000}).json()
    b = client.post(u(world, "/deals"), headers=h, json={
        **base, "address": "2 B St, Harrisburg, PA", "asking_price": 60_000,
        "rehab": 52_600, "arv": 195_000}).json()
    client.post(u(world, "/deals"), headers=h, json={
        **base, "address": "3 C St, York, PA", "asking_price": 120_000, "rehab": 60_000,
        "arv": 300_000})
    out = client.get(u(world, "/under-cap"), headers=h).json()
    assert out["cap"] == 150_000 and out["over_cap"] == 1
    assert [r["id"] for r in out["fits"]] == sorted(
        [a["id"], b["id"]], key=lambda i: -next(
            x["analysis"]["profit"] for x in (a, b) if x["id"] == i))
    assert out["fits"][0]["price_plus_rehab"] <= 150_000
    assert client.get(u(world, "/under-cap?cap=0"), headers=h).status_code == 422
