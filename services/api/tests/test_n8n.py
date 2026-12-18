"""ADR-239: n8n is Jackson's hands. The hook takes only calls with JACKSON_N8N_KEY, logs
every call with the reason (never the key or the body), files each event where it belongs
and never sends anything. Templates install switched off; only the owner installs and
turns them on."""

import json

import httpx
import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api import n8n_bridge as B
from jackson_api.connectors import n8n as N
from jackson_api.models import Business, Contact, Ticket

KEY = "k" * 40


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture()
def carol(make_token, world):
    return auth(make_token, world.carol)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://jackson.example.test")


def biz(owner_db, world, slug="bidyard", name="BIDYARD"):
    b = Business(tenant_id=world.tenant_a, name=name, kind="software", source_system="seed",
                 source_id=slug)
    owner_db.add(b)
    owner_db.commit()
    return b.id


def post(client, world, ev, key=KEY):
    h = {"Content-Type": "application/json"}
    if key:
        h[B.HEADER] = key
    return client.post(f"/hooks/n8n/{world.tenant_a}", content=json.dumps(ev), headers=h)


def receipts(client, world, alice):
    return client.get(f"/tenants/{world.tenant_a}/n8n", headers=alice).json()["receipts"]


def test_the_hook_needs_the_key_and_logs_why(client, world, alice, monkeypatch):
    monkeypatch.delenv(B.KEY_VAR, raising=False)
    ev = {"type": "jackson.test", "data": {}}
    assert post(client, world, ev).status_code == 503
    monkeypatch.setenv(B.KEY_VAR, KEY)
    assert post(client, world, ev, key="wrong").status_code == 401
    assert post(client, world, ev, key=None).status_code == 401
    r = post(client, world, ev)
    assert r.status_code == 200 and "nothing changed" in r.json()["recorded"]
    got = receipts(client, world, alice)
    assert [x["status_code"] for x in got[:4]] == [200, 401, 401, 503]
    assert got[1]["reason"] == f"no {B.HEADER} header"
    assert got[2]["reason"] == f"wrong {B.HEADER}"
    assert KEY not in json.dumps(got)


def test_a_bidyard_application_lands_in_the_crm(client, world, alice, owner_db, keyed):
    bid = biz(owner_db, world)
    ev = {"type": "contact.new", "source": "n8n:bidyard-contractor-apply", "event_id": "f1",
          "data": {"business": "bidyard", "name": "Ray Ortiz", "company": "Ortiz Roofing",
                   "email": "ray@example.test", "phone": "+1 404 555 0100",
                   "industry": "construction", "consent": True,
                   "where": "BIDYARD contractor application form",
                   "notes": "Trade: roofing; Licensed: Yes"}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    c = owner_db.scalar(select(Contact).where(Contact.tenant_id == world.tenant_a,
                                              Contact.business_id == bid))
    assert c.name == "Ray Ortiz" and c.lawful_basis == "consent" and c.source_type == "inbound"
    assert post(client, world, ev).json()["recorded"].startswith("already in the CRM")
    ev["data"].update(email="other@example.test", phone=None, name="Sam Lee", consent=False)
    post(client, world, ev)
    s = owner_db.scalar(select(Contact).where(Contact.tenant_id == world.tenant_a,
                                              Contact.name == "Sam Lee"))
    assert s.lawful_basis == "legitimate_interest"  # no tick, no consent claimed


def test_unknown_business_and_type_are_refused_plainly(client, world, alice, keyed):
    r = post(client, world, {"type": "contact.new", "data": {"business": "nope",
                                                              "name": "X", "email": "x@x.io"}})
    assert r.status_code == 422 and "no business 'nope'" in r.json()["detail"]
    r = post(client, world, {"type": "send.email", "data": {}})
    assert r.status_code == 422 and "unknown event type" in r.json()["detail"]
    assert receipts(client, world, alice)[0]["status_code"] == 422


def test_gmail_email_opens_a_ticket(client, world, owner_db, keyed):
    biz(owner_db, world, "steady-trades-university", "Steady Trades University")
    r = post(client, world, {"type": "ticket.new", "data": {
        "business": "steady-trades-university", "from": "Jo <jo@example.test>",
        "subject": "Refund?", "body": "I want my money back, this is terrible"}})
    assert r.status_code == 200, r.text
    t = owner_db.scalar(select(Ticket).where(Ticket.tenant_id == world.tenant_a))
    assert t.subject == "Refund?" and t.channel == "email"


def test_a_facebook_seller_lead_lands_in_the_lead_hub_and_nothing_is_sent(
        client, world, alice, keyed):
    r = post(client, world, {"type": "seller.lead", "source": "n8n:re-meta-lead-ads",
                             "data": {"name": "Pat Doe", "phone": "+1 404 555 0199",
                                      "email": "", "consent": False,
                                      "address": "12 Oak St, Atlanta, GA 30310"}})
    assert r.status_code == 200, r.text
    assert r.json()["recorded"].startswith("seller lead saved")
    hub = client.get(f"/tenants/{world.tenant_a}/app/re/hub", headers=alice)
    assert hub.status_code == 200 and "12 Oak St" in json.dumps(hub.json())
    r = post(client, world, {"type": "seller.lead", "data": {"name": "No Phone"}})
    assert r.status_code == 422


def test_a_sheet_list_is_imported(client, world, alice, keyed):
    rows = [{"Property Address": "5 Elm St, Atlanta, GA 30310", "Owner Name": "A B"},
            {"Property Address": "7 Pine Rd, Atlanta, GA 30310", "Owner Name": "C D"}]
    r = post(client, world, {"type": "property.list", "data": {"rows": rows,
                                                               "list_type": "export"}})
    assert r.status_code == 200, r.text
    assert "2 new" in r.json()["recorded"]
    r = post(client, world, {"type": "property.list", "data": {"rows": rows,
                                                               "list_type": "made_up"}})
    assert r.status_code == 422


def test_an_n8n_error_shows_in_the_city(client, world, keyed, owner_db):
    from jackson_api.models import Event

    r = post(client, world, {"type": "n8n.error", "data": {"workflow": "Jackson · Gmail",
                                                           "step": "New email",
                                                           "message": "token expired"}})
    assert r.status_code == 200
    ev = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                             Event.type == "n8n.error"))
    assert ev.payload["message"] == "token expired"


def test_templates_are_safe_and_fill_cleanly():
    ts = B.templates()
    assert set(ts) == {"re-meta-lead-ads", "re-sheet-new-rows", "ops-gmail-to-ticket",
                       "stu-new-student", "bidyard-contractor-apply", "ops-errors-to-jackson",
                       "sales-instantly-replies", "sales-instantly-poll", "marketing-weekly",
                       "sales-run", "research-run", "offers-run", "delivery-run",
                       "retention-run", "data-run"}
    for tid, t in ts.items():
        assert t["meta"]["reaches_people"] is False
        wf = B.fill(t, hook="https://j.example.test/hooks/n8n/T", cred_id="c1",
                    business='bad"name')
        s = json.dumps(wf)
        assert "__" not in s.replace("__rl", ""), tid  # every blank filled
        assert "active" not in wf  # n8n creates it switched off
        types = {n["type"] for n in wf["nodes"]}
        senders = {"n8n-nodes-base.gmail", "n8n-nodes-base.twilio", "n8n-nodes-base.emailSend",
                   "n8n-nodes-base.sendGrid", "n8n-nodes-base.slack"}
        assert not types & senders, tid
        post_ = next(n for n in wf["nodes"] if n["name"] == "Send to Jackson")
        assert post_["parameters"]["url"] == "https://j.example.test/hooks/n8n/T"
        assert post_["credentials"]["httpHeaderAuth"]["id"] == "c1"
        json.loads(s)  # an odd business name can't break the JSON


class FakeN8n:
    def __init__(self):
        self.made, self.creds, self.calls = [], [], []

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["X-N8N-API-KEY"] == "n8n-key"
        p = req.url.path
        self.calls.append((req.method, p))
        if p.endswith("/credentials"):
            self.creds.append(json.loads(req.content))
            return httpx.Response(200, json={"id": "cred1"})
        if p.endswith("/workflows") and req.method == "POST":
            wf = json.loads(req.content)
            assert "active" not in wf
            self.made.append(wf)
            return httpx.Response(200, json={"id": f"wf{len(self.made)}", "name": wf["name"],
                                             "active": False})
        if p.endswith("/activate"):
            return httpx.Response(200, json={"id": p.split("/")[-2], "active": True})
        if p.endswith("/deactivate"):
            return httpx.Response(200, json={"id": p.split("/")[-2], "active": False})
        if p.endswith("/workflows"):
            return httpx.Response(200, json={"data": [{"id": "wf1", "active": False}]})
        return httpx.Response(404)


@pytest.fixture()
def fake_n8n(monkeypatch, keyed):
    f = FakeN8n()
    monkeypatch.setenv("N8N_BASE_URL", "https://n8n.example.test")
    monkeypatch.setenv("N8N_API_KEY", "n8n-key")
    real = N.N8n.__init__

    def init(self, base=None, key=None, client=None):
        real(self, base, key, client=httpx.Client(transport=httpx.MockTransport(f.handler)))
    monkeypatch.setattr(N.N8n, "__init__", init)
    return f


def test_owner_installs_switched_off_then_turns_on(client, world, alice, carol, owner_db,
                                                   fake_n8n):
    biz(owner_db, world)
    url = f"/tenants/{world.tenant_a}/n8n"
    assert client.post(url + "/install", headers=carol,
                       json={"template": "bidyard-contractor-apply"}).status_code == 403
    r = client.post(url + "/install", headers=alice, json={"template": "ops-errors-to-jackson"})
    assert r.status_code == 201, r.text
    r = client.post(url + "/install", headers=alice,
                    json={"template": "bidyard-contractor-apply"})
    assert r.status_code == 201 and r.json()["on"] is False
    assert len(fake_n8n.creds) == 1  # one 'Jackson' credential, reused
    assert fake_n8n.creds[0]["data"] == {"name": B.HEADER, "value": KEY}
    assert fake_n8n.made[1]["settings"]["errorWorkflow"] == "wf1"
    assert "jackson.example.test/hooks/n8n/" in json.dumps(fake_n8n.made[1])
    assert client.post(url + "/install", headers=alice,
                       json={"template": "bidyard-contractor-apply"}).status_code == 409
    st = client.get(url, headers=alice).json()
    row = next(t for t in st["templates"] if t["id"] == "bidyard-contractor-apply")
    assert row["installed"] and row["workflow_id"] == "wf2"
    assert KEY not in json.dumps(st) and "n8n-key" not in json.dumps(st)
    assert client.post(url + "/switch", headers=carol,
                       json={"template": "bidyard-contractor-apply", "on": True}) \
        .status_code == 403
    r = client.post(url + "/switch", headers=alice,
                    json={"template": "bidyard-contractor-apply", "on": True})
    assert r.status_code == 200 and r.json()["on"] is True
    assert ("POST", "/api/v1/workflows/wf2/activate") in fake_n8n.calls
    r = client.post(url + "/test", headers=alice)
    assert r.json()["ok"] is True


def test_install_waits_for_the_setup(client, world, alice, monkeypatch):
    monkeypatch.delenv("N8N_BASE_URL", raising=False)
    r = client.post(f"/tenants/{world.tenant_a}/n8n/install", headers=alice,
                    json={"template": "ops-errors-to-jackson"})
    assert r.status_code == 409 and "N8N_BASE_URL" in r.json()["detail"]
