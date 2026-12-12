"""ADR-198: paid property data and skip trace via BatchData. MOCK without the key and the
price; nothing runs without Steady's per-run and daily cap; every run still needs his yes
(personal data, then the cost); spend lands in the ledger and on the pipeline board with
the cost per record. BatchData's network is faked."""

import json
import uuid
from pathlib import Path

import httpx
import pytest
from conftest import auth, run_state
from sqlalchemy import select
from test_console_ui import console

from jackson_api import re_data, re_pipeline, re_skip
from jackson_api.connectors import realestate as RE
from jackson_api.models import Approval, LedgerEntry, Membership, User
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "198-re-data"
TOKEN = "d" * 40
LIST = ("Address\tPrice\tSqft\n"
        "45 Pine Rd, York, PA 17401\t60000\t1500\n"
        "9 Elm St, York, PA 17403\t150000\t1200\n")


class FakeBatch:
    def __init__(self):
        self.calls = []

    def bodies(self, path):
        return [json.loads(c.content) for c in self.calls if c.url.path.endswith(path)]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        assert req.headers["authorization"] == f"Bearer {TOKEN}"
        if req.url.path == "/api/v1/property/skip-trace":
            return httpx.Response(200, json={"results": {"persons": [
                {"name": {"first": "Pat", "last": "Owner"}, "emails": [{"email": "p@x.com"}],
                 "phoneNumbers": [{"number": "7175550100", "type": "Mobile", "dnc": False},
                                  {"number": "7175550101", "type": "Land Line", "dnc": True}],
                 "dnc": False, "litigator": False}],
                "meta": {"results": {"matchCount": 1}}}})
        if req.url.path == "/api/v1/property/search":
            return httpx.Response(200, json={"results": {"properties": [
                {"address": {"street": f"{n} Oak St", "city": "York", "state": "PA"},
                 "building": {"livingAreaSquareFeet": 1500},
                 "sale": {"lastSale": {"price": p, "saleDate": "2026-09-01"}}}
                for n, p in ((1, 180000), (2, 195000), (3, 210000))]
                + [{"address": {"street": "4 Oak St"}}]}})
        return httpx.Response(404, json={})


@pytest.fixture()
def live(monkeypatch):
    fake = FakeBatch()
    monkeypatch.setenv("BATCHDATA_API_TOKEN", TOKEN)
    monkeypatch.setenv("BATCHDATA_CENTS_PER_RECORD", "3")
    monkeypatch.setattr(RE, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    return fake


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def leads(client, world, h):
    hub = client.post(u(world, "/hub/import"), headers=h,
                      json={"text": LIST, "list_type": "absentee"}).json()["hub"]
    return sorted(hub["leads"], key=lambda x: x["address"])  # 45 Pine, 9 Elm


def approve_all(client, world, h, maker, owner_db, run_id, expect):
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    for category in expect:
        owner_db.expire_all()
        ap = owner_db.scalar(select(Approval).where(Approval.run_id == uuid.UUID(run_id),
                                                    Approval.status == "pending"))
        assert ap is not None and ap.category == category, (ap and ap.category)
        client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=h,
                    json={"decision": "approve"})
        w.run_once()
    run, tasks = run_state(owner_db, run_id)
    assert run.status == "succeeded", tasks[0].error
    return ap, tasks[0].output


def test_mock_then_price_then_cap(client, world, make_token, monkeypatch):
    h = auth(make_token, world.alice)
    ids = [ld["id"] for ld in leads(client, world, h)]
    monkeypatch.delenv("BATCHDATA_API_TOKEN", raising=False)
    d = client.get(u(world, "/data"), headers=h).json()
    assert d["mode"] == "MOCK" and d["spent_today_cents"] == 0 and d["cap"] is None
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "skip_trace",
                                                            "lead_ids": ids})
    assert r.status_code == 409 and "MOCK" in r.text
    monkeypatch.setenv("BATCHDATA_API_TOKEN", TOKEN)
    monkeypatch.delenv("BATCHDATA_CENTS_PER_RECORD", raising=False)
    assert client.get(u(world, "/data"), headers=h).json()["mode"] == "needs_price"
    monkeypatch.setenv("BATCHDATA_CENTS_PER_RECORD", "3")
    assert client.get(u(world, "/data"), headers=h).json()["mode"] == "needs_cap"
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "skip_trace",
                                                            "lead_ids": ids})
    assert r.status_code == 409 and "cap" in r.text
    assert TOKEN not in client.get(u(world, "/data"), headers=h).text


def test_only_the_owner_sets_a_sane_cap(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    for body in ({"per_run": 5}, {"per_run": 5, "daily": 2}, {"per_run": 900, "daily": 900}):
        assert client.put(u(world, "/data/cap"), headers=h, json=body).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/data/cap"), headers=carol,
                      json={"per_run": 5, "daily": 10}).status_code == 403
    bob = owner_db.scalar(select(User).where(User.auth_subject == world.bob))
    owner_db.add(Membership(tenant_id=world.tenant_a, user_id=bob.id, role="admin"))
    owner_db.commit()
    r = client.put(u(world, "/data/cap"), headers=auth(make_token, world.bob),
                   json={"per_run": 5, "daily": 10})
    assert r.status_code == 403 and "owner" in r.text
    r = client.put(u(world, "/data/cap"), headers=h, json={"per_run": 5, "daily": 10})
    assert r.json()["cap"]["per_run_cents"] == 500 and r.json()["cap"]["daily_cents"] == 1000
    r = client.put(u(world, "/data/cap"), headers=h, json={"per_run": 0})
    assert r.json()["cap"] is None  # off again


