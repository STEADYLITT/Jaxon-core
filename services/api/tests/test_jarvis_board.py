"""ADR-262: Jarvis saves the talk, files asks into groups, starts only drafts, and never says
something happened that didn't."""

import uuid

import pytest
from conftest import auth
from sqlalchemy import func, select

from jackson_api.jarvis_words import WORK_PLACES, Place, scrub, sort_into, understand
from jackson_api.models import Approval, Business, JarvisAsk, JarvisMessage, Task, WorkflowRun
from jackson_api.models_ai.base import ModelResponse

PLACES = [*WORK_PLACES, Place("make-it", "Make It", "company"),
          Place("make-it-command", "Make It Command", "company"),
          Place("acme-ads", "Acme Ads", "company", ("acme",)),
          Place("uni", "Test University", "company", ("students", "class"))]


@pytest.mark.parametrize("said, kind, key", [
    ("Hey Jarvis, open marketing", "open", "marketing"),
    ("show me Make It Command", "open", "make-it-command"),
    ("Marketing.", "open", "marketing"),
    ("go back", "back", None),
    ("wake up", "wake", None), ("Jarvis, play the opening", "wake", None),
    ("good morning", "rundown", None),
    ("catch me up", "rundown", None),
    ("stop", "hush", None),
    ("that's all", "sleep", None),
    ("what's going out for Make It Command", "launch", "make-it-command"),
    ("show me Jackson's agents", "agents", None),
    ("write three posts about the new class", "do", None),
    ("I want you to fix the login page", "do", None),
    ("can you build a landing page for Acme Ads", "do", None),
    ("start it", "start", None),
    ("drop that", "drop", None),
    ("what should I do about marketing today", "ask", None),
    ("did the emails send", "ask", None),
    ("how far along is the app", "ask", None),
    ("show me how to add a student", "ask", None),
    ("remember that I like short captions", "remember", None),
])
def test_understands_what_was_said(said, kind, key):
    m = understand(said, PLACES)
    assert (m.kind, m.key) == (kind, key), m


@pytest.mark.parametrize("text, here, want", [
    ("post a reel about the new app for Make It Command", None, ("marketing", "make-it-command")),
    ("fix the page for Acme Ads", None, ("builds", "acme-ads")),  # its name isn't an ad
    ("add a video for the students", None, ("marketing", "uni")),
    ("change the color", "apps", ("apps", None)),
    ("change the color", "uni", (None, "uni")),
    ("change the color", None, (None, None)),
])
def test_sorts_asks(text, here, want):
    assert sort_into(text, PLACES, here) == want


def test_filming_view_hides_names_and_numbers():
    rules = [{"match": ["Jo", "Jo Sample"], "say": "a client"}]
    assert scrub("Jo Sample's site; Jo said joke, jo@x.test or 555-555-0100", rules) == (
        "a client site; a client said joke, an email address or a phone number")


# --- through the API ------------------------------------------------------------------------

class Brain:
    """Stands in for the thinking model and keeps what it was given."""

    name = "test"

    def __init__(self, answer="Two builds are moving.", fail=False):
        self.answer, self.fail, self.seen = answer, fail, []

    def select(self, profile):
        self.provider, self.model, self.effort = self, "test-model", "low"
        return self

    def complete(self, req, model):
        self.seen.append(req)
        if self.fail:
            raise TimeoutError("slow")
        return ModelResponse(text=self.answer, provider="test", model=model, mode="live",
                             input_tokens=10, output_tokens=5, cost_usd_micros=100)


@pytest.fixture()
def brain(monkeypatch):
    b = Brain()
    monkeypatch.setattr("jackson_api.routes_jarvis.make_router", lambda: b)
    return b


@pytest.fixture()
def jarvis(client, world, make_token):
    h = auth(make_token, world.alice)
    base = f"/tenants/{world.tenant_a}/jarvis"

    class J:
        headers = h

        def say(self, text, **kw):
            r = client.post(f"{base}/say", headers=h, json={"text": text, **kw})
            assert r.status_code == 200, r.text
            return r.json()

        def get(self, path):
            r = client.get(f"{base}{path}", headers=h)
            assert r.status_code == 200, r.text
            return r.json()

        def post(self, path, body=None, want=200):
            r = client.post(f"{base}{path}", headers=h, json=body or {})
            assert r.status_code == want, r.text
            return r.json()
    return J()


def rows(owner_db, model, tenant):
    owner_db.expire_all()
    return owner_db.scalars(select(model).where(model.tenant_id == tenant)).all()


def test_groups_start_from_real_businesses(jarvis, world, owner_db):
    b = jarvis.get("/board")
    assert [g["key"] for g in b["groups"][:4]] == ["builds", "apps", "conversations", "marketing"]
    biz = owner_db.get(Business, world.biz_a)
    assert biz.name in [g["name"] for g in b["groups"] if g["kind"] == "company"]
    assert b["work"] == [] and b["work_checked_at"] is None  # nothing invented
    assert len(jarvis.get("/board")["groups"]) == len(b["groups"])  # not made twice


def test_an_ask_is_saved_not_started_until_told(jarvis, world, owner_db):
    r = jarvis.say("fix the booking page")
    assert r["ask"]["work"] == "builds" and r["ask"]["status"] == "saved"
    assert "not started" in r["answer"]
    assert rows(owner_db, WorkflowRun, world.tenant_a) == []
    r = jarvis.say("start it")
    assert r["ask"]["status"] == "started" and r["answer"].startswith("Started")
    run, = rows(owner_db, WorkflowRun, world.tenant_a)
    task, = rows(owner_db, Task, world.tenant_a)
    assert run.command_type == "PLAN" and task.kind == "plan" and run.status == "queued"
    a, = jarvis.get("/groups/builds")["asks"]
    assert a["state"] == "started" and a["words"] == "Started, waiting its turn"
    assert rows(owner_db, Approval, world.tenant_a) == []
    assert "fresh ask" in jarvis.say("start it")["answer"]  # not twice


def test_a_draft_starts_by_itself_in_the_right_company(jarvis, world, owner_db):
    name = owner_db.get(Business, world.biz_a).name
    jarvis.get("/board")
    r = jarvis.say(f"write two posts for {name}")
    assert r["ask"]["status"] == "started" and "Nothing goes out without you" in r["answer"]
    run, = rows(owner_db, WorkflowRun, world.tenant_a)
    task, = rows(owner_db, Task, world.tenant_a)
    assert run.business_id == world.biz_a
    assert task.kind == "content_generate" and task.input["count"] == 2
    assert jarvis.say("fix the post button on the app")["ask"]["status"] == "saved"


def test_unclear_ask_gets_one_question_and_the_answer_files_it(jarvis, world, owner_db):
    r = jarvis.say("order more of the blue ones")
    assert r["answer"] == "Saved. Which group does that go in?"
    r = jarvis.say("conversations")
    assert r["move"]["kind"] == "file" and r["answer"].startswith("Filed in Conversations")
    a, = jarvis.get("/groups/conversations")["asks"]
    assert a["text"] == "order more of the blue ones" and a["state"] == "saved"
    assert jarvis.say("conversations")["move"]["kind"] == "open"  # nothing left to file


def test_talk_is_saved_per_place_and_reaches_the_model(jarvis, world, brain):
    jarvis.say("remember that captions stay under ten words")
    r = jarvis.say("how should captions look", group="marketing")
    assert r["answer"] == brain.answer and r["thinking"]["live"]
    assert "captions stay under ten words" in brain.seen[0].user
    assert "Marketing group open" in brain.seen[0].user
    jarvis.say("why", group="marketing")
    assert f"Jackson: {brain.answer}" in brain.seen[1].user  # it follows the conversation
    there = jarvis.get("/chat?group=marketing")["messages"]
    assert [m["who"] for m in there] == ["me", "jarvis", "me", "jarvis"]
    assert len(jarvis.get("/chat")["messages"]) == 2  # the main conversation is its own


def test_model_down_keeps_the_turn_and_says_why(jarvis, world, brain):
    brain.fail = True
    r = jarvis.say("how does the week look")
    assert not r["thinking"]["live"] and "didn't answer" in r["answer"]
    assert [m["text"] for m in jarvis.get("/chat")["messages"]][0] == "how does the week look"


def test_retry_is_one_turn(jarvis, world, owner_db):
    cid = uuid.uuid4().hex
    one = jarvis.say("fix the booking page", client_id=cid)
    two = jarvis.say("fix the booking page", client_id=cid)
    assert two["replayed"] and two["answer"] == one["answer"] and two["ask"] == one["ask"]
    assert len(rows(owner_db, JarvisAsk, world.tenant_a)) == 1


def test_secrets_are_not_saved_or_sent(jarvis, world, owner_db, brain):
    r = jarvis.say("my password is hunter2222")
    assert r["saved"] is False and "didn't save" in r["answer"]
    assert rows(owner_db, JarvisMessage, world.tenant_a) == [] and brain.seen == []


def test_private_memory_never_reaches_an_answer(jarvis, brain):
    assert "private" in jarvis.say("remember that my doctor visit is Tuesday")["answer"]
    jarvis.say("what about the doctor visit")
    assert "Tuesday" not in brain.seen[0].user.split("CONVERSATION")[0]


def work(**kw):
    return {"key": "w1", "title": "Site for Jo Sample", "work": "builds", "state": "building",
            "steps": [3, 8], "needs": "pick a color", **kw}


def test_work_shows_real_steps_and_hides_names_on_camera(jarvis, brain):
    jarvis.get("/board")
    jarvis.post("/names", {"names": [{"match": ["Jo Sample"], "say": "a client"}]})
    out = jarvis.post("/work", {"source": "test", "items": [
        work(), work(key="w2", title="Shop page", film_title="Shop page", state="waiting"),
        work(key="w3", title="Old site", state="finished", steps=None,
             link="https://example.test")]})
    assert out == {"added": 3, "updated": 0}
    page = jarvis.get("/groups/builds")
    cols = {c["key"]: c["items"] for c in page["columns"]}
    assert len(cols["building"]) == 2 and cols["not_started"] == []
    assert cols["finished"][0]["steps"] is None  # not recorded, so not shown
    text = str(jarvis.get("/groups/builds?film=true")) + str(jarvis.get("/board?film=true"))
    assert "Jo Sample" not in text and "Client build" in text and "Shop page" in text
    r = jarvis.say("good morning", film=True)
    assert "Shop page: pick a color." in r["answer"] and "Jo" not in str(r)
    jarvis.say("how is Jo Sample doing", film=True)
    assert "Jo Sample" not in brain.seen[-1].user + brain.seen[-1].system
    assert jarvis.post("/work", {"source": "t", "items": [work(steps=[9, 8])]}, 422)
    assert jarvis.post("/work", {"source": "t", "items": [work(work="nope")]}, 422)


def test_rundown_says_nothing_when_there_is_nothing(jarvis):
    r = jarvis.say("good morning")
    assert r["answer"] == "Nothing is waiting on you. Nothing is scheduled to go out today."


def test_clear_and_archive(jarvis, world, owner_db):
    jarvis.say("go back")
    jarvis.say("fix the page", group="apps") if jarvis.get("/board") else None
    jarvis.post("/chat/clear", {"group": None}, 422)  # needs the words
    assert jarvis.post("/chat/clear", {"confirm": "delete this conversation"})["removed"] >= 1
    assert len(jarvis.get("/chat?group=apps")["messages"]) == 2  # only the one he named
    jarvis.post("/groups/apps/archive")
    assert "apps" not in [g["key"] for g in jarvis.get("/board")["groups"]]
    assert owner_db.scalar(select(func.count()).select_from(JarvisAsk).where(
        JarvisAsk.tenant_id == world.tenant_a)) == 1
    g = jarvis.post("/groups", {"name": "Test Client", "words": ["tc"]}, 201)
    assert g["key"] == "test-client"
    jarvis.post("/groups", {"name": "Test Client"}, 409)


def test_owner_only_and_tenant_isolated(client, jarvis, world, make_token):
    jarvis.say("fix the booking page")
    ask = jarvis.get("/board")["asks"][0]["id"]
    for who, tenant, want in ((world.carol, world.tenant_a, 403),
                              (world.bob, world.tenant_a, 403)):
        h = auth(make_token, who)
        for path in ("board", "chat", "groups/builds", "names"):
            assert client.get(f"/tenants/{tenant}/jarvis/{path}", headers=h).status_code == want
        assert client.post(f"/tenants/{tenant}/jarvis/say", headers=h,
                           json={"text": "hi"}).status_code == want
    h = auth(make_token, world.bob)
    assert client.post(f"/tenants/{world.tenant_b}/jarvis/asks/{ask}", headers=h,
                       json={"action": "start"}).status_code == 404
    assert client.get(f"/tenants/{world.tenant_b}/jarvis/board", headers=h).json()["asks"] == []


def test_global_stop_leaves_the_ask_saved(client, jarvis, world, make_token):
    r = client.post(f"/tenants/{world.tenant_a}/stop", headers=jarvis.headers,
                    json={"reason": "test"})
    assert r.status_code in (200, 201), r.text
    out = jarvis.say("write a post about the site")
    assert out["ask"]["status"] == "saved" and "couldn't start" in out["answer"]
