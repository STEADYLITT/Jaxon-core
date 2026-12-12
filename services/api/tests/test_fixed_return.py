"""ADR-213: fixed-return funding and the protected return gate.

She funds F into escrow (the price line + the Jackson sourcing service fee, two lines). At
purchase closing the fee is released from escrow; at the sale closing she is paid
F x (1 + r) whatever the sale price. A deal whose worst case can't cover her payout plus a
cushion is BLOCKED: no memo, no portal, no yes, and nothing in the UI overrides it."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip, waterfall

TOKEN = "t" * 40
H = {"Authorization": f"Bearer {TOKEN}"}
SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "213-fixed-return"
# Steady's example: buy $150,000 (purchase 100k + rehab 40k + buffer 10k) + $5,000 fee
EXAMPLE = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
           "rehab": 40_000, "investor_terms": "flat",
           "wf": {"fee": 5_000, "return_pct": 15, "buffer": 10_000}}
# passes at the base case, fails at the worst case
EDGE = {**EXAMPLE, "address": "9 Edge Ave, York, PA", "arv": 200_000,
        "wf": {"fee": 10_000, "return_pct": 15}}
LONE = re.compile(r"(?<!purchase )(?<!sale )\bclosing\b", re.I)


def u(world, p, t=None):
    return f"/tenants/{t or world.tenant_a}/app/flip{p}"


@pytest.fixture
def live(monkeypatch, world):
    monkeypatch.setenv("INVESTOR_PORTAL_TOKEN", TOKEN)
    monkeypatch.setenv("INVESTOR_PORTAL_TENANT_ID", str(world.tenant_a))


def _deal(client, world, h, body=EXAMPLE, **kw):
    r = client.post(u(world, "/deals"), headers=h, json={**body, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_the_155k_example_and_its_worst_case():
    w = waterfall.compute(waterfall.clean({
        "purchase": 100_000, "rehab": 40_000, "sale_price": 240_000, "buffer": 10_000,
        "fee": 5_000, "return_pct": 15}))
    assert w["funds_required"] == 155_000 and w["fee"]["amount"] == 5_000
    assert w["price_line"] == 150_000  # two lines: 150,000 + 5,000 = 155,000
    assert w["investor_payout"] == 178_250 and w["return"]["usd"] == 23_250
    g = w["gate"]
    # worst case: 240k less 15% = 204,000; selling 6% + 1,500 = 13,740; rehab 20% over
    # = 8,000, all inside the 10k buffer; 90 days of holding = 0 (none entered)
    assert g["worst_sale_price"] == 204_000 and g["worst_selling"] == 13_740
    assert g["worst_overrun"] == 8_000 and g["overrun_from_buffer"] == 8_000
    assert g["worst_overrun_unfunded"] == 0 and g["worst_net"] == 190_260
    assert g["cushion_needed"] == 7_750  # 5% of F
    assert g["passed"] and g["status"] == "PROTECTED" and g["cushion"] == 12_010
    assert g["words"] == ("PROTECTED: covers her payout of $178,250 in the worst case with "
                          "$12,010 of cushion (needs $7,750).")
    assert g["max_fee_words"] == "The largest fee that still passes: $8,550."
    assert g["inputs_used"]["haircut_pct"] == 15 and g["inputs_used"]["days"] == 90
    assert w["team_margin"] == 240_000 - 15_900 - 178_250  # sale net - F(1 + r)


def test_passes_the_base_case_but_fails_the_worst_case_is_blocked(client, world, make_token,
                                                                    live):
    w = waterfall.compute(waterfall.clean({"purchase": 100_000, "rehab": 40_000,
                                           "sale_price": 200_000, "fee": 10_000,
                                           "return_pct": 15}))
    g = w["gate"]
    assert g["base_covers"] and w["team_margin"] > 0  # fine on the base case...
    assert not g["passed"] and g["status"] == "BLOCKED"  # ...not in the worst case
    assert g["words"].startswith("BLOCKED: the worst case falls $") and g["short"] > 0
    h = auth(make_token, world.alice)
    d = _deal(client, world, h, EDGE)
    did = d["id"]
    assert d["analysis"]["flags"][0].startswith("Funding: BLOCKED")
    # no investor memo, no portal, no yes; the team memo still explains why
    assert client.get(u(world, f"/deals/{did}/memo.md"), headers=h).status_code == 409
    assert client.post(u(world, f"/deals/{did}/memo"), headers=h, json={}).status_code == 409
    r = client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": True})
    assert r.status_code == 422 and "BLOCKED" in r.text
    r = client.put(u(world, f"/deals/{did}/stage"), headers=h, json={"decision": "yes"})
    assert r.status_code == 422 and "BLOCKED" in r.text
    tm = client.get(u(world, f"/deals/{did}/team-memo.md"), headers=h).text
    assert "Protected return gate: BLOCKED" in tm and "No fee passes" in tm
    # the only way forward is changing inputs: a lower price passes
    r = client.put(u(world, f"/deals/{did}"), headers=h, json={**EDGE, "offer_price": 75_000})
    assert r.json()["analysis"]["waterfall"]["gate"]["passed"]
    assert client.put(u(world, f"/deals/{did}/portal"), headers=h,
                      json={"share": True}).status_code == 200
    assert [x["id"] for x in client.get("/portal/v1/deals", headers=H).json()["deals"]] == [did]
    # back to BLOCKED: she no longer sees it, and her yes is refused
    client.put(u(world, f"/deals/{did}"), headers=h, json=EDGE)
    assert client.get("/portal/v1/deals", headers=H).json()["deals"] == []
    assert client.post(f"/portal/v1/deals/{did}/decision", headers=H,
                       json={"decision": "yes"}).status_code == 404
    st = client.get(u(world, "/portal"), headers=h).json()
    assert st["blocked"][0]["id"] == did and st["blocked"][0]["why"].startswith("BLOCKED")


def test_max_fee_is_the_edge_and_the_gate_is_not_per_deal(client, world, make_token):
    base = {"purchase": 100_000, "rehab": 40_000, "sale_price": 240_000, "buffer": 10_000,
            "return_pct": 15}
    mx = waterfall.compute(waterfall.clean({**base, "fee": 5_000}))["gate"]["max_fee"]
    assert waterfall.compute(waterfall.clean({**base, "fee": mx}))["gate"]["passed"]
    assert not waterfall.compute(waterfall.clean({**base, "fee": mx + 50}))["gate"]["passed"]
    h = auth(make_token, world.alice)
    # a deal can't loosen the gate: gate keys typed on a deal are ignored
    d = _deal(client, world, h, EDGE, wf={**EDGE["wf"], "gate_haircut_pct": 0})
    assert not d["analysis"]["waterfall"]["gate"]["passed"]
    # Steady's own defaults can change it (an editable default, logged on the deal)
    r = client.put(u(world, "/waterfall/settings"), headers=h,
                   json={"gate_haircut_pct": 2, "gate_overrun_pct": 0})
    assert r.status_code == 200 and r.json()["effective"]["gate_haircut_pct"] == 2
    d = _deal(client, world, h, EDGE)
    g = d["analysis"]["waterfall"]["gate"]
    assert g["passed"] and g["inputs_used"]["haircut_pct"] == 2
    assert client.put(u(world, "/waterfall/settings"), headers=h,
                      json={"gate_haircut_pct": 120}).status_code == 422


def test_investor_views_never_show_arv_comps_or_team_profit(client, world, make_token, live):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h, notes="Comps: 3 sold at 240k")["id"]
    md = client.get(u(world, f"/deals/{did}/memo.md"), headers=h).text
    for s in ("| Purchase, rehab and buffer | $150,000 |",
              "| Jackson sourcing service fee | $5,000 |", "$150,000 + $5,000 = $155,000",
              "**Funds you provide** | **$155,000**", "15% = $23,250",
              "**Amount returned to you** | **$178,250**", "Expected return date",
              "| Status | Found |", "Earned and paid at purchase closing",
              "Refund policy if the purchase never closes",
              "a mortgage on the property, recorded in her favor"):
        assert s in md, s
    client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": True})
    her = client.get(f"/portal/v1/deals/{did}", headers=H).text
    for text in (md, her):
        low = text.lower()
        for word in ("240,000", "240000", "arv", "comps", "sale_price", "204,000",
                     "team profit", "team_profit", "margin", "breakeven", "$190,260"):
            assert word not in low, word
        assert not LONE.search(text), LONE.search(text)
    agreement = client.get(u(world, f"/deals/{did}/agreement.md"), headers=h).text
    assert not LONE.search(agreement), LONE.search(agreement)
    assert "$150,000 + $5,000 = $155,000" in agreement and "$178,250" in agreement
    tm = client.get(u(world, f"/deals/{did}/team-memo.md"), headers=h).text
    assert "Comps: 3 sold at 240k" in tm and "ARV (our estimate) | $240,000" in tm
    assert "PROTECTED: covers her payout of $178,250" in tm
    carol = auth(make_token, world.carol)
    assert client.get(u(world, f"/deals/{did}/team-memo.md"), headers=carol).status_code == 403


def test_fee_terms_refund_no_deal_fee_and_security(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)["id"]
    m = client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "fee": {"earned_when": "approval", "refund_policy": "partial", "refund_pct": 50,
                "no_deal_fee": 750}, "security": "unsecured"}).json()
    assert m["refund_policy"].startswith("Refund policy if the purchase never closes: the fee "
                                         "is 50% refunded")
    assert "A $750 fee is charged if no deal closes" in m["refund_policy"]
    md = client.get(u(world, f"/deals/{did}/agreement.md"), headers=h).text
    assert "50% refunded" in md and "less the $750 fee charged if no deal" in md
    assert "an unsecured promissory note" in md
    memo = client.get(u(world, f"/deals/{did}/memo.md"), headers=h).text
    assert "50% refunded" in memo and "$750 fee" in memo
    for bad in ({"fee": {"refund_policy": "sometimes"}}, {"security": "handshake"},
                {"fee": {"earned_when": "closing"}}, {"docs_done": ["nope"]}):
        assert client.put(u(world, f"/deals/{did}/money"), headers=h,
                          json=bad).status_code == 422, bad
    docs = client.put(u(world, f"/deals/{did}/money"), headers=h,
                      json={"docs_done": ["escrow_instructions"]}).json()["documents"]
    esc = next(x for x in docs if x["key"] == "escrow_instructions")
    assert esc["done"] and "release of the Jackson sourcing service fee at purchase " \
        "closing" in esc["item"]


def test_escrow_events_need_an_owner_or_admin_and_show_her_the_fee_release(
        client, world, make_token, live):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)["id"]
    client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": True})
    day = (datetime.now(UTC).date() - timedelta(days=3)).isoformat()
    for kind, amt in (("escrow_funds_confirmed", 155_000),
                      ("fee_released_at_purchase_closing", 5_000)):
        lg = client.post(u(world, f"/deals/{did}/ledger"), headers=h, json={
            "date": day, "kind": kind, "amount": amt}).json()
    assert [e["status"] for e in lg["entries"]] == ["pending", "pending"]
    assert lg["balance"] == 0 and len(lg["pending"]) == 2  # nothing counts yet
    her = client.get(f"/portal/v1/deals/{did}", headers=H).json()
    assert her["fee_release"]["date"] is None
    carol = auth(make_token, world.carol)
    eid = lg["entries"][1]["id"]
    assert client.post(u(world, f"/deals/{did}/ledger/{eid}/confirm"),
                       headers=carol).status_code == 403
    for e in lg["entries"]:
        lg = client.post(u(world, f"/deals/{did}/ledger/{e['id']}/confirm"), headers=h).json()
    assert lg["balance"] == 150_000 and lg["pending"] == []
    assert client.post(u(world, f"/deals/{did}/ledger/{eid}/confirm"),
                       headers=h).status_code == 422  # once
    her = client.get(f"/portal/v1/deals/{did}", headers=H).json()
    assert her["fee_release"] == {"line": "Jackson sourcing service fee released at purchase "
                                          "closing", "amount": 5_000, "date": day}
    back = (date.fromisoformat(day) + timedelta(days=60)).isoformat()
    assert her["projected"]["expected_return_date"] == back


def test_capital_call_she_approves_in_the_portal(client, world, make_token, live):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)["id"]
    client.put(u(world, f"/deals/{did}/portal"), headers=h, json={"share": True})
    carol = auth(make_token, world.carol)
    assert client.post(u(world, f"/deals/{did}/capital-calls"), headers=carol,
                       json={"amount": 2_000, "reason": "Roof"}).status_code == 403
    assert client.post(u(world, f"/deals/{did}/capital-calls"), headers=h,
                       json={"amount": 2_000}).status_code == 422  # a reason, always
    r = client.post(u(world, f"/deals/{did}/capital-calls"), headers=h,
                    json={"amount": 60_000, "reason": "Foundation"})
    assert r.status_code == 422 and "BLOCKED" in r.text  # it would break the gate
    r = client.post(u(world, f"/deals/{did}/capital-calls"), headers=h,
                    json={"amount": 2_000, "reason": "Roof flashing"})
    assert r.status_code == 201
    cid = r.json()["capital_calls"][0]["id"]
    # nothing is added until she approves
    d = client.get(u(world, f"/deals/{did}"), headers=h).json()
    assert d["analysis"]["waterfall"]["funds_required"] == 155_000
    her = client.get(f"/portal/v1/deals/{did}", headers=H).json()
    assert her["capital_calls"][0]["status"] == "requested"
    assert client.post(f"/portal/v1/deals/{did}/capital-calls/{cid}", headers=H,
                       json={"decision": "maybe"}).status_code == 409
    her = client.post(f"/portal/v1/deals/{did}/capital-calls/{cid}", headers=H,
                      json={"decision": "approve"}).json()
    assert her["capital_calls"][0]["status"] == "approved"
    # approved funds join F and earn the same r
    assert her["projected"]["funds_you_provide"] == 157_000
    assert her["projected"]["amount_returned"] == round(157_000 * 1.15)
    assert client.post(f"/portal/v1/deals/{did}/capital-calls/{cid}", headers=H,
                       json={"decision": "approve"}).status_code == 409  # once


def test_payout_and_rollover_keep_principal_and_return_apart(client, world, make_token,
                                                            live):
    h = auth(make_token, world.alice)
    a = _deal(client, world, h)["id"]
    b = _deal(client, world, h, address="14 Market St, York, PA")["id"]
    client.put(u(world, f"/deals/{a}/portal"), headers=h, json={"share": True})
    today = datetime.now(UTC).date().isoformat()
    assert client.post(u(world, f"/deals/{a}/ledger"), headers=h, json={
        "date": today, "kind": "investor_payout"}).status_code == 422
    assert client.post(u(world, f"/deals/{a}/ledger"), headers=h, json={
        "date": today, "kind": "rolled_into_deal", "principal": 1, "into_deal": a
    }).status_code == 422
    client.post(u(world, f"/deals/{a}/ledger"), headers=h, json={
        "date": today, "kind": "investor_payout", "principal": 55_000, "return": 23_250})
    lg = client.post(u(world, f"/deals/{a}/ledger"), headers=h, json={
        "date": today, "kind": "rolled_into_deal", "principal": 100_000, "return": 0,
        "into_deal": b}).json()
    assert lg["to_investor"] == {"principal": 155_000, "return": 23_250,
                                 "paid_out": 78_250, "rolled": 100_000}
    roll = lg["entries"][-1]
    assert roll["into_deal"] == b and roll["amount"] == 100_000
    other = client.get(u(world, f"/deals/{b}/money"), headers=h).json()["ledger"]
    e = other["entries"][0]
    assert e["kind"] == "rolled_from_deal" and e["from_deal"] == a and e["principal"] == 100_000
    her = client.get(f"/portal/v1/deals/{a}", headers=H).json()
    assert [(p["kind"], p["principal"], p["return"]) for p in her["payouts"]] == [
        ("investor_payout", 55_000, 23_250), ("rolled_into_deal", 100_000, 0)]
    csv = client.get(u(world, f"/deals/{a}/ledger.csv"), headers=h).text
    assert "principal,return" in csv.splitlines()[0]


def test_refi_payoff_is_f_times_one_plus_r_prorated(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)["id"]
    r = client.put(u(world, f"/deals/{did}/money"), headers=h,
                   json={"refi": {"days": 90}}).json()["refi"]
    assert r["payoff"] == 155_000 + round(23_250 * 90 / 60)
    assert r["payoff_why"].startswith("F x (1 + r)") and "past the planned 60" in \
        r["payoff_why"]


def test_every_source_gets_the_same_fee_and_gate(client, world, make_token):
    h = auth(make_token, world.alice)
    seen = []
    for src in ("jackson", "akeem", "manual", "other"):
        d = _deal(client, world, h, deal_source=src, address=f"{len(seen) + 1} {src} St, York")
        assert d["inputs"]["deal_source"] == src
        seen.append((d["analysis"]["waterfall"]["fee"]["amount"],
                     d["analysis"]["waterfall"]["gate"]["status"]))
    assert set(seen) == {(5_000, "PROTECTED")}
    assert client.post(u(world, "/deals"), headers=h,
                       json={**EXAMPLE, "deal_source": "craigslist"}).status_code == 422
    d = _deal(client, world, h, address="20 Default St, York")
    assert d["inputs"]["deal_source"] == "jackson"


def test_intake_shows_and_logs_the_gate(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    o = client.post(f"/tenants/{world.tenant_a}/app/re/intake/manual", headers=h, json={
        "address": "5 Gate St, Lancaster, PA", "asking_price": 90_000, "arv": 240_000,
        "rehab": 40_000, "deal_source": "akeem"})
    assert o.status_code == 201, o.text
    o = o.json()
    assert o["gate"]["status"] == "PROTECTED" and o["deal"]["inputs"]["deal_source"] == "akeem"
    from sqlalchemy import text

    row = owner_db.execute(text(
        "select data from audit_events where action = 're.manual_deal' "
        "order by created_at desc limit 1")).scalar()
    det = row if isinstance(row, dict) else json.loads(row)
    assert det["gate_status"] == "PROTECTED" and det["gate_inputs"]["haircut_pct"] == 15
    report = client.get(f"/tenants/{world.tenant_a}/app/re/intake/{o['property']['id']}"
                        "/report.md", headers=h).text
    assert "PROTECTED: covers her payout" in report and "largest fee that still passes" in report


def test_flip_blocked_helper():
    d = flip.clean(EDGE)
    out = {"inputs": d, "analysis": flip.analyze(d)}
    assert flip.blocked(out).startswith("BLOCKED")
    ok = flip.clean(EXAMPLE)
    assert flip.blocked({"inputs": ok, "analysis": flip.analyze(ok)}) is None


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_gate_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    ok = _deal(client, world, h)["id"]
    bad = _deal(client, world, h, EDGE)["id"]
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector(f"#flip186 [data-deal='{bad}'] .fl-gate-badge.block")
        okc, badc = f"#flip186 [data-deal='{ok}']", f"#flip186 [data-deal='{bad}']"
        assert page.inner_text(f"{okc} .fl-gate-badge") == "PROTECTED"
        # BLOCKED: no Present button, no investor memo; only the team memo
        assert page.locator(f"{badc} .fl-share").count() == 0
        assert page.locator(f"{badc} .fl-memo-dl").count() == 0
        assert page.locator(f"{badc} .fl-team-memo").count() == 1
        assert page.inner_text(f"{okc} .fl-share") == "Present to investor (portal)"
        page.click(f"{badc} .fl-open")
        page.wait_for_selector("#flip186 .fl-gate.block")
        assert "BLOCKED" in page.inner_text("#flip186 .fl-gate.block .fl-gate-words")
        assert "No fee passes" in page.inner_text("#flip186 .fl-gate.block .fl-gate-max")
        page.click(f"{okc} .fl-money-open")
        page.wait_for_selector("#flip186 .fl-money .fl-docs")
        assert "escrow instructions" in page.inner_text("#flip186 .fl-docs").lower()
        page.fill("#flip186 .fl-call-amount", "2000")
        page.fill("#flip186 .fl-call-reason", "Roof flashing")
        page.click("#flip186 .fl-call-add")
        page.wait_for_selector("#flip186 .fl-calls >> text=requested")
        page.select_option("#flip186 .fl-l-kind", "fee_released_at_purchase_closing")
        page.fill("#flip186 .fl-l-amount", "5000")
        page.click("#flip186 .fl-l-add")
        page.wait_for_selector("#flip186 .fl-l-confirm")
        page.click("#flip186 .fl-l-confirm")
        page.wait_for_selector("#flip186 .fl-ledger >> text=-$5,000")
        page.locator("#flip186 .fl-l-confirm").wait_for(state="detached")
        page.locator("#flip186 .fl-gate.block").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors
