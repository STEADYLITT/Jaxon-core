"""ADR-224: real estate as its own area, with its own login.

The owner makes a one-time link and hands it over himself (Jackson never sends it). The person
signs in, joins, and sees only the real estate desk and the pipeline: every other route in the
workspace answers 403. The desk shows the best deals and checks any address in one step."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import areas, team

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "224-real-estate"
SHERIFF = "06/30/2027, 45 PINE RD, YORK PA 17401, $60,000\n"
T = "/tenants/00000000-0000-0000-0000-000000000001"
ID = "00000000-0000-0000-0000-0000000000aa"


def t(world, p):
    return f"/tenants/{world.tenant_a}{p}"


def invite(client, world, h, name="Dana Flip"):
    r = client.post(t(world, "/team/invites"), headers=h,
                    json={"name": name, "email": "dana@example.test", "area": "realestate"})
    assert r.status_code == 201, r.text
    return r.json()


def joined(client, world, make_token):
    """Steady makes a link; a new person signs in and uses it. Returns their headers."""
    owner = auth(make_token, world.alice)
    link = invite(client, world, owner)
    sub = f"user_dana_{uuid.uuid4().hex}"
    h = {"Authorization": f"Bearer {make_token(sub, email='dana@example.test')}"}
    assert client.get("/me", headers=h).status_code == 403  # not a member yet
    r = client.post("/join", headers=h, json={"join": link["join"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"tenant_id": str(world.tenant_a), "area": "realestate",
                        "area_label": "Real estate"}
    return h, link


def test_the_allow_list_is_real_estate_only():
    ok = [("GET", "/app/re/desk"), ("POST", "/app/re/desk/check"), ("GET", "/app/re/hub"),
          ("POST", "/app/re/hub/import"), ("PUT", f"/app/re/hub/leads/{ID}"),
          ("GET", f"/app/re/intake/{ID}/report.md"), ("POST", "/app/flip/research"),
          ("GET", f"/app/flip/deals/{ID}"), ("HEAD", "/app/re/desk")]
    no = [("GET", "/dashboard"), ("GET", "/app/simple"), ("POST", "/app/re/data/run"),
          ("GET", "/app/re/data"), ("GET", f"/app/flip/deals/{ID}/money"), ("GET", "/team"),
          ("POST", "/team/invites"), ("GET", "/app/re/desk/../../../dashboard"),
          ("DELETE", f"/app/re/hub/leads/{ID}"), ("GET", "/app/re/hubx"),
          ("GET", "/app/re/desk?x=1/../dashboard")]
    for m, p in ok:
        assert areas.allowed("realestate", m, T + p), (m, p)
    for m, p in no:
        assert not areas.allowed("realestate", m, T + p), (m, p)
    for role in ("owner", "admin", "member", "viewer"):  # other roles: not limited here
        assert areas.allowed(role, "GET", T + "/dashboard")


def test_a_real_estate_login_sees_real_estate_and_nothing_else(client, world, make_token):
    h, _ = joined(client, world, make_token)
    me = client.get("/me", headers=h).json()
    assert [(m["tenant_id"], m["role"]) for m in me["memberships"]] == [
        (str(world.tenant_a), "realestate")]
    assert me["display_name"] == "Dana Flip"
    assert client.get(t(world, "/app/re/desk"), headers=h).status_code == 200
    assert client.get(t(world, "/app/re/hub"), headers=h).status_code == 200
    r = client.post(t(world, "/app/re/hub/import"), headers=h,
                    json={"text": SHERIFF, "list_type": "sheriff", "county": "York"})
    assert r.status_code == 200, r.text  # works the pipeline: adds leads
    for method, path in [("GET", "/dashboard"), ("GET", "/app/simple"),
                         ("GET", "/app/re/data"), ("POST", "/app/re/data/run"),
                         ("GET", "/team"), ("POST", "/team/invites")]:
        r = client.request(method, t(world, path), headers=h, json={})
        assert r.status_code == 403, (method, path, r.status_code)
        assert "real estate only" in r.text.lower()
    # and never another workspace
    assert client.get(f"/tenants/{world.tenant_b}/app/re/desk", headers=h).status_code == 403


def test_the_link_works_once_and_the_owner_can_take_it_back(client, world, make_token):
    h, link = joined(client, world, make_token)
    other = {"Authorization": f"Bearer {make_token(f'user_eve_{uuid.uuid4().hex}')}"}
    r = client.post("/join", headers=other, json={"join": link["join"]})
    assert r.status_code == 409 and "already used" in r.text
    owner = auth(make_token, world.alice)
    tm = client.get(t(world, "/team"), headers=owner).json()
    dana = next(m for m in tm["members"] if m["name"] == "Dana Flip")
    assert dana["role"] == "realestate" and dana["area"] == "Real estate"
    assert tm["links"] == []
    # a second, unused link shows, and can be cancelled
    l2 = invite(client, world, owner, name="Sam")
    assert [x["name"] for x in client.get(t(world, "/team"), headers=owner).json()["links"]] \
        == ["Sam"]
    assert client.delete(t(world, f"/team/invites/{l2['id']}"), headers=owner).status_code == 204
    assert client.post("/join", headers=other, json={"join": l2["join"]}).status_code == 409
    # removing the login shuts the door
    assert client.delete(t(world, f"/team/members/{dana['id']}"),
                         headers=owner).status_code == 204
    assert client.get(t(world, "/app/re/desk"), headers=h).status_code == 403
    # the owner's own login can't be removed here
    me = next(m for m in tm["members"] if m["role"] == "owner")
    assert client.delete(t(world, f"/team/members/{me['id']}"), headers=owner).status_code == 422


def test_only_the_owner_hands_out_logins(client, world, make_token):
    carol = auth(make_token, world.carol)
    assert client.get(t(world, "/team"), headers=carol).status_code == 403
    r = client.post(t(world, "/team/invites"), headers=carol,
                    json={"name": "X", "area": "realestate"})
    assert r.status_code == 403
    bob = auth(make_token, world.bob)  # another workspace's owner
    assert client.post(t(world, "/team/invites"), headers=bob,
                       json={"name": "X", "area": "realestate"}).status_code == 403
    owner = auth(make_token, world.alice)
    for bad in ({"name": "", "area": "realestate"}, {"name": "X", "area": "owner"},
                {"name": "X", "area": "admin"}):
        assert client.post(t(world, "/team/invites"), headers=owner, json=bad).status_code == 422


def test_links_expire_and_bad_links_say_so(client, world, make_token, monkeypatch):
    owner = auth(make_token, world.alice)
    link = invite(client, world, owner)
    later = datetime.now(UTC) + timedelta(days=team.DAYS, minutes=1)
    monkeypatch.setattr(team, "_now", lambda: later)
    h = {"Authorization": f"Bearer {make_token(f'user_x_{uuid.uuid4().hex}')}"}
    r = client.post("/join", headers=h, json={"join": link["join"]})
    assert r.status_code == 409 and "expired" in r.text
    for bad in ("", "nope", f"{world.tenant_a}.short", f"{uuid.uuid4()}.{'a' * 32}"):
        assert client.post("/join", headers=h, json={"join": bad}).status_code == 409
    assert client.post("/join", json={"join": link["join"]}).status_code == 401
    # someone already in the workspace can't use a link to change their own role
    monkeypatch.setattr(team, "_now", lambda: datetime.now(UTC))
    r = client.post("/join", headers=auth(make_token, world.carol), json={"join": link["join"]})
    assert r.status_code == 409 and "already have a login" in r.text


def test_desk_checks_any_address_with_profit(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(t(world, "/app/re/desk/check"), headers=h, json={
        "address": "12 Oak St, Carlisle, PA 17013", "asking_price": "120,000", "arv": 250000,
        "rehab": 50000, "sqft": 1400})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["asking"] == {"amount": 120000, "source": "you typed it"}
    assert d["arv"]["base"] == 250000 and d["arv"]["source"] == "you typed it"
    assert d["rehab"]["base"] == 50000
    assert d["max_offer"] == round(0.7 * 250000 - 50000)
    assert d["profit"]["base"] is not None and "profit" in d["headline"]
    assert d["missing"] == []
    assert "not an appraisal" in d["label"]


def test_desk_says_what_is_missing_outside_philadelphia(client, world, make_token):
    h = auth(make_token, world.alice)
    d = client.post(t(world, "/app/re/desk/check"), headers=h,
                    json={"address": "12 Oak St, Carlisle, PA 17013"}).json()
    assert d["profit"] is None and d["asking"] is None and d["arv"] is None
    assert any("asking price" in m for m in d["missing"])
    assert any("ARV" in m for m in d["missing"])
    assert "Not enough numbers" in d["headline"]
    assert client.post(t(world, "/app/re/desk/check"), headers=h,
                       json={"address": "x"}).status_code == 422


def test_desk_uses_the_lead_and_lists_the_best(client, world, make_token):
    h = auth(make_token, world.alice)
    client.post(t(world, "/app/re/hub/import"), headers=h,
                json={"text": SHERIFF, "list_type": "sheriff", "county": "York"})
    b = client.get(t(world, "/app/re/desk"), headers=h).json()
    assert [x["address"] for x in b["best"]] == ["45 PINE RD, YORK PA 17401"]
    assert b["counts"]["leads"] == 1 and "don't publish sale prices" in b["comps_source"]["note"]
    assert b["comps_source"]["free_counties"] == ["Philadelphia", "York", "Adams"]
    d = client.post(t(world, "/app/re/desk/check"), headers=h,
                    json={"address": "45 Pine Road, York, PA 17401", "arv": 180000,
                          "rehab": 40000}).json()
    assert d["lead"] and d["lead"]["address"] == "45 PINE RD, YORK PA 17401"
    assert d["asking"]["amount"] == 60000 and d["asking"]["source"] == "the lead list"
    assert d["profit"]["base"] is not None


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_a_real_estate_login_opens_on_the_desk_only(client, world, make_token, where):
    h, _ = joined(client, world, make_token)
    tok = h["Authorization"].split(" ", 1)[1]
    with console(client, world, tok, viewport=SIZES[where]) as (page, errors):
        page.wait_for_selector("#d44-check")
        assert page.evaluate("document.body.classList.contains('re-only')")
        assert not page.is_visible("#tabs") and not page.is_visible("#more223")
        assert not page.is_visible("#d44-team")  # only the owner hands out logins
        page.fill("#d44-addr", "12 Oak St, Carlisle, PA 17013")
        page.click(".d44-more summary")
        page.fill("#d44-ask", "120000")
        page.fill("#d44-arv", "250000")
        page.fill("#d44-rehab", "50000")
        page.click("#d44-go")
        page.wait_for_selector(".d44-head")
        assert "profit" in page.text_content(".d44-head")
        assert "Real estate" in page.text_content("#greeting")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"re-login-{where}.png"), full_page=True)
        assert errors == []


def test_the_owner_makes_a_login_link_on_the_desk(client, world, make_token):
    tok = make_token(world.alice)
    with console(client, world, tok, viewport=SIZES["phone"]) as (page, errors):
        page.evaluate("location.hash = '#re/team'")  # ADR-236: its own page
        page.wait_for_selector("#d44-team")
        page.fill("#d44-tname", "Dana Flip")
        page.click("#d44-team button[type=submit]")
        page.wait_for_selector("#d44-linkbox")
        url = page.input_value("#d44-linkbox")
        assert url.startswith("http://console.test/console#join=")
        assert f"{world.tenant_a}." in url
        page.wait_for_selector("#d44-people li")
        assert "link not used yet" in page.text_content("#d44-people")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / "owner-desk-phone.png"), full_page=True)
        assert errors == []
