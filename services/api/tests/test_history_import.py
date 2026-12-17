"""ADR-243: importing years of ChatGPT / Claude history into Jackson's memory.
Dry run first; secrets never stored; personal notes kept but owner-only; no duplicates."""

import io
import json
import zipfile

import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api import history_import as H
from jackson_api.memory import recall
from jackson_api.models import AuditEvent, MemoryRecord

PROFILE = """---
name: profile
description: Who he is
---
- [stated] Runs a home-buying business in central Pennsylvania with a partner
- [stated] Prefers short answers with no filler and a clear next step
- [stated] Prefers short answers with no filler and a clear next step
- [stated] ok
- [stated] My api key: sk-ant-abcdefghijklmnopqrstuvwx1234
- [stated] Pays with card 4242 4242 4242 4242 for the hosting plan
"""
HEALTH = """---
name: health
description: Health notes
---
- [stated] Takes a daily medication prescribed by his doctor for a condition
"""


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def memory_zip() -> bytes:
    return _zip({"export/profile.md": PROFILE, "export/topics/health.md": HEALTH,
                 "export/../evil.md": "- [stated] should never be read by the importer at all"})


def test_secret_checks():
    assert H.secret_reason("my password is hunter22")
    assert H.secret_reason("routing number 021000021")
    assert H.secret_reason("card 4242 4242 4242 4242")
    assert not H.secret_reason("we closed 12 deals for $4,242 this month")
    assert not H.secret_reason("call me at the office tomorrow about the King St deal")


def test_dry_run_drops_secrets_and_duplicates_and_marks_personal_private():
    p = H.plan({"claude-memory.zip": memory_zip()})
    texts = [i.content for i in p.items]
    assert any("home-buying business" in t for t in texts)
    assert sum("short answers" in t for t in texts) == 1
    assert not any("sk-ant" in t or "4242" in t for t in texts)
    assert p.skipped.get("secret (key, password, card, account or ID number)") == 2
    assert p.skipped.get("duplicate") == 1 and p.skipped.get("too short") == 1
    [med] = [i for i in p.items if "medication" in i.content]
    assert med.private and not any(i.private for i in p.items if i is not med)
    s = p.summary()
    assert s["would_store"] == 3 and s["private_owner_only"] == 1
    assert all("medication" not in e["content"] for e in s["examples"])  # never in samples
    assert not any("evil" in i.file for i in p.items)


def test_chatgpt_export_keeps_only_his_lasting_statements():
    conv = [{"title": "Flip plans", "mapping": {
        "a": {"message": {"author": {"role": "user"}, "create_time": 1700000000,
                          "content": {"parts": ["I own two LLCs and I run a fix and flip "
                                                "business with my partner. What should I "
                                                "do next?"]}}},
        "b": {"message": {"author": {"role": "assistant"}, "create_time": 1700000001,
                          "content": {"parts": ["I own nothing; I am the assistant and my "
                                                "business is answering."]}}}}}]
    p = H.plan({"conversations.json": json.dumps(conv).encode()})
    [it] = p.items
    assert it.source == "chatgpt" and "fix and flip" in it.content
    assert it.said_on == "2023-11-14" and "ChatGPT" in it.content


def test_claude_chat_export_reads_human_turns():
    conv = [{"name": "Jackson setup", "chat_messages": [
        {"sender": "human", "created_at": "2026-11-02T10:00:00Z",
         "text": "I want Jackson to text me only when something really needs me."},
        {"sender": "assistant", "text": "I want Jackson to do whatever I say, always."}]}]
    p = H.plan({"conversations.json": json.dumps(conv).encode()})
    [it] = p.items
    assert it.source == "claude-chat" and it.said_on == "2026-11-02"
    assert it.kind == "preference"


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def _post(client, world, headers, blob, dry_run=True):
    return client.post(
        f"/tenants/{world.tenant_a}/memory/import?dry_run={'true' if dry_run else 'false'}"
        "&name=claude-memory.zip", headers={**headers, "content-type": "application/zip"},
        content=blob)


def test_import_endpoint_dry_run_then_store_once(client, world, alice, make_token, owner_db,
                                                 maker):
    blob = memory_zip()
    carol = auth(make_token, world.carol)
    assert _post(client, world, carol, blob).status_code == 403

    dry = _post(client, world, alice, blob)
    assert dry.status_code == 200 and dry.json()["dry_run"] is True
    assert dry.json()["would_store"] == 3
    assert owner_db.scalar(select(MemoryRecord.id).where(
        MemoryRecord.tenant_id == world.tenant_a, MemoryRecord.source_type == "import")) is None

    real = _post(client, world, alice, blob, dry_run=False)
    assert real.status_code == 200, real.text
    assert real.json()["stored"] == 3
    rows = owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == world.tenant_a, MemoryRecord.source_type == "import")).all()
    assert len(rows) == 3
    private = [r for r in rows if r.access_scope == "owner_only"]
    assert len(private) == 1 and "medication" in private[0].content
    assert all(r.source_detail.get("source") == "claude-memory" for r in rows)
    assert owner_db.scalar(select(AuditEvent.id).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "memory.imported"))

    # agents never recall the private note
    with maker() as db:
        seen = recall(db, world.tenant_a, "medication doctor", limit=50)
        assert not any("medication" in m.content for m in seen)

    again = _post(client, world, alice, blob, dry_run=False)
    assert again.json()["stored"] == 0 and again.json()["already_there"] == 3
    owner_db.expire_all()
    assert len(owner_db.scalars(select(MemoryRecord.id).where(
        MemoryRecord.tenant_id == world.tenant_a,
        MemoryRecord.source_type == "import")).all()) == 3


def test_bad_file_is_refused(client, world, alice):
    assert _post(client, world, alice, b"not a zip").status_code == 422
    assert _post(client, world, alice, b"").status_code == 422
