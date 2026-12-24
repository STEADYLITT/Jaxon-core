"""ADR-261: a motion video per offer, drawn by HyperFrames on Jackson's own server. Only
words come from the model; the page is fixed and escaped; the program gets no keys; the
finished video is a held draft that can never be posted from here."""

import json
import os
import stat
import uuid

import pytest
from conftest import auth, run_state
from sqlalchemy import select
from test_marketing import sv

from jackson_api import motion_video as mv
from jackson_api.artifacts import LocalArtifactStore
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import Artifact, ContentItem, Task
from jackson_api.worker import Worker

OFFER = {"id": "abc123abc123", "name": "Make It Command", "price": "$499 a month",
         "link": "https://www.makeitcommand.com", "audience": "local contractors",
         "what": "Websites, booking and simple AI tools", "trading": False}
GOOD = {"hook": "Losing jobs to slow booking?", "what": "We build the site and the booking",
        "points": ["Book from a phone", "Price in writing first", "One free call"],
        "who": "For local contractors", "cta": "Book a free call"}
MP4 = b"\x00\x00\x00\x20ftypisom" + b"\x00" * 64


def t(world, p):
    return f"/tenants/{world.tenant_a}{p}"


def test_the_models_words_are_checked_and_fall_back_with_a_reason():
    words, why = mv.read_words(json.dumps(GOOD), OFFER)
    assert why is None and words == GOOD
    base = mv.template_words(OFFER)
    for bad, says in (("nope", "readable"), (json.dumps({**GOOD, "hook": ""}), "missing"),
                      (json.dumps({**GOOD, "points": "x"}), "missing"),
                      (json.dumps({**GOOD, "hook": "Guaranteed to get rich"}), "house rules"),
                      (json.dumps({**GOOD, "what": "Get 300% more jobs"}), "number")):
        words, why = mv.read_words(bad, OFFER)
        assert words == base and says in why, bad
    ok, why = mv.read_words(json.dumps({**GOOD, "cta": "From $499 a month"}), OFFER)
    assert why is None and ok["cta"] == "From $499 a month"  # his own price is fine
    long, _ = mv.read_words(json.dumps({**GOOD, "hook": "word " * 40}), OFFER)
    assert len(long["hook"]) <= mv.LIMITS["hook"] and not long["hook"].endswith("wor")


def test_the_page_is_only_escaped_words_with_nothing_to_run_or_load():
    evil = '<img src=x onerror=alert(1)><script>fetch("https://evil.test")</script>'
    page = mv.compose({**OFFER, "name": evil, "price": evil},
                      {**GOOD, "hook": evil, "points": [evil], "cta": evil})
    assert "<script" not in page and "<img" not in page and "&lt;script&gt;" in page
    for loads in ("src=", "url(", "@import", "href=", "<link", "<iframe"):
        assert loads not in page.replace("src=x", "")
    page = mv.compose(OFFER, GOOD)
    assert "www.makeitcommand.com" in page  # the address as he typed it
    assert DISCLAIMER not in page
    import html
    assert html.escape(DISCLAIMER) in mv.compose({**OFFER, "trading": True}, GOOD)


def test_the_cuts_run_back_to_back_and_stay_short():
    cuts = mv.scenes(OFFER, GOOD)
    assert [c["kind"] for c in cuts] == ["hook", "what", "point", "point", "point", "who",
                                         "cta"]
    for a, b in zip(cuts, cuts[1:], strict=False):
        assert abs(a["start"] + a["secs"] - b["start"]) < 0.051
    worst = {**{k: "a b " * 40 for k in mv.LIMITS}, "points": ["a b c d e f"] * 3}
    assert 9 <= mv.seconds(OFFER, GOOD) <= 20 and mv.seconds(OFFER, worst) < 26


def _program(tmp_path, monkeypatch, body):
    exe = tmp_path / "hyperframes"
    exe.write_text(f"#!/usr/bin/env python3\n{body}")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    chrome = tmp_path / "chrome"
    chrome.write_text("")
    monkeypatch.setenv("HYPERFRAMES_BIN", str(exe))
    monkeypatch.setenv("HYPERFRAMES_BROWSER_PATH", str(chrome))
    return exe


WRITES = ("import json,os,sys\n"
          "out=sys.argv[sys.argv.index('--output')+1]\n"
          "open(out,'wb').write(b'\\0\\0\\0\\x20ftypisom'+json.dumps(dict(os.environ)).encode())")


def test_the_program_gets_no_keys_and_no_usage_reporting(tmp_path, monkeypatch):
    _program(tmp_path, monkeypatch, WRITES)
    for k in ("ANTHROPIC_API_KEY", "DATABASE_URL", "WHOP_API_KEY", "MY_SECRET"):
        monkeypatch.setenv(k, "must-not-leak")
    env = json.loads(mv.render("<html></html>")[12:])
    assert "must-not-leak" not in json.dumps(env)
    assert env["HYPERFRAMES_NO_TELEMETRY"] == "1" and env["DO_NOT_TRACK"] == "1"
    assert env["HOME"] != os.environ.get("HOME") and not os.path.exists(env["HOME"])


def test_a_slow_failed_or_missing_program_is_refused(tmp_path, monkeypatch):
    _program(tmp_path, monkeypatch, "import time; time.sleep(30)")
    with pytest.raises(mv.Refused, match="longer than"):
        mv.render("x", timeout_s=1)
    _program(tmp_path, monkeypatch, "print('no chrome'); raise SystemExit(3)")
    with pytest.raises(mv.Refused, match="no chrome"):
        mv.render("x")
    monkeypatch.setenv("HYPERFRAMES_BIN", str(tmp_path / "gone"))
    assert not mv.installed()
    with pytest.raises(mv.Refused, match="isn't on this server"):
        mv.render("x")


# --- end to end ------------------------------------------------------------------------------

@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def _add(client, world, alice):
    r = client.post(t(world, "/app/marketing/offers"), headers=alice, json={
        k: OFFER[k] for k in ("name", "price", "link", "audience", "what", "trading")})
    assert r.status_code == 200, r.text
    return r.json()


def test_no_program_means_no_job_and_the_drafts_still_come(client, world, alice, owner_db,
                                                          monkeypatch):
    sv(owner_db, world)
    monkeypatch.setenv("HYPERFRAMES_BIN", "/nowhere")
    d = _add(client, world, alice)
    assert d["motion_video"] == "off" and d["drafted"] == 9
    assert owner_db.scalar(select(Task.id).where(Task.kind == "motion_video",
                                                 Task.tenant_id == world.tenant_a)) is None