def test_skip_trace_inside_the_cap(client, world, make_token, maker, owner_db, drain, live):
    h = auth(make_token, world.alice)
    ids = [ld["id"] for ld in leads(client, world, h)]
    client.put(u(world, "/data/cap"), headers=h, json={"per_run": "0.05", "daily": "0.10"})
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "skip_trace",
                                                            "lead_ids": ids})
    assert r.status_code == 409 and "per-run cap" in r.text  # 2 x 3c = 6c > 5c
    client.put(u(world, "/data/cap"), headers=h, json={"per_run": "0.06", "daily": "0.10"})
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "skip_trace",
                                                            "lead_ids": ids})
    assert r.status_code == 202, r.text
    assert r.json()["estimate_cents"] == 6 and live.calls == []  # nothing before the yes
    ap, out = approve_all(client, world, h, maker, owner_db, r.json()["run_id"],
                          ("sensitive_data", "spend"))
    assert "45 Pine Rd" in ap.description and "Est. $0.06" in ap.description
    assert out["records"] == 2 and out["cost_cents"] == 6 and out["found"] == 4
    owner_db.expire_all()
    assert re_skip.board(owner_db, world.tenant_a)["queue"] == []  # worker only added rows
    client.get(u(world, "/skip"), headers=h)  # the API applies them on the next look
    owner_db.expire_all()
    board = re_skip.board(owner_db, world.tenant_a)
    t = next(x for x in board["queue"] if x["address"].startswith("45 Pine"))
    phones = {c["phone"]: c for c in t["contacts"]}
    assert phones["7175550101"]["dnc"] == "listed"  # the provider's DNC flag is kept
    assert phones["7175550100"]["dnc"] == "unknown"  # still needs our own scrub
    assert not phones["7175550100"]["allowed"]["call"]
    assert t["contacts"][0]["source"].startswith("BatchData skip trace ")
    spent = owner_db.scalars(select(LedgerEntry).where(
        LedgerEntry.run_id == uuid.UUID(r.json()["run_id"]),
        LedgerEntry.kind == "commit")).all()
    assert sum(e.amount_cents for e in spent) == 6
    b = re_pipeline.board(owner_db, world.tenant_a)
    st = {s["key"]: s["cost_cents"] for s in b["stages"]}
    assert st["traced"] == 6 and b["spent_cents"] == 6
    assert re_pipeline.costs(owner_db, world.tenant_a)[0]["per_record_cents"] == 3
    assert re_data.apply_inbox(owner_db, world.tenant_a) == 0  # applied once only
    d = client.get(u(world, "/data"), headers=h).json()
    assert d["spent_today_cents"] == 6 and d["left_today_cents"] == 4
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "skip_trace",
                                                            "lead_ids": ids})
    assert r.status_code == 409 and "today's cap" in r.text  # 6 + 6 > 10


def test_comps_give_an_arv_from_returned_sales(client, world, make_token, maker, owner_db,
                                               drain, live):
    h = auth(make_token, world.alice)
    pine = leads(client, world, h)[0]
    client.put(u(world, "/data/cap"), headers=h, json={"per_run": 1, "daily": 1})
    r = client.post(u(world, "/data/run"), headers=h, json={"kind": "comps",
                                                            "lead_ids": [pine["id"]]})
    assert r.status_code == 202 and r.json()["estimate_cents"] == 30  # 10 comps x 3c
    _, out = approve_all(client, world, h, maker, owner_db, r.json()["run_id"], ("spend",))
    assert out["records"] == 4 and out["cost_cents"] == 12 and out["found"] == 1
    hub = client.get(u(world, "/hub"), headers=h).json()
    ld = next(x for x in hub["leads"] if x["id"] == pine["id"])
    assert ld["arv"] == 195_000 and ld["arv_is"] == "ESTIMATE from 3 BatchData sold comps"
    assert len(ld["comps"]) == 3 and ld["comps"][0]["source"].startswith("BatchData")
    b = re_pipeline.board(owner_db, world.tenant_a)
    assert {s["key"]: s["cost_cents"] for s in b["stages"]}["analyzed"] == 12


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_paid_data_on_home(client, world, make_token, where, monkeypatch):
    monkeypatch.delenv("BATCHDATA_API_TOKEN", raising=False)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-dmode[data-mode=MOCK]")
        page.fill("#rehub192 .re-cap-run", "5")
        page.fill("#rehub192 .re-cap-day", "20")
        page.click("#rehub192 .re-cap-save")
        page.wait_for_selector("text=Cap saved. Every run still needs your yes.")
        page.locator("#rehub192 .re-data").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
