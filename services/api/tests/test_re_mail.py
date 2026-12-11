"""ADR-202: direct mail. Letters or postcards for every traced owner with a mailing address
who passes the gate for mail; each piece waits in Preview; only approved pieces are marked
mailed, each a 'sent' outcome; the cost is what Steady typed. Jackson never mails."""

from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console

from jackson_api import booking, re_gate, re_hub, re_pipeline, re_skip
from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "202-re-mail"
LIST = "45 Pine Rd, York, PA 17401, $60,000\n9 Elm St, York, PA 17403, $150,000\n"
PINE = {"name": "J SMITH", "mail": "PO Box 9, York, PA 17405", "source": "York assessment"}
ELM = {"name": "A JONES", "mail": "9 Elm St, York, PA 17403", "source": "York deed"}
SIGN = {"sender_name": "Steady", "company": "Steady Ventures", "phone": "717-555-0199"}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def setup(db, tenant):
    re_hub.import_rows(db, tenant, None, LIST, "absentee")
    out = {}
    for ld in re_hub.hub(db, tenant)["leads"]:
        who = PINE if ld["address"].startswith("45") else ELM
        re_skip.queue(db, tenant, None, ld["id"])
        t = re_skip.update(db, tenant, None, ld["id"], {"contact": who})
        out[who["name"]] = (ld, t["contacts"][0])
    booking.save_address(db, tenant, None, "123 Main St, York, PA 17401")
    return out


def approve(client, world, h, content_id):
    r = client.post(f"/tenants/{world.tenant_a}/content/{content_id}/approve", headers=h)
    assert r.status_code == 200, r.text


def test_batch_goes_to_preview_and_leaves_out_opt_outs(client, world, make_token, owner_db):
    got = setup(owner_db, world.tenant_a)
    ld, c = got["A JONES"]
    re_gate.opt_out(owner_db, world.tenant_a, None, ld["id"], c["id"], how="test")
    owner_db.commit()
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/mail/batch"), headers=h, json={**SIGN, "format": "postcard"})
    assert r.status_code == 200, r.text
    b = r.json()["batch"]
    assert [p["name"] for p in b["pieces"]] == ["J SMITH"] and b["waiting"] == 1
    assert "opted out" in " ".join(r.json()["left_out"][0]["why"])
    item = owner_db.scalar(select(ContentItem).where(ContentItem.kind == "seller_postcard",
                                                     ContentItem.tenant_id == world.tenant_a))
    assert item.status == "in_review"
    assert "This is Steady with Steady Ventures" in item.body and "717-555-0199" in item.body
    assert "[OPT-OUT" in item.body and "Mail to: J SMITH, PO Box 9" in item.body
    n = {s["key"]: s["n"] for s in re_pipeline.board(owner_db, world.tenant_a)["stages"]}
    assert n["queued"] == 1 and n["sent"] == 0
    for bad in ({"format": "fax"}, {"most": 0}, {"most": 9999}):
        assert client.post(u(world, "/mail/batch"), headers=h, json=bad).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/mail/batch"), headers=carol, json=SIGN).status_code == 403


def test_wholesaling_needs_the_act52_placeholder(client, world, make_token, owner_db):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    client.put(u(world, "/gate/settings"), headers=h, json={"wholesaling": True})
    r = client.post(u(world, "/mail/batch"), headers=h, json=SIGN)
    assert len(r.json()["batch"]["pieces"]) == 2  # the letter carries the placeholder
    assert "ACT 52" in owner_db.scalar(select(ContentItem.body).where(
        ContentItem.kind == "seller_letter", ContentItem.tenant_id == world.tenant_a)).upper()


def test_only_approved_pieces_are_mailed_at_the_typed_cost(client, world, make_token,
                                                           owner_db):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    h = auth(make_token, world.alice)
    b = client.post(u(world, "/mail/batch"), headers=h, json=SIGN).json()["batch"]
    r = client.post(u(world, f"/mail/batch/{b['id']}/mailed"), headers=h,
                    json={"cost_per_piece": "0.85"})
    assert r.status_code == 409 and "approve the pieces in Preview" in r.text
    csv_text = client.get(u(world, f"/mail/batch/{b['id']}.csv"), headers=h).text
    assert csv_text.count("NOT APPROVED - do not mail") == 2
    approve(client, world, h, b["pieces"][0]["content_id"])
    assert client.post(u(world, f"/mail/batch/{b['id']}/mailed"), headers=h,
                       json={"cost_per_piece": "x"}).status_code == 409
    r = client.post(u(world, f"/mail/batch/{b['id']}/mailed"), headers=h,
                    json={"cost_per_piece": "$0.85"})
    assert r.status_code == 200 and r.json()["mailed"] == 1 and r.json()["cost_cents"] == 85
    assert r.json()["batch"]["status"] == "partly mailed"
    board = re_pipeline.board(owner_db, world.tenant_a)
    n = {s["key"]: (s["n"], s["cost_cents"]) for s in board["stages"]}
    assert n["sent"] == (1, 85) and board["spent_cents"] == 85
    r = client.post(u(world, f"/mail/batch/{b['id']}/mailed"), headers=h,
                    json={"cost_per_piece": "0.85"})
    assert r.status_code == 409  # the same pieces are never mailed twice
    assert client.get(u(world, "/mail/batch/nope.csv"), headers=h).status_code == 404


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_direct_mail_on_home(client, world, make_token, owner_db, where):
    setup(owner_db, world.tenant_a)
    owner_db.commit()
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-mail h4")
        page.select_option("#rehub192 .re-m-fmt", "postcard")
        page.fill("#rehub192 .re-m-name", "Steady")
        page.fill("#rehub192 .re-m-co", "Steady Ventures")
        page.click("#rehub192 .re-m-go")
        page.wait_for_selector("#rehub192 .re-mb[data-status=draft]")
        assert "2 waiting for your yes" in page.inner_text("#rehub192 .re-mb h5")
        page.locator("#rehub192 .re-mail").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