def test_an_offer_gets_one_held_video_in_preview(client, world, alice, owner_db, maker,
                                                 monkeypatch, tmp_path):
    sv(owner_db, world)
    monkeypatch.setattr(mv, "installed", lambda: True)
    pages = []
    monkeypatch.setattr(mv, "render", lambda page, **_k: pages.append(page) or MP4)
    d = _add(client, world, alice)
    assert d["motion_video"] == "queued" and "motion video" in d["message"]
    oid = d["offer"]["id"]
    again = client.post(t(world, f"/app/marketing/offers/{oid}/run"), headers=alice).json()
    assert again["motion_video"] == "queued"  # still the one job
    store = LocalArtifactStore(str(tmp_path / "art"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "art"))
    Worker(maker, retry_base_seconds=0, artifact_store=store).run_once()
    tasks = owner_db.scalars(select(Task).where(Task.kind == "motion_video",
                                                Task.tenant_id == world.tenant_a)).all()
    assert len(tasks) == 1 and tasks[0].status == "succeeded", tasks[0].error
    out = tasks[0].output
    assert out["cost_cents"] == 0 and out["words_by"] == "the offer's own words"
    assert len(pages) == 1 and "Make" in pages[0]
    c = owner_db.get(ContentItem, uuid.UUID(out["content_id"]))
    assert c.status == "in_review" and c.review["held"] == mv.HELD and OFFER["link"] in c.body
    art = owner_db.get(Artifact, uuid.UUID(out["artifact_id"]))
    assert art.content_type == "video/mp4" and art.size_bytes == len(MP4)

    pv = client.get(t(world, "/app/preview"), headers=alice).json()
    row = next(x for x in pv["items"] if x["id"] == str(c.id))
    assert row["media"][0]["artifact_id"] == str(art.id) and row["media"][0]["url"] is None
    r = client.get(t(world, f"/artifacts/{art.id}"), headers=alice)
    assert r.content == MP4 and r.headers["content-type"] == "video/mp4"
    r = client.post(t(world, f"/app/preview/{c.id}/approve"), headers=alice,
                    json={"hash": row["hash"], "watched": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"
    pipe = client.get(t(world, f"/app/marketing/offers/{oid}"), headers=alice).json()
    create = next(n for n in pipe["nodes"] if n["key"] == "create")
    assert "motion video" in [i["title"] for i in create["items"]]
    # its own agent gets the credit on the Marketing page and on the Command board
    team = client.get(t(world, "/app/marketing/leg"), headers=alice).json()["agents"]
    assert next(a for a in team if a["key"] == "motion_maker")["waiting"] == 1
    fires = client.get(t(world, "/app/galaxy"), headers=alice).json()["fires"]
    assert ("marketing", "motion_maker") in [(f["leg"], f["agent"]) for f in fires]
    again = client.post(t(world, f"/app/marketing/offers/{oid}/run"), headers=alice).json()
    assert again["motion_video"] == "there"


def test_steady_can_load_and_download_it_in_preview(client, world, alice, owner_db, maker,
                                                    make_token, monkeypatch, tmp_path):
    from test_console_ui import console

    sv(owner_db, world)
    monkeypatch.setattr(mv, "installed", lambda: True)
    monkeypatch.setattr(mv, "render", lambda _page, **_k: MP4)
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "art"))
    oid = _add(client, world, alice)["offer"]["id"]
    Worker(maker, retry_base_seconds=0).run_once()
    cid = owner_db.scalar(select(ContentItem.id).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like(f"Offer {oid} %"),
        ContentItem.kind == "video"))
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'more/pv-h'")
        card = f"[data-preview='{cid}']"
        page.click(f"{card} .pv-stored button")
        page.wait_for_selector(f"{card} video.pv-video", state="attached")
        link = page.locator(f"{card} .pv-stored a")
        assert link.get_attribute("href").startswith("blob:")
        assert link.get_attribute("download").endswith(".mp4")
        # Preview redraws itself (tab open + a refresh, or approving another draft): a video
        # that is loading or loaded has to stay, not turn back into the button.
        page.evaluate("window.renderPreview()")
        assert page.locator(f"{card} video.pv-video").count() == 1
        assert errors == [], errors


def test_a_failed_video_can_be_asked_for_again(client, world, alice, owner_db, maker,
                                               monkeypatch):
    sv(owner_db, world)
    monkeypatch.setattr(mv, "installed", lambda: True)

    def broken(_page, **_k):
        raise mv.Refused("HyperFrames couldn't make the video: test")

    monkeypatch.setattr(mv, "render", broken)
    d = _add(client, world, alice)
    Worker(maker, retry_base_seconds=0).run_once()
    first = owner_db.scalar(select(Task).where(Task.kind == "motion_video",
                                               Task.tenant_id == world.tenant_a))
    run, _ = run_state(owner_db, str(first.run_id))
    assert run.status == "failed" and "couldn't make" in first.error
    r = client.post(t(world, f"/app/marketing/offers/{d['offer']['id']}/run"), headers=alice)
    assert r.json()["motion_video"] == "queued"
    n = owner_db.scalars(select(Task.id).where(Task.kind == "motion_video",
                                               Task.tenant_id == world.tenant_a)).all()
    assert len(n) == 2


def test_the_chart_and_the_console_know_the_motion_maker(client):
    from jackson_api import marketing_team, org_chart

    assert org_chart.find("motion_maker")[1]["key"] == "content"
    assert marketing_team.BY_KEY["motion_maker"]["keys"] == []
    assert "storedVideo" in client.get("/console/preview.js").text


def test_the_pinned_version_is_the_one_the_drafts_name():
    from pathlib import Path

    infra = Path(__file__).resolve().parents[3] / "infra/motion"
    pkg = json.loads((infra / "package.json").read_text())
    lock = json.loads((infra / "package-lock.json").read_text())
    assert pkg["dependencies"]["hyperframes"] == mv.VERSION
    assert lock["packages"]["node_modules/hyperframes"]["version"] == mv.VERSION


@pytest.mark.skipif(not mv.installed(), reason="HyperFrames isn't on this machine")
def test_a_real_render():
    data = mv.render(mv.compose(OFFER, {**GOOD, "points": GOOD["points"][:1]}))
    assert data[4:8] == b"ftyp" and len(data) > 100_000
