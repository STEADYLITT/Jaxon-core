"""ADR-161: Preview before posting. Steady sees every draft as it would go out (platform,
length, exact link and whether it's a placeholder, A/B, rules passed or failed, media with
a player) and approves, edits, rejects (and why) or asks for a better version. Post needs
the Preview yes for the exact words; any change clears it. Nothing here posts or pays."""

import json
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select, update
from test_console_ui import console
from test_whop import courses_biz

from jackson_api import preview as P
from jackson_api.db import bind_tenant
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import ContentItem, MemoryRecord
from jackson_api.models_ai.base import ModelResponse
from jackson_api.models_ai.router import ModelRouter
from jackson_api.reality import PLACEHOLDER
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "161-preview"
LINK = "https://whop.com/checkout/plan_49"
TEXT = (f"Where are you wrong on this trade? Mark the stop before you click buy.\n\n"
        f"Join the lessons here: {LINK}\n\n{DISCLAIMER}")


def draft(owner_db, world, biz, *, body=TEXT, channel="facebook", ab=None, assets=None):
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, business_id=biz, channel=channel, kind="post",
                    title="STU lesson", body=body, hashtags=[], assets=assets or [],
                    status="in_review", review={"passed": True}, ab=ab or {})
    owner_db.add(c)
    owner_db.commit()
    return c.id


def page(client, world, h):
    return client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()


def row(client, world, h, cid):
    return next(x for x in page(client, world, h)["items"] if x["id"] == str(cid))


def post(client, world, h, cid):
    return client.post(f"/tenants/{world.tenant_a}/content/{cid}/post", headers=h, json={})


def test_preview_shows_the_draft_as_it_would_go_out(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    ab = {"chosen": "A", "a": {"angle": "the stop"},
          "b": {"angle": "replay drill", "body": f"One replay drill for tonight.\n\n{LINK}"}}
    cid = draft(owner_db, world, stu, ab=ab)
    ph = draft(owner_db, world, stu, body=f"Join here: {PLACEHOLDER}", channel="instagram")
    x = row(client, world, h, cid)
    assert x["platform"] == "Facebook post" and x["text"] == TEXT and x["business"]
    assert x["chars"] == len(TEXT) and x["limit"] == 63206 and not x["over_limit"]
    assert x["links"] == [{"url": LINK, "placeholder": False}]
    assert x["ab"]["other"].startswith("One replay drill") and x["ab"]["angle"] == "the stop"
    assert all(r["ok"] for r in x["rules"]) and x["passed"] and not x["approved"]
    assert any("Risk line" in r["rule"] for r in x["rules"])
    y = row(client, world, h, ph)
    assert y["platform"] == "Instagram caption" and "photo or a video" in y["media_needed"]
    assert any(link["placeholder"] for link in y["links"])
    bad = {r["rule"]: r["ok"] for r in y["rules"]}
    assert bad["Real link (not a placeholder)"] is False and bad["Has a photo or a video"] is False
    assert bad["Risk line at the end (trading education)"] is False
    md = client.get(f"/tenants/{world.tenant_a}/app/preview/export.md", headers=h)
    assert md.status_code == 200 and "text/markdown" in md.headers["content-type"]
    assert "> Where are you wrong on this trade?" in md.text and "(PLACEHOLDER)" in md.text
    assert "**Version B (replay drill):**" in md.text and "Nothing here has been posted" in md.text
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    assert home["preview"]["waiting"] == 2 and "wait for your look" in home["preview"]["line"]


def test_post_needs_the_preview_yes_for_these_exact_words(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    cid = draft(owner_db, world, stu)
    r = post(client, world, h, cid)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "preview_first"
    url = f"/tenants/{world.tenant_a}/app/preview/{cid}"
    r = client.post(f"{url}/approve", headers=h, json={"hash": "0" * 16})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "changed"
    x = row(client, world, h, cid)
    r = client.post(f"{url}/approve", headers=h, json={"hash": x["hash"]})
    assert r.status_code == 200 and "won't go out until you press Post" in r.json()["message"]
    assert row(client, world, h, cid)["approved"]
    # Steady edits it: the yes is cleared, Post refuses again until he looks again
    r = client.post(f"{url}/edit", headers=h, json={"text": TEXT.replace("buy", "buy or sell")})
    assert r.status_code == 200 and "approve it" in r.json()["message"]
    x = row(client, world, h, cid)
    assert not x["approved"] and "buy or sell" in x["text"]
    assert post(client, world, h, cid).json()["detail"]["code"] == "preview_first"
    client.post(f"{url}/approve", headers=h, json={"hash": x["hash"]})
    assert post(client, world, h, cid).status_code == 202  # MOCK without Upload-Post
    # a change behind his back (a later rewrite) also clears it
    other = draft(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/app/preview/{other}/approve", headers=h,
                json={"hash": row(client, world, h, other)["hash"]})
    owner_db.execute(update(ContentItem).where(ContentItem.id == other)
                     .values(body=TEXT + " Act now!"))
    owner_db.commit()
    assert row(client, world, h, other)["stale"]
    assert post(client, world, h, other).json()["detail"]["code"] == "preview_first"


def test_a_hyped_edit_is_saved_but_cant_be_approved(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    cid = draft(owner_db, world, stu)
    url = f"/tenants/{world.tenant_a}/app/preview/{cid}"
    r = client.post(f"{url}/edit", headers=h, json={"text": "Make $500 a day. Act now! " + LINK})
    assert r.status_code == 200 and r.json()["message"].startswith("Saved, but it fails")
    x = row(client, world, h, cid)
    failed = [r["rule"] for r in x["rules"] if not r["ok"]]
    assert "No income, profit or win-rate claims" in failed and "No fake urgency" in failed
    r = client.post(f"{url}/approve", headers=h, json={"hash": x["hash"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "review_failed"


def test_version_b_can_be_approved_instead(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    b = f"One replay drill for tonight.\n\n{LINK}\n\n{DISCLAIMER}"
    cid = draft(owner_db, world, stu, ab={"chosen": "A", "a": {"angle": "x"},
                                          "b": {"angle": "drill", "body": b}})
    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{cid}/approve", headers=h,
                    json={"hash": P.sha(b), "variant": "B"})
    assert r.status_code == 200, r.text
    x = row(client, world, h, cid)
    assert x["approved"] and x["text"] == b and x["ab"]["other"] == TEXT


def test_reject_and_why_feeds_the_next_drafts(client, world, make_token, owner_db, maker):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    cid = draft(owner_db, world, stu)
    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{cid}/reject", headers=h,
                    json={"why": "too salesy, sounds like a guru"})
    assert r.status_code == 200 and "next drafts" in r.json()["message"]
    owner_db.expire_all()
    assert owner_db.get(ContentItem, cid).status == "rejected"
    assert post(client, world, h, cid).status_code == 409
    mem = owner_db.scalar(select(MemoryRecord).where(MemoryRecord.tenant_id == world.tenant_a,
                                                     MemoryRecord.key == P.REJECT_KEY))
    assert "too salesy" in mem.content and mem.source_type == "owner"
    assert any("too salesy" in x for x in page(client, world, h)["lessons"])

    class Ctx:  # what drafting.write / improve hand to the prompt
        tenant_id = world.tenant_a

        def db_session(self):
            return maker()
    note = P.lessons_note(Ctx())
    assert note.startswith("Steady rejected earlier drafts") and "too salesy" in note


class Rewriter:
    name = "anthropic"

    def __init__(self, text):
        self.text, self.prompts = text, []

    def available(self):
        return True

    def complete(self, req, model):
        self.prompts.append((req.system, req.user))
        return ModelResponse(text=json.dumps({"text": self.text}), provider="anthropic",
                             model="claude-opus-5-5", mode="live", input_tokens=10,
                             output_tokens=10, cost_usd_micros=100)


@pytest.mark.parametrize("ok", [True, False])
def test_make_it_better_rewrites_under_the_rules(client, world, make_token, owner_db, maker,
                                                 drain, monkeypatch, ok):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    cid = draft(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/app/preview/{cid}/approve", headers=h,
                json={"hash": row(client, world, h, cid)["hash"]})
    new = (f"Before you click buy, mark where you're wrong. Practise it on replay.\n\n"
           f"Join the lessons here: {LINK}") if ok else f"Hurry! Make $500 a day. {LINK}"
    fake = Rewriter(new)
    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{cid}/improve", headers=h,
                    json={"instruction": "shorter, one concrete tip"})
    assert r.status_code == 202 and row(client, world, h, cid)["improving"]
    Worker(maker, retry_base_seconds=0,
           router=ModelRouter(providers={"anthropic": fake})).run_once()
    system, user = fake.prompts[0]
    assert "shorter, one concrete tip" in user and "Voice:" in system
    x = row(client, world, h, cid)
    assert not x["improving"]
    owner_db.expire_all()
    c = owner_db.get(ContentItem, cid)
    if ok:  # a suggestion with the risk line by code; the old yes is gone; he picks it
        assert x["text"] == TEXT and x["proposed"].startswith("Before you click buy")
        assert x["proposed"].endswith(DISCLAIMER) and not x["approved"]
        assert post(client, world, h, cid).json()["detail"]["code"] == "preview_first"
        r = client.post(f"/tenants/{world.tenant_a}/app/preview/{cid}/edit", headers=h,
                        json={"text": x["proposed"]})
        assert r.status_code == 200
        y = row(client, world, h, cid)
        assert y["text"] == x["proposed"] and not y["proposed"] and not y["approved"]
    else:  # hype: the old words stay, with the reason
        assert x["text"] == TEXT and not x["proposed"] and "broke the rules" in x["improve_failed"]
        assert c.status == "approved"


def test_a_post_with_a_clip_needs_watching_first(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    clip = {"url": "https://v3.fal.media/files/out.mp4", "kind": "video",
            "rights": "generated", "proof": "fal veo3 request r1"}
    cid = draft(owner_db, world, stu, channel="tiktok", assets=[clip])
    x = row(client, world, h, cid)
    assert x["has_video"] and x["media"][0]["url"] == clip["url"]
    assert any(r["rule"].startswith("Has a vertical video") and r["ok"] for r in x["rules"])
    url = f"/tenants/{world.tenant_a}/app/preview/{cid}/approve"
    r = client.post(url, headers=h, json={"hash": x["hash"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "watch_first"
    assert client.post(url, headers=h, json={"hash": x["hash"], "watched": True}
                       ).status_code == 200
    assert row(client, world, h, cid)["watched"]
    clips = page(client, world, h)["clips"]
    assert clips == [{**clips[0], "kind": "video", "url": clip["url"], "approved": True}]


def test_csp_lets_the_players_play():
    from jackson_api.routes_dashboard import _csp

    assert "media-src 'self' blob: https://*.fal.media" in _csp()


def _shots(page, where, name):
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{where}-{name}.png"), full_page=False)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_preview_page_approve_edit_reject_desktop_and_phone(client, world, make_token, owner_db,
                                                            where, monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    b = f"One replay drill for tonight.\n\n{LINK}\n\n{DISCLAIMER}"
    one = draft(owner_db, world, stu, ab={"chosen": "A", "a": {"angle": "the stop"},
                                          "b": {"angle": "replay drill", "body": b}})
    two = draft(owner_db, world, stu, body=f"Join here: {PLACEHOLDER}", channel="instagram")
    clip = draft(owner_db, world, stu, channel="tiktok", assets=[{
        "url": "https://v3.fal.media/files/out.mp4", "kind": "video", "rights": "generated"}])
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#pv44 .pv-line")
        assert "3 draft(s) wait for your look" in page.text_content("#pv44")
        page.click("#pv44 button")
        page.wait_for_selector(f"[data-preview='{one}'] .pv-text")
        assert "Preview before posting" in page.text_content("#more-jump")
        card = f"[data-preview='{one}']"
        assert "Facebook post" in page.text_content(card)
        assert LINK in page.text_content(f"{card} .pv-facts")
        assert "✓ Risk line" in page.text_content(f"{card} .pv-rules")
        assert "PLACEHOLDER" in page.text_content(f"[data-preview='{two}'] .pv-facts")
        assert page.locator(f"[data-preview='{clip}'] video.pv-video").count() == 1
        page.locator(card).scroll_into_view_if_needed()
        _shots(page, where, "preview")
        page.click(f"{card} .pv-approve")
        page.wait_for_selector("#toast44:has-text('Approved')")
        page.wait_for_selector(f"{card}.approved")
        # the clip asks "did you watch it?" first
        page.click(f"[data-preview='{clip}'] .pv-approve")
        page.wait_for_selector("#ask44[open]:has-text('Did you watch the whole clip?')")
        page.click("#ask44 button.cancel")
        # reject with a reason
        page.click(f"[data-preview='{two}'] .pv-reject")
        page.wait_for_selector("#ask44[open]:has-text('Reject, and why?')")
        page.fill("#ask44 .ask-input", "wrong audience")
        page.click("#ask44 button.ok")
        page.wait_for_selector("#pv-lessons li:has-text('wrong audience')")
        # Post now on Home shows the words one last time
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector(f"[data-post='{one}'] .post-now")
        page.click(f"[data-post='{one}'] .post-now")
        page.wait_for_selector("#ask44[open]:has-text('Last look')")
        assert "Where are you wrong on this trade?" in page.text_content("#ask44")
        _shots(page, where, "post-last-look")
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44.ok:has-text('MOCK post queued')", timeout=15_000)
        assert errors == [], errors
    owner_db.expire_all()
    assert owner_db.get(ContentItem, one).status == "scheduled"  # MOCK: nothing really goes out
    assert owner_db.get(ContentItem, two).status == "rejected"
    assert owner_db.get(ContentItem, clip).status == "in_review"  # not approved, not posted


def test_where_a_community_post_goes_is_plain():
    """ADR-167: Preview names the exact destination of a community post."""
    from jackson_api.preview import where as W

    assert W({"community": "learnprogramming"}, "reddit", "community_post") == \
        "r/learnprogramming"
    assert W({"channel": "welcome"}, "discord", "welcome") == "#welcome on Discord (pinned)"
    assert W({}, "discord", "announce") == "the Discord announcements channel"
    assert W({}, "telegram", "bot_promo") == "the Telegram chat (every bot run)"
    assert W(None, "instagram", "post") is None


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_preview_shows_where_a_reddit_post_goes(client, world, make_token, owner_db, where):
    stu = courses_biz(owner_db, world, name="Replay Trainer")
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, business_id=stu, channel="reddit",
                    kind="community_post", title="How I practise reading charts",
                    body="Replay one old session a day and write down every decision.\n\n"
                         "Disclosure: I run Replay Trainer.", hashtags=[], assets=[],
                    status="in_review", review={"passed": True, "target": {
                        "community": "learnprogramming", "step_id": ""}})
    owner_db.add(c)
    owner_db.commit()
    h = auth(make_token, world.alice)
    assert row(client, world, h, c.id)["where"] == "r/learnprogramming"
    assert row(client, world, h, c.id)["platform"] == "Reddit post"
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#pv44 .pv-line")
        page.click("#pv44 button")
        card = f"[data-preview='{c.id}']"
        page.wait_for_selector(f"{card} .pv-where")
        assert page.text_content(f"{card} .pv-where") == "Goes to: r/learnprogramming"
        page.locator(card).scroll_into_view_if_needed()
        out = OUT.parent / "167-where"
        out.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(out / f"{where}-reddit-preview.png"), full_page=False)
        assert errors == [], errors
