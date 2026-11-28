"""ADR-073: Jarvis in the City answers from real rows, tells the City where to look, and
only reads and proposes: asking never creates a run, an approval or a spend."""

import uuid

import pytest
from conftest import auth
from sqlalchemy import func, select

from jackson_api.models import Approval, AuditEvent, RevenueEntry, WorkflowRun


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def ask(client, world, h, text):
    r = client.post(f"/tenants/{world.tenant_a}/jarvis/ask", headers=h, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_jarvis_reads_real_rows_and_never_acts(client, world, alice, owner_db):
    def runs():
        return owner_db.scalar(select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.tenant_id == world.tenant_a))

    def approvals():
        return owner_db.scalar(select(func.count()).select_from(Approval).where(
            Approval.tenant_id == world.tenant_a))

    before, asked = runs(), approvals()
    a = ask(client, world, alice, "what is waiting on me?")
    assert a["read_only"] and a["focus"] == {"kind": "ceo"}
    assert a["answer"].startswith("Nothing is waiting on you")
    r = ask(client, world, alice, "how is revenue?")
    assert "No sales recorded" in r["answer"] and r["focus"]["key"] == "finance"
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=world.biz_a, kind="actual",
                              amount_cents=4900, period="2026-11", source="manual",
                              reference=f"j-{uuid.uuid4().hex[:6]}"))
    owner_db.commit()
    r = ask(client, world, alice, "how is revenue")
    assert "$49.00" in r["answer"] and any("$49.00" in x for x in r["items"])
    s = ask(client, world, alice, "run an opportunity scan")
    assert s["propose"]["action"] == "scan" and s["focus"] == {"kind": "board"}
    c = ask(client, world, alice, "show me A biz")
    assert c["focus"]["kind"] == "company" and "A biz" in c["answer"]
    m = ask(client, world, alice, "show me marketing")
    assert m["focus"] == {"kind": "department", "key": "marketing"}
    x = ask(client, world, alice, "write a blog post about grips")
    assert x["propose"] == {"action": "command", "label": "Send as a command",
                            "text": "write a blog post about grips"}
    # none of that started anything, asked for anything or spent anything
    assert runs() == before
    assert approvals() == asked


def test_spoken_replies_only_when_voice_is_set_up(client, world, alice, make_token,
                                                  monkeypatch, owner_db):
    from jackson_api.connectors import voice as V

    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    r = client.post(f"/tenants/{world.tenant_a}/jarvis/speak", headers=alice,
                    json={"text": "Nothing is waiting on you."})
    assert r.status_code == 409 and "MOCK" in r.text
    carol = auth(make_token, world.carol)
    assert client.post(f"/tenants/{world.tenant_a}/jarvis/speak", headers=carol,
                       json={"text": "x"}).status_code == 403
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-" + "x" * 20)
    monkeypatch.setenv("JARVIS_VOICE_ID", "voice123")
    said = []

    class Fake:
        def speak(self, vid, text):
            said.append((vid, text))
            return b"ID3fake"
    monkeypatch.setattr(V, "voice_backend", lambda: Fake())
    r = client.post(f"/tenants/{world.tenant_a}/jarvis/speak", headers=alice,
                    json={"text": "y" * 900})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert said[0][0] == "voice123" and len(said[0][1]) == 320  # short replies only
    a = owner_db.scalar(select(AuditEvent).where(AuditEvent.action == "jarvis.spoke"))
    assert a.data["chars"] == 320 and a.data["est_cents"] >= 1
