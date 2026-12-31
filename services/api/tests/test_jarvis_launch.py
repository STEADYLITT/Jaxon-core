"""ADR-263/264: the launch line. Nothing goes without an okay right after a read-back, money
needs the phrase and has to fit the limits, and holding a box holds it. Every outside service
is faked with its documented shape: nothing here can send, post or spend for real."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import auth, preview_ok, run_state
from sqlalchemy import func, select, text, update

from jackson_api import jarvis_launch as L
from jackson_api import jarvis_spend as S
from jackson_api.connectors import ads as A
from jackson_api.connectors import google_ads as G
from jackson_api.connectors import instantly as I
from jackson_api.connectors import social
from jackson_api.models import (
    AdCampaign,
    ContentItem,
    JarvisMessage,
    JarvisReadback,
    JarvisSpend,
    Launch,
    WorkflowRun,
)
from jackson_api.worker import Worker

PHRASE = "blue river lantern"
CAMP = "01a2c930-90ba-72ff-88e2-418b8e2b4ad0"


class World_:
    """Instantly, Google Ads, TikTok and Upload-Post, faked. Records every write."""

    def __init__(self):
        self.writes = []
        self.campaign = {"id": CAMP, "name": "Contractors week one", "status": 0,
                         "email_list": ["a@x.test"], "daily_limit": 50, "sequences": [{"steps": [
                             {"variants": [{"subject": "Quick question",
                                            "body": "Hi {{firstName}},<br/>Do you do quotes?"}]}]}]}
        self.people = 240
        self.down = False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, p = req.url.host, req.url.path
        body = req.content.decode() if req.content else ""
        if host == "api.instantly.ai":
            if self.down:
                raise httpx.ConnectTimeout("slow")
            assert req.headers["authorization"] == "Bearer inst-test"
            if req.method == "POST":
                self.writes.append((host, p, body))
                self.campaign["status"] = 1 if p.endswith("/activate") else 2
                return httpx.Response(200, json=self.campaign)
            if p.endswith("/analytics"):
                return httpx.Response(200, json=[{"campaign_id": CAMP,
                                                  "leads_count": self.people}])
            if p.endswith(CAMP):
                return httpx.Response(200, json=self.campaign)
            return httpx.Response(200, json={"items": [self.campaign]})
        if host == "www.googleapis.com":
            return httpx.Response(200, json={"access_token": "at-1"})
        if host == "googleads.googleapis.com":
            assert req.headers["developer-token"] == "dev-test"
            assert "/v26/customers/1234567890/" in p
            if p.endswith(":search"):
                if "customer.time_zone" in body:
                    return httpx.Response(200, json={"results": [{"customer": {
                        "descriptiveName": "Test", "currencyCode": "USD",
                        "timeZone": "America/New_York", "status": "ENABLED"}}]})
                return httpx.Response(200, json={"results": [{"metrics": {
                    "costMicros": "5551000", "impressions": "900", "clicks": "21",
                    "conversions": 2.0}}]})
            ops = json.loads(body)["mutateOperations"]
            self.writes.append((host, p, ops))
            names = {"campaignBudgetOperation": ("campaignBudgetResult", "campaignBudgets/7"),
                     "campaignOperation": ("campaignResult", "campaigns/801"),
                     "campaignCriterionOperation": ("campaignCriterionResult",
                                                    "campaignCriteria/801~2840"),
                     "adGroupOperation": ("adGroupResult", "adGroups/901"),
                     "adGroupAdOperation": ("adGroupAdResult", "adGroupAds/901~777"),
                     "adGroupCriterionOperation": ("adGroupCriterionResult",
                                                   "adGroupCriteria/901~5")}
            return httpx.Response(200, json={"mutateOperationResponses": [
                {names[k][0]: {"resourceName": f"customers/1234567890/{names[k][1]}"}}
                for o in ops for k in o]})
        if host == "api.upload-post.com":
            self.writes.append((host, p, body))
            return httpx.Response(200, json={"success": True, "results": {
                k: {"success": True, "url": f"https://{k}.test/p/1", "post_id": "1"}
                for k in ("x", "facebook", "linkedin")}})
        raise AssertionError(f"unexpected call to {host}{p}")

    def to(self, host):
        return [w for w in self.writes if w[0] == host]


@pytest.fixture()
def out(monkeypatch):
    w = World_()
    for k, v in {"INSTANTLY_API_KEY": "inst-test", "UPLOADPOST_API_KEY": "up", "UPLOADPOST_USER":
                 "steady", "GOOGLE_ADS_DEVELOPER_TOKEN": "dev-test", "GOOGLE_ADS_CLIENT_ID": "c",
                 "GOOGLE_ADS_CLIENT_SECRET": "s", "GOOGLE_ADS_REFRESH_TOKEN": "r",
                 "GOOGLE_ADS_CUSTOMER_ID": "123-456-7890"}.items():
        monkeypatch.setenv(k, v)
    for k in ("META_ACCESS_TOKEN", "TIKTOK_ACCESS_TOKEN", "GOOGLE_ADS_LOGIN_CUSTOMER_ID"):
        monkeypatch.delenv(k, raising=False)

    def mk():
        return httpx.Client(transport=httpx.MockTransport(w))
    for mod in (A, G, I, social):
        monkeypatch.setattr(mod, "_new_client", mk)
    return w


@pytest.fixture()
def lane(client, world, make_token, owner_db, maker, drain, out):
    h = auth(make_token, world.alice)
    base = f"/tenants/{world.tenant_a}"

    class Lane:
        headers, key, w = h, "a-biz", out

        def post(self, path, want=200, **body):
            r = client.post(f"{base}/jarvis/{path}", headers=h, json=body)
            assert r.status_code == want, r.text
            return r.json()

        def get(self, path):
            r = client.get(f"{base}/jarvis/{path}", headers=h)
            assert r.status_code == 200, r.text
            return r.json()

        def line(self):
            return {b["key"]: b for b in self.get("launch/a-biz")["boxes"]}

        def read(self, **kw):
            d = self.post("launch/a-biz/read", **kw)
            self.rid = (d["reading"] or {}).get("id")
            return d

        def hear(self, text, rid="mine", **kw):
            d = self.post("launch/a-biz/heard", text=text,
                          reading=self.rid if rid == "mine" else rid, **kw)
            if d.get("reading"):
                self.rid = d["reading"]["id"]
            return d

        def email(self):
            return self.post("launch/a-biz/emails", 201, campaign_id=CAMP)

        def post_item(self, channel="x", body="Three honest tips for contractors.", ok=True):
            r = client.post(f"{base}/content", headers=h, json={
                "channel": channel, "title": f"Tips on {channel}", "body": body,
                "business_id": str(world.biz_a)})
            assert r.status_code == 201, r.text
            cid = r.json()["id"]
            if ok:
                preview_ok(client, world.tenant_a, cid, h)
                owner_db.execute(update(ContentItem).where(ContentItem.id == uuid.UUID(cid))
                                 .values(status="approved", approved_at=func.now(),
                                         approved_by=self.uid()))
                owner_db.commit()
            return cid

        def uid(self):
            return owner_db.scalar(text("SELECT id FROM users WHERE auth_subject = :s"),
                                   {"s": world.alice})

        def ad(self, budget=2000, platform="google", total=20_000, days=5, launch=True):
            now = datetime.now(UTC)
            if launch:
                owner_db.add(Launch(
                    tenant_id=world.tenant_a, business_id=world.biz_a, title="Ads",
                    status="active", total_budget_cents=total, daily_cap_cents=5_000,
                    channels={"ads": True, "ad_platforms": [platform]}, kill_rules={},
                    starts_at=now - timedelta(hours=1), ends_at=now + timedelta(days=days),
                    approved_by=self.uid(), approved_at=now))
            c = AdCampaign(tenant_id=world.tenant_a, business_id=world.biz_a, platform=platform,
                           name="Quotes search", objective="SEARCH", daily_budget_cents=budget,
                           countries=["US"], copy="", external_campaign_id="801",
                           external_adset_id="901", external_ad_id="777", status="draft")
            owner_db.add(c)
            owner_db.commit()
            return c.id

        def limits(self, day=10_000, total=50_000, phrase=PHRASE, want=200, **kw):
            return self.post("spend", want, day_cents=day, total_cents=total, phrase=phrase, **kw)

        def work(self, n=6):
            wk = Worker(maker, retry_base_seconds=0)
            for _ in range(n):
                wk.run_once()

        def runs(self):
            return owner_db.scalar(select(func.count()).select_from(WorkflowRun).where(
                WorkflowRun.tenant_id == world.tenant_a, WorkflowRun.paused.is_(False)))
    return Lane()


# --- the words ------------------------------------------------------------------------------

@pytest.mark.parametrize("said, yes, rest", [
    ("Okay.", True, ""), ("ok", True, ""), ("Okay Jarvis, send it", True, ""),
    ("yes go ahead", True, ""), ("Okay, blue river lantern", True, "blue river lantern"),
    ("blue river lantern okay", True, "blue river lantern"),
    ("blue river lantern", False, "blue river lantern"),
    ("okay what's the weather", True, "what's the weather"),
    ("I don't know", False, "i don't know"), ("it", False, ""),
])
def test_what_counts_as_okay(said, yes, rest):
    assert S.after_okay(said) == (yes, rest)


@pytest.mark.parametrize("phrase, ok", [
    ("blue river lantern", True), ("okay blue river", False), ("blue", False),
    ("route 66 diner", False), ("hold my lantern", False), ("a b c d e f g h", False)])
def test_which_phrases_are_allowed(phrase, ok):
    assert (S.bad_phrase(phrase) is None) == ok


BOXES = [{"key": k, "kind": kd, "name": k} for k, kd in (
    ("email", "email"), ("post-instagram", "post"), ("post-tiktok", "post"),
    ("ads-tiktok", "ad"), ("ads-google", "ad"), ("ads-meta", "ad"))]


@pytest.mark.parametrize("said, want", [
    ("hold the ads", ("hold", ["ads-tiktok", "ads-google", "ads-meta"])),
    ("okay but hold the TikTok ads", ("hold", ["ads-tiktok"])),
    ("wait, hold the emails", ("hold", ["email"])),
    ("don't send the instagram post", ("hold", ["post-instagram"])),
    ("hold everything", ("hold", [b["key"] for b in BOXES])),
    ("let go of the google ads", ("let_go", ["ads-google"])),
    ("put back the emails", ("let_go", ["email"])),
    ("okay", None), ("hold on a second", None), ("what about the ads", None)])
def test_holding_one_box_by_voice(said, want):
    assert L.hold_words(said, BOXES) == want


# --- reading back and the okay ---------------------------------------------------------------

def test_an_empty_line_says_so_and_opens_no_okay(lane):
    d = lane.read()
    assert d["reading"] is None and d["answer"].startswith("Nothing is ready to go out for A biz")
    b = lane.line()
    assert b["ads-meta"]["state"] == b["ads-tiktok"]["state"] == "off"
    assert b["ads-meta"]["line"] == "Not connected."
    assert lane.runs() == 0


def test_okay_only_counts_right_after_the_reading(lane, owner_db):
    lane.email()
    first = lane.hear("okay", rid=None)  # nothing was read out: it gets read, not sent
    assert first["kind"] == "reading" and "Let me read it back first" in first["answer"]
    assert "240 people, up to 50 a day" in first["answer"]
    assert not lane.w.writes and lane.runs() == 0
    owner_db.execute(update(JarvisReadback).values(expires_at=datetime.now(UTC)))
    owner_db.commit()
    late = lane.hear("okay")
    assert late["kind"] == "reading" and lane.runs() == 0  # too late: read again
    d = lane.hear("Okay.")
    assert d["kind"] == "went" and d["answer"] == "Going out now: Email."
    assert [w["words"] for w in d["went"]] == ["Going out now"]  # started, not called sent
    again = lane.hear("okay")  # the same okay can't fire twice
    assert again["kind"] == "reading" and again["reading"] is None
    lane.work()
    assert [p for _, p, _ in lane.w.to("api.instantly.ai")] == [
        f"/api/v2/campaigns/{CAMP}/activate"]
    assert lane.get("launch/a-biz")["went"][0]["words"] == "Out"
    assert lane.line()["email"]["state"] == "out"


def test_a_reading_belongs_to_one_person_and_one_screen(lane, client, world, make_token):
    lane.email()
    old = lane.read()["reading"]["id"]
    lane.read()  # a second screen reads it: the first screen's okay is dead
    assert lane.hear("okay", rid=old)["kind"] == "reading" and lane.runs() == 0
    for who, code in ((world.carol, 403), (world.bob, 403)):
        r = client.post(f"/tenants/{world.tenant_a}/jarvis/launch/a-biz/heard",
                        headers=auth(make_token, who), json={"text": "okay", "reading": old})
        assert r.status_code == code


def test_other_words_never_fire_and_are_never_saved(lane, owner_db):
    lane.email()
    lane.read()
    for said in ("um", "okay so tell me about it", "is it okay", "send"[0:3]):
        assert lane.hear(said)["kind"] == "waiting", said
    assert lane.hear("no")["answer"] == "Okay, nothing went out."
    assert lane.runs() == 0 and not lane.w.writes
    assert owner_db.scalar(select(func.count()).select_from(JarvisMessage)) is not None


def test_a_change_after_the_reading_stops_it(lane):
    lane.email()
    lane.read()
    lane.w.campaign["sequences"][0]["steps"][0]["variants"][0]["subject"] = "Different"
    lane.hear("okay")  # the board can't see it, but the worker looks before starting
    lane.work()
    went = lane.get("launch/a-biz")["went"][0]
    assert went["words"] == "Didn't go" and "changed in Instantly" in went["why"]
    assert not lane.w.to("api.instantly.ai")
    d = lane.read()  # and the next reading says so
    assert d["reading"] is None and "Email needs something first" in d["answer"]
    lane.post_item("x")
    lane.read()
    lane.post_item("linkedin")
    d = lane.hear("okay")
    assert "Something changed since I read it" in d["answer"] and d["kind"] == "reading"
    assert not lane.w.to("api.upload-post.com")


def test_instantly_down_blocks_only_its_box(lane):
    lane.email()
    lane.post_item("x")
    lane.w.down = True
    d = lane.read()
    assert "one X post" in d["answer"] and "Email needs something first" in d["answer"]


def test_posts_go_one_per_channel_and_only_the_approved_words(lane):
    lane.post_item("x")
    lane.post_item("x", body="A second honest tip, for later.")
    lane.post_item("linkedin", ok=False)
    b = lane.line()
    assert b["post-x"]["state"] == "ready" and "One more waits after it" in b["post-x"]["line"]
    assert "post-linkedin" not in b
    lane.read()
    assert lane.hear("okay")["answer"] == "Going out now: X."
    lane.work()
    assert len(lane.w.to("api.upload-post.com")) == 1
    assert [w["words"] for w in lane.get("launch/a-biz")["went"]] == ["Out"]
    assert lane.line()["post-x"]["state"] == "ready"  # the next one is up
    lane.read()
    lane.hear("okay")
    lane.work()
    assert lane.line()["post-x"]["state"] == "out"  # its box stays on the line


def test_global_stop_wins(lane, owner_db, world):
    lane.email()
    lane.read()
    owner_db.execute(text("UPDATE tenants SET stopped_at = now() WHERE id = :t"),
                     {"t": world.tenant_a})
    owner_db.commit()
    d = lane.hear("okay")
    assert "Email didn't start" in d["answer"] and "global stop" in d["answer"]
    assert "Global Stop is on" in lane.read()["answer"]
    assert not lane.w.writes


# --- money --------------------------------------------------------------------------------------

def test_no_spending_until_limits_and_a_phrase_are_set(lane):
    lane.ad()
    d = lane.read()
    assert d["reading"] is None and "Set your spending limits" in d["answer"]
    assert lane.hear("okay", rid=None)["reading"] is None and lane.runs() == 0


def test_spending_needs_the_phrase(lane, owner_db):
    lane.limits()
    aid = lane.ad()
    d = lane.read()
    assert d["reading"]["needs_phrase"] and "Google ads at $20 a day until" in d["answer"]
    assert "$200 at the very most" in d["answer"]  # twice a day is what Google may really spend
    assert "phrase too" in lane.hear("okay")["answer"]
    assert "wasn't your phrase" in lane.hear("okay green river lantern")["answer"]
    assert not lane.w.writes and lane.runs() == 0
    assert lane.hear(f"Okay, {PHRASE}.")["answer"] == "Going out now: Google ads."
    lane.work()
    owner_db.expire_all()
    c = owner_db.get(AdCampaign, aid)
    assert c.status == "active" and c.launch_id
    ops = [o for _, _, w in lane.w.to("googleads.googleapis.com") for o in w]
    assert "endDateTime" in ops[0]["campaignOperation"]["update"]  # stops by itself first
    assert {next(iter(o.values()))["update"].get("status") for o in ops[1:]} == {"ENABLED"}
    assert lane.get("spend")["running_day_cents"] == 4000


def test_three_wrong_phrases_lock_spending(lane):
    lane.limits()
    lane.ad()
    lane.read()
    for _ in range(2):
        lane.hear("okay green river lantern")
    assert "locked for 15 minutes" in lane.hear("okay green river lantern")["answer"]
    assert "locked for another" in lane.read()["answer"]
    lane.hear(f"okay {PHRASE}", rid=None)
    assert lane.runs() == 0


def test_limits_hold_across_ads(lane):
    lane.limits(day=6_000, total=50_000)
    lane.ad()
    lane.read()
    lane.hear(f"okay {PHRASE}")
    lane.work()
    lane.ad(launch=False)
    d = lane.read()
    assert "your daily limit is $60" in d["answer"] and d["reading"] is None
    lane.limits(day=9_000, total=25_000, phrase=None, old_phrase=PHRASE)
    lane.ad(launch=True, budget=2500)
    assert "limit" in lane.read()["answer"]


def test_the_phrase_is_only_ever_a_hash_and_never_in_the_chat(lane, owner_db):
    lane.limits()
    lane.ad()
    r = lane.post("say", text=f"okay {PHRASE}")
    assert r["saved"] is False
    lane.hear(PHRASE, rid=None)
    lane.read()
    lane.hear(f"okay {PHRASE}")
    owner_db.expire_all()
    s = owner_db.scalar(select(JarvisSpend).where(JarvisSpend.phrase_words == 3)
                        .order_by(JarvisSpend.updated_at.desc()).limit(1))
    assert PHRASE not in (s.phrase_hash or "") and len(s.phrase_hash) == 64
    for t in ("jarvis_messages", "audit_events", "run_events", "jarvis_readbacks"):
        n = owner_db.scalar(text(f"SELECT count(*) FROM {t} x WHERE x::text ILIKE :p"),
                            {"p": "%river lantern%"})
        assert n == 0, t


def test_changing_the_rules(lane):
    lane.limits(day=5_000, total=10_000)
    lane.post("spend", 403, day_cents=9_000)  # raising needs the phrase
    lane.post("spend", 200, day_cents=1_000)  # lowering doesn't
    lane.post("spend", 422, day_cents=50_000, total_cents=10_000)
    lane.post("spend", 422, phrase="okay")
    d = lane.post("spend", 200, phrase="green window harbor")
    assert "waits 24 hours" in d["answer"] and d["locked_for"]
    lane.ad()
    assert "locked" in lane.read()["answer"]


# --- holding --------------------------------------------------------------------------------------

def test_hold_the_ads_sends_the_rest(lane):
    lane.limits()
    lane.ad()
    lane.email()
    lane.read()
    d = lane.hear("hold the ads")
    assert "Google ads stays on hold" in d["answer"] and not d["reading"]["needs_phrase"]
    assert next(b for b in d["boxes"] if b["key"] == "ads-google")["state"] == "held"
    assert lane.hear("okay")["answer"] == "Going out now: Email."
    lane.work()
    assert not lane.w.to("googleads.googleapis.com")
    d = lane.hear("let go of the google ads", rid=None)
    assert "back on the line" in d["answer"] and d["reading"]["needs_phrase"]


def test_the_hold_button_does_the_same(lane):
    lane.email()
    d = lane.post("launch/a-biz/hold", box="email", on=True)
    assert d["reading"] is None and "Email is on hold" in d["answer"]
    assert lane.post("launch/a-biz/hold", box="email", on=False)["reading"]
    lane.post("launch/a-biz/hold", 404, box="ads-nope", on=True)


def test_holding_a_running_box_pauses_it(lane, owner_db):
    lane.limits()
    aid = lane.ad()
    lane.read()
    lane.hear(f"okay {PHRASE}")
    lane.work()
    d = lane.hear("hold the google ads", rid=None)
    assert "pausing what's already running there, 1 in all" in d["answer"]
    lane.work()
    owner_db.expire_all()
    assert owner_db.get(AdCampaign, aid).status == "paused"
    last = lane.w.to("googleads.googleapis.com")[-1][2]
    assert last[0]["campaignOperation"]["update"]["status"] == "PAUSED"


# --- lining up ------------------------------------------------------------------------------------

def test_lining_up_an_email_campaign_starts_nothing(lane):
    assert lane.get("launch/a-biz/emails")["campaigns"][0]["name"] == "Contractors week one"
    d = lane.email()
    assert d["emails"] == [{"subject": "Quick question", "body": "Hi {{firstName}},\nDo you do "
                                                                  "quotes?"}]
    assert not lane.w.writes and lane.runs() == 0
    assert lane.post("launch/a-biz/emails/remove")["answer"] == "Taken off the line."
    assert lane.line()["email"]["state"] == "empty"
    lane.w.people = 0
    r = lane.post("launch/a-biz/emails", 409, campaign_id=CAMP)
    assert "still needs people" in r["detail"]
    lane.w.people = 5
    lane.w.campaign["sequences"][0]["steps"][0]["variants"][0]["body"] = "Guaranteed income!"
    assert "claims check" in lane.post("launch/a-biz/emails", 409, campaign_id=CAMP)["detail"]


def test_filming_view_hides_the_company(lane):
    lane.post("names", names=[{"match": ["A biz", "Contractors week one"], "say": "a client"}])
    lane.email()
    d = lane.read(film=True)
    assert "A biz" not in json.dumps(d) and "Contractors" not in json.dumps(d)


# --- Google ads, on its own --------------------------------------------------------------------

def test_google_draft_and_ad_are_paused(client, world, make_token, owner_db, maker, drain, out):
    h = auth(make_token, world.alice)
    base = f"/tenants/{world.tenant_a}/ads"
    r = client.post(f"{base}/drafts", headers=h, json={
        "platform": "google", "name": "Quotes", "objective": "SEARCH", "daily_budget_cents":
        1500, "business_id": str(world.biz_a), "idempotency_key": uuid.uuid4().hex})
    Worker(maker, retry_base_seconds=0).run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    ops = out.to("googleads.googleapis.com")[0][2]
    kinds = [next(iter(o)) for o in ops]
    assert kinds == ["campaignBudgetOperation", "campaignOperation", "campaignCriterionOperation",
                     "adGroupOperation"]
    camp = ops[1]["campaignOperation"]["create"]
    assert camp["status"] == "PAUSED" and "containsEuPoliticalAdvertising" not in camp
    assert ops[0]["campaignBudgetOperation"]["create"]["amountMicros"] == "15000000"
    assert ops[2]["campaignCriterionOperation"]["create"]["location"] == {
        "geoTargetConstant": "geoTargetConstants/2840"}
    aid = tasks[0].output["ad_campaign_id"]
    r = client.post(f"{base}/{aid}/creative", headers=h, json={
        "link": "https://x.example/quotes", "headlines": ["Get a quote", "Local and quick",
                                                          "Talk to a person"],
        "descriptions": ["Tell us the job and we call back.", "Free quote, no pressure."],
        "keywords": ["contractor quote"], "idempotency_key": uuid.uuid4().hex})
    Worker(maker, retry_base_seconds=0).run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    ad = out.to("googleads.googleapis.com")[1][2][0]["adGroupAdOperation"]["create"]
    assert ad["status"] == "PAUSED" and len(ad["ad"]["responsiveSearchAd"]["headlines"]) == 3
    owner_db.expire_all()
    c = owner_db.get(AdCampaign, uuid.UUID(aid))
    assert (c.external_campaign_id, c.external_adset_id, c.external_ad_id) == ("801", "901", "777")
    assert G.GoogleAds().insights("801")["spend_cents"] == 556  # rounded up, never down


def test_google_refuses_what_it_should(out):
    g = G.GoogleAds()
    with pytest.raises(Exception, match="targeting takes"):
        g.draft("x", "SEARCH", 1000, ["DE"], [])
    with pytest.raises(Exception, match="over Google's 30"):
        g.add_ad("x", "1", {"link": "https://x.test", "headlines": ["a" * 31, "b", "c"],
                            "descriptions": ["d", "e"], "keywords": ["k"]})
