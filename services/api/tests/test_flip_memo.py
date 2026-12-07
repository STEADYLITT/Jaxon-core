"""ADR-187: the one-page investor memo per deal. Her numbers and return %, risks and
what-ifs from the same estimates; no promised returns; a download and an email draft in
Preview that Jackson never sends."""

import re
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_flip_analyzer import DEAL

from jackson_api.models import ContentItem
from jackson_api.preview import rules

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "187-flip-memo"
PROMISES = re.compile(r"guarantee|risk[- ]free|will (earn|make|return)|sure thing|"
                      r"can't lose|cannot lose|no risk|safe investment", re.I)


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def deal(client, world, h, **kw):
    return client.post(u(world, "/deals"), headers=h, json={**DEAL, **kw}).json()


def test_memo_has_the_numbers_and_no_promises(client, world, make_token):
    h = auth(make_token, world.alice)
    d = deal(client, world, h)
    r = client.get(u(world, f"/deals/{d['id']}/memo.md"), headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    m = r.text
    for s in ("# Deal memo: 123 Market St, Harrisburg, PA 17101", "$140,000", "$250,000",
              "**Your projected return** | **10.2%** ($19,500)", "20.4%", "$191,000",
              "Terms: 50% of the profit", "Roof, kitchen, two baths", "About 6 months",
              "above the 70% rule max", "If ARV comes in 10% lower: projected profit "
              "$16,000; investor return 4.2%.", "- [ ] Yes, go ahead", "- [ ] No, pass",
              "not a promise of any return", "you could lose money", "our estimate",
              "**Projected return: 10.2%** ($19,500, projected, over about 6 months)",
              "## Repayment", "first your $191,000 back, then your 50% share of the profit "
              "(projected $19,500)", "## Personal guarantee",
              "**[LAWYER-APPROVED GUARANTEE WORDING]**", "Jackson does not write that"):
        assert s in m, s
    # the only "guarantee" is the marked placeholder for the lawyer's wording
    assert not PROMISES.search(m.replace("[LAWYER-APPROVED GUARANTEE WORDING]", "")
                               .replace("## Personal guarantee", "")
                               .replace("personal guarantee goes here", ""))
    assert all(x["ok"] for x in rules(m, False, "email", []))
    i = deal(client, world, h, investor_terms="interest", investor_rate_pct=12,
             investor_points_pct=2, rehab_scope="")
    m = client.get(u(world, f"/deals/{i['id']}/memo.md"), headers=h).text
    assert "12% a year interest plus 2 point(s)" in m and "Your interest and points" in m
    assert "[Scope from Akeem / contractor]" in m
    assert "plus the interest and points" in m and "paid monthly or at the sale" in m
    own = deal(client, world, h, repayment="Repaid in full within 30 days of the sale.")
    m = client.get(u(world, f"/deals/{own['id']}/memo.md"), headers=h).text
    assert "Repaid in full within 30 days of the sale." in m and "Confirm the order" not in m


def test_memo_to_preview_is_an_email_draft_never_sent(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    d = deal(client, world, h)
    r = client.post(u(world, f"/deals/{d['id']}/memo"), headers=h, json={}).json()
    assert r["added"] is True and "never sends" in r["message"]
    assert client.post(u(world, f"/deals/{d['id']}/memo"), headers=h,
                       json={}).json()["added"] is False
    pv = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()
    assert any(i["title"].startswith("Deal memo: 123 Market St") for i in pv["items"])
    no = client.post(f"/tenants/{world.tenant_a}/content/{r['content_id']}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    # new numbers: a new memo version; the old one leaves Preview
    client.put(u(world, f"/deals/{d['id']}"), headers=h, json={**DEAL, "offer_price": 120000})
    r2 = client.post(u(world, f"/deals/{d['id']}/memo"), headers=h, json={}).json()
    assert r2["added"] is True and r2["content_id"] != r["content_id"]
    owner_db.expire_all()
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.kind == "memo")).all()
    assert sorted(c.status for c in rows) == ["in_review", "rejected"]
    assert client.post(u(world, f"/deals/{d['id']}/memo"),
                       headers=auth(make_token, world.carol), json={}).status_code == 403
    assert client.get(u(world, "/deals/nope/memo.md"), headers=h).status_code == 404


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_memo_buttons_on_the_card(client, world, make_token, where):
    deal(client, world, auth(make_token, world.alice))
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-memo-pv")
        page.click("#flip186 .fl-memo-pv")
        page.wait_for_selector("text=The memo waits in Preview.")
        with page.expect_download() as dl:
            page.click("#flip186 .fl-memo-dl")
        assert "Your projected return" in Path(dl.value.path()).read_text()
        page.locator("#flip186 .fl-deal").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors
