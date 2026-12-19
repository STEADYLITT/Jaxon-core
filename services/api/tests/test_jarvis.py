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


def test_jackson_thinks_about_each_question_with_real_facts(client, world, alice, owner_db,
                                                             monkeypatch):
    """ADR-256: the same fixed line came back for most questions. Now each question goes to
    the model with the real numbers and the last few turns, and the answer is that reply.
    Still read-only: no run, no approval; the call is audited with its cost."""
    from jackson_api import routes_jarvis as J
    from jackson_api.models_ai.base import ModelResponse
    from jackson_api.models_ai.router import Route

    seen = []

    class Brain:
        name = "anthropic"

        def available(self):
            return True

        def complete(self, req, model):
            seen.append(req)
            said = req.user.rsplit("Steady just said: ", 1)[1]
            return ModelResponse(text=f"Answer to: {said}", provider="anthropic", model=model,
                                 mode="live", input_tokens=900, output_tokens=40,
                                 cost_usd_micros=4400)

    class R:
        def select(self, profile):
            assert profile == "fast"
            return Route(Brain(), "claude-opus-5-5", "low", "test")

    monkeypatch.setattr(J, "make_router", lambda: R())
    runs0 = owner_db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a))
    a = ask(client, world, alice, "hey Jackson, what should I focus on today?")
    b = client.post(f"/tenants/{world.tenant_a}/jarvis/ask", headers=alice, json={
        "text": "why that one?",
        "history": [{"who": "me", "text": "hey Jackson, what should I focus on today?"},
                    {"who": "jackson", "text": a["answer"]}]}).json()
    assert a["answer"] == "Answer to: hey Jackson, what should I focus on today?"
    assert b["answer"] == "Answer to: why that one?" and a["answer"] != b["answer"]
    assert a["thinking"] == {"live": True, "model": "claude-opus-5-5"}
    assert a["propose"]["action"] == "command" and a["read_only"] is True
    # the prompt carries real numbers and the conversation, not just the question
    assert "7 legs" in seen[0].user and "Waiting on Steady:" in seen[0].user
    assert "Org chart: Jackson (CEO)" in seen[0].user  # ADR-259
    assert "CONVERSATION SO FAR" not in seen[0].user
    assert "CONVERSATION SO FAR" in seen[1].user and "Steady: hey Jackson" in seen[1].user
    assert "cannot send, post, spend" in seen[0].system
    # a keyword question keeps its board focus and items, with the model's words
    c = ask(client, world, alice, "what is marketing doing?")
    assert c["answer"] == "Answer to: what is marketing doing?"
    assert c["focus"] == {"kind": "leg", "key": "marketing"} and c["items"]
    assert "Looked up for this question: Marketing:" in seen[2].user
    rows = owner_db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "jarvis.thought")).all()
    assert len(rows) == 3 and rows[0].data["usd"] == 0.0044
    assert owner_db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a)) == runs0
    # the daily limit stops thinking and says why, keeping the set answer
    monkeypatch.setenv("JARVIS_DAILY_ASKS", "3")
    d = ask(client, world, alice, "what is waiting on me?")
    assert d["answer"].startswith("Nothing is waiting on you") and len(seen) == 3
    assert d["thinking"]["live"] is False and "JARVIS_DAILY_ASKS" in d["thinking"]["why"]


def test_without_a_model_jackson_says_so_instead_of_a_canned_line(client, world, alice):
    x = ask(client, world, alice, "hey Jackson how are you")
    assert x["answer"].startswith("My thinking model isn't connected (ANTHROPIC_API_KEY")
    assert x["thinking"]["live"] is False
