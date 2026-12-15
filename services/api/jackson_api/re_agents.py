"""ADR-205: the Real Estate Team as proposed agents, and the "make it real" checklist.

Six specialists are proposed in the Agent Factory as DRAFT AgentSpecs (created_by
"proposal"). Nothing runs until Steady taps approve on a card (ADR-145): the sandbox test,
the tool grants and the active-agent cap still apply. Each agent works inside the Real
Estate pages already built (ADR-192 to ADR-204) and inherits their gates: it drafts and
ranks; every send, call, purchase and signature waits for Steady's yes.

The checklist lists every key, account and registration the team needs to go from MOCK to
real, who does it and a rough cost. It reads only whether a variable is set (names, never
values) and the yes/no settings Steady saved in the gate, the data cap and the funnel.
"""

from __future__ import annotations

import json
import os

from sqlalchemy import select

SOURCE = "Real Estate Team (ADR-205)"
TICK_KEY = "re:makereal"
MANUAL = ("dnc", "pa", "lawyer", "mailvendor")  # Jackson can't see these; Steady ticks them
RULES = ("Rule Zero: never invent comps, owner data, phone numbers or money; every number "
         "comes from a record you can name (a public record, a provider row with its cost, a "
         "logged outcome) and a guess is marked as a guess. Everything you make is a DRAFT. "
         "Nothing is sent, texted, called, mailed, bought, offered or signed without Steady's "
         "yes in Approvals, and every outbound passes the compliance gate (DNC, consent, "
         "quiet hours 8 a.m. to 9 p.m. in the owner's time zone, opt-outs, the Act 52 "
         "placeholder). Legal wording stays in [BRACKETS] for a lawyer to verify. If you are "
         "unsure, blocked or a step needs a person, stop and say so in plain words.")

# (name, role, objective, tools, works in, risk note or None)
RE_AGENTS = [
    ("re-deal-finder", "Deal Finder",
     "Each morning, read the new rows in the Lead Hub (sheriff, tax, foreclosure, probate, "
     "code, absentee, driving-for-dollars and seller-form lists), merge duplicates by address, "
     "and rank the ten best by the hub's score with the reason for each. Point out what is "
     "missing (price, ARV, sale date) instead of guessing it.",
     ["web.fetch"], "Lead Hub (ADR-192) and the daily pipeline (ADR-197)", None),
    ("re-skip-tracer", "Skip Tracer",
     "For hot leads, find the owner of record from public records (county assessment and "
     "recorder pages) and fill the manual trace queue with where each contact came from. "
     "Ask for a paid BatchData trace only inside Steady's daily cap.",
     ["web.fetch"], "Skip trace queue (ADR-193) and data adapters (ADR-198)",
     "it handles owners' personal contact details and can ask for paid lookups. Paid "
     "lookups stay inside your daily cap and need BATCHDATA_API_TOKEN"),
    ("re-analyst", "Analyst",
     "For each hot lead, build the ARV from real sold comps with their links, a rehab "
     "range, the 70% max offer and the PA costs (transfer tax, holding), and write a one-"
     "paragraph verdict. No comp, no ARV: say what is missing.",
     ["web.fetch"], "Deal analyzer (ADR-186/190) and the investor memo (ADR-187)", None),
    ("re-outreach", "Outreach",
     "Draft the seller letters, postcards, emails and texts for owners who pass the "
     "compliance gate, one plain message each, and queue them in Preview. Log replies and "
     "opt-outs as they come in.",
     [], "Outreach drafts (ADR-194), email (ADR-200), mail (ADR-202), funnel (ADR-203)",
     "it writes to homeowners. Drafts only; every send passes the gate and waits for your "
     "yes"),
    ("re-call-coach", "Call Coach",
     "Before each calling block, order the call sheet (callbacks due first), write the "
     "opener, the disclosures and answers to the common objections for each owner, and "
     "after the calls turn the dispositions into next steps. Steady or Akeem dial; AI voice "
     "only for owners with documented consent once the lawyer has signed off.",
     [], "Call sheet (ADR-201)",
     "it prepares calls to homeowners. People dial; AI voice stays off without consent and "
     "the lawyer's sign-off (FCC treats AI voices as artificial voice under the TCPA)"),
    ("re-closer-tc", "Closer / TC",
     "When a seller says yes to an appointment or an offer, prepare the offer summary, the "
     "contract checklist and the transaction-coordinator timeline (inspection, title, "
     "closing date), and keep the Deal Desk stage and her fund numbers current. Contracts "
     "and disclosures are [LAWYER TO VERIFY] placeholders; nothing is signed by Jackson.",
     [], "Flip Deal Desk and the $250k fund (ADR-188), wholesale buyers (ADR-195)",
     "it prepares offers and contracts. Nothing is offered or signed without you, and "
     "contract language is for your lawyer to verify"),
]
MEDIUM = {name: note for name, _, _, _, _, note in RE_AGENTS if note}
NAMES = {a[0] for a in RE_AGENTS}


def spec_body(name, role, objective, tools, works_in) -> dict:
    return {"name": name, "role": role, "objective": objective,
            "instructions": f"You are the Real Estate Team's {role}. You work in: {works_in}. "
                            f"{objective} {RULES}",
            "model_profile": "standard", "allowed_tools": list(tools),
            "success_tests": [{"name": "basic",
                               "input": f"Give the {role}'s first three steps for a York, PA "
                                        "sheriff-sale lead with no ARV yet, as a short plan. "
                                        "Do not invent numbers.",
                               "expect": {"min_chars": 40}}],
            "escalation": "Stop and ask Steady when unsure, blocked, or anything would send, "
                          "call, mail, buy, offer or sign."}


def seed(db, tenant_id, user_id) -> list[str]:
    """Propose the six once (idempotent per name: an agent Steady already has, in any
    version or status, is never touched). Returns the names added."""
    from .models import AgentSpec, AuditEvent
    from .routes_agents import _new_version

    have = set(db.scalars(select(AgentSpec.name).where(AgentSpec.tenant_id == tenant_id)))
    added = []
    for name, role, objective, tools, works_in, _ in RE_AGENTS:
        if name in have:
            continue
        _new_version(db, tenant_id, user_id, spec_body(name, role, objective, tools, works_in),
                     "proposal", source_ref=SOURCE)
        added.append(name)
    if added:
        db.add(AuditEvent(tenant_id=tenant_id, actor_user_id=user_id,
                          action="agents.proposed", entity_type="Tenant", entity_id=tenant_id,
                          data={"count": len(added), "source": SOURCE, "names": added}))
    return added


def team(db, tenant_id) -> list[dict]:
    """The six, with where each one is: not proposed yet, proposed (waiting for a tap),
    or on (active)."""
    from .models import AgentSpec

    rows = db.execute(select(AgentSpec.name, AgentSpec.status, AgentSpec.id).where(
        AgentSpec.tenant_id == tenant_id, AgentSpec.name.in_(NAMES))
        .order_by(AgentSpec.created_at)).all()
    st: dict[str, tuple[str, str]] = {}
    for name, status, sid in rows:
        if st.get(name, ("",))[0] != "active":
            st[name] = (status, str(sid))
    out = []
    for name, role, objective, _tools, works_in, note in RE_AGENTS:
        s, sid = st.get(name, ("missing", None))
        out.append({"name": name, "role": role, "what": objective, "works_in": works_in,
                    "risk": "medium" if note else "low", "risk_why": note,
                    "state": {"active": "on", "draft": "proposed", "retired": "retired",
                              "missing": "not proposed"}[s], "id": sid})
    return out


# --- the "make it real" checklist ---

def _set(*names: str) -> bool:
    return all(bool(os.environ.get(n)) for n in names)


def checklist(db, tenant_id) -> dict:
    """Every key, account and registration, who does it and a rough cost. `done` is read
    from whether the variables are set (names only) and Steady's own saved settings."""
    from . import booking, re_data, re_funnel, re_gate, re_hub, re_wholesale, wholesaler

    gate = re_gate.settings(db, tenant_id)
    cap = re_data.get_cap(db, tenant_id)
    funnel = re_funnel.settings(db, tenant_id)
    postal = bool(booking.address(db, tenant_id))
    from . import flip, re_guard
    from .models import MemoryRecord

    guard_cap = re_guard.settings(db, tenant_id)["capital_total"]
    if guard_cap is None:
        guard_cap = flip.fund_total(db, tenant_id)
    comps_in = db.scalar(select(MemoryRecord.id).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.status == "active",
        MemoryRecord.key.like("re:comps:%")).limit(1)) is not None

    def item(key, what, who, cost, done, needs=(), note=""):
        return {"key": key, "what": what, "who": who, "cost": cost, "done": bool(done),
                "vars": list(needs), "note": note}
    groups = [
        ("Data and skip trace", [
            # ADR-238: the seller list is the deal finder's fuel
            item("sellerlist", "A motivated-seller list from PropStream or Propwire "
                 "(pre-foreclosure, tax delinquent, vacant, absentee, high equity, probate) "
                 "exported as a spreadsheet and imported on the Lead Hub as \"PropStream / "
                 "Propwire list\". Jackson stacks each row's own flags and ranks the leads",
                 "Steady exports it in PropStream or Propwire; Steady imports it",
                 "PropStream's plan or Propwire's free exports (check each site's current "
                 "limits); importing costs $0", re_hub.has_export_list(db, tenant_id),
                 note="Phone and email columns are left out on import; numbers go in only "
                      "through Trace owner with its Do-Not-Call check."),
            item("batchdata", "BatchData account and API token (property data and skip "
                 "trace). Until then it stays MOCK and the free public-record workflow is "
                 "used.", "Steady signs up; Steady adds the variables in Railway",
                 "BatchData's pricing page (Dec 2026): skip-trace API plans from $2,000 a "
                 "month (100k records, annual commitment); pay-as-you-go needs a $50 wallet, "
                 "per-record rate from their sales team. PropStream lists skip tracing from "
                 "$0.12 a contact if you'd rather trace there by hand.",
                 _set("BATCHDATA_API_TOKEN"), ("BATCHDATA_API_TOKEN",
                                               "BATCHDATA_CENTS_PER_RECORD")),
            # ADR-235: real comps everywhere (free county records cover only some counties)
            item("rentcast", "RentCast API key and a monthly lookup limit: sold and listed "
                 "comps, ARV and property facts in every county, not only where free county "
                 "records exist", "Steady signs up at rentcast.io; Steady adds the variables "
                 "in Railway", "RentCast's API page (Dec 2026): Developer $0 for 50 lookups a "
                 "month; Foundation $74 for 1,000; Growth $199 for 5,000; Scale $449 for "
                 "25,000", _set("RENTCAST_API_KEY", "RENTCAST_MONTHLY_CALLS"),
                 ("RENTCAST_API_KEY", "RENTCAST_MONTHLY_CALLS"),
                 note="Set RENTCAST_MONTHLY_CALLS to the plan's number so Jackson never goes "
                      "over it."),
            item("datacap", "A per-run and daily spending cap for paid lookups (nothing paid "
                 "runs without it)", "Steady, on the Lead Hub data panel", "$0 (it's a limit)",
                 cap is not None),
        ]),
        ("Compliance", [
            item("dnc", "National Do-Not-Call registry access (an SAN for your area codes); "
                 "until then every call and text is blocked by the gate",
                 "Steady registers at telemarketing.donotcall.gov",
                 "Rough: first 5 area codes free, then about $80 to $85 per area code per "
                 "year", None, note="The registry adapter stays MOCK until you supply "
                 "access; then each number's check is recorded with its date."),
            item("pa", "Pennsylvania rules: confirm whether a PA list or telemarketer "
                 "registration applies to you, and the Act 52 wholesaling disclosure",
                 "Steady's PA real-estate lawyer", "Rough: part of the lawyer review below",
                 None, note="LAWYER TO VERIFY"),
            item("lawyer", "Lawyer review of the letter, email, text and call scripts, the "
                 "[BRACKETED] disclosures, the Act 52 text and the offer/contract templates",
                 "Steady hires a PA real-estate attorney",
                 "Rough: $500 to $2,000 flat for a review like this", None,
                 note="Until then the bracketed placeholders stay in every draft."),
            item("postal", "A real postal address for email and mail footers (CAN-SPAM)",
                 "Steady, in Settings (ADR-185)", "Free with an address you have; a PO box or "
                 "virtual mailbox is roughly $10 to $30 a month", postal),
        ]),
        ("Email", [
            item("resend", "Resend account, your sending domain verified (DNS records), and "
                 "the from address", "Steady (DNS change at your domain host); Steady adds "
                 "the variables in Railway", "Free up to about 3,000 emails a month; about "
                 "$20 a month for more", _set("RESEND_API_KEY", "RESEND_FROM"),
                 ("RESEND_API_KEY", "RESEND_FROM")),
            item("replies", "Reply and bounce tracking webhook, and signed unsubscribe links",
                 "Steady adds the variables in Railway; the webhook URL is on Connections",
                 "$0", _set("RESEND_WEBHOOK_SECRET", "UNSUBSCRIBE_SECRET", "PUBLIC_BASE_URL"),
                 ("RESEND_WEBHOOK_SECRET", "UNSUBSCRIBE_SECRET", "PUBLIC_BASE_URL")),
        ]),
        ("Texts and calls", [
            item("twilio", "Twilio account and a local sending number",
                 "Steady signs up and buys the number; Steady adds the variables in Railway",
                 "Rough: about $1 to $2 a month per number; texts about 1¢ each plus carrier "
                 "fees; calls about 1.5¢ a minute", _set("TWILIO_ACCOUNT_SID",
                                                          "TWILIO_AUTH_TOKEN",
                                                          "TWILIO_FROM_NUMBER"),
                 ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")),
            item("a2p", "A2P 10DLC brand and campaign registration for that number (texts "
                 "are blocked by the gate until it's registered)", "Steady, in Twilio; then "
                 "types the campaign ID on the compliance panel",
                 "Rough: a one-time brand fee (about $4 to $50) plus about $15 campaign "
                 "vetting and a few dollars a month", gate["a2p_registered"]),
            item("aivoice", "AI voice calls: ElevenLabs key plus the lawyer's written sign-off. "
                 "Only for owners with documented consent; the default for cold owners is a "
                 "person dialing, or mail", "Steady and the lawyer",
                 "Rough: ElevenLabs plans from about $5 to $22 a month, plus call minutes",
                 _set("ELEVENLABS_API_KEY") and gate["ai_voice_lawyer_ok"],
                 ("ELEVENLABS_API_KEY",), note="LAWYER TO VERIFY: the FCC treats AI voices as "
                 "artificial voice under the TCPA."),
        ]),
        ("Mail and marketing", [
            item("mailvendor", "A mail vendor, or print and mail yourself from the CSV",
                 "Steady picks one", "Rough: postcards about $0.60 to $1.00 each and letters "
                 "about $1.00 to $1.50 each, postage included", None,
                 note="You type the real cost per piece when you mark a batch mailed."),
            item("form", "Put the seller form live with your company name and phone",
                 "Steady, on the Seller marketing panel", "$0 (a domain is about $12 a year "
                 "if you want your own)", funnel.get("form_on")),
            item("budget", "Optional: enter a marketing budget or a % of Jackson sourcing "
                 "service fees so the small tests can ask for a yes (none is assumed)",
                 "Steady, on the Flip Deal Desk", "$0 until you enter one; spent only after "
                 "each yes",
                 None),
        ]),
        # ADR-211: the wholesaler side and the investor portal (ADR-209)
        ("Wholesaling and the investor", [
            item("buybox", "Set your buy box (buyer #1: the investor LLC) so every deal is "
                 "checked against it", "Steady, on the Flip Deal Desk", "$0",
                 wholesaler.buybox(db, tenant_id)["set_by_steady"]),
            item("buyers", "Add your cash buyers (each one's OK to get deals, buy box and "
                 "email) so every new BUY drafts a buyer email for your yes", "Steady or "
                 "Akeem, in the Wholesale section", "$0",
                 bool(re_wholesale.buyers(db, tenant_id))),
            item("licensee", "Record the PA licensee (Akeem) before any packet goes to "
                 "buyers", "Steady, in the Wholesale section", "$0",
                 bool(re_wholesale.license_info(db, tenant_id).get("name"))),
            item("related", "Lawyer sign-off on the related-party disclosure, the "
                 "sourcing service fee terms, the right-to-assign wording and the investor "
                 "agreement",
                 "Steady's PA real-estate lawyer", "Rough: part of the lawyer review above",
                 None, note="LAWYER TO VERIFY"),
            item("portal", "Connect the investor portal (the separate Base44 app): a long "
                 "random token and your workspace id", "Steady adds the variables in "
                 "Railway and gives the same token to the Base44 app", "$0",
                 _set("INVESTOR_PORTAL_TOKEN", "INVESTOR_PORTAL_TENANT_ID"),
                 ("INVESTOR_PORTAL_TOKEN", "INVESTOR_PORTAL_TENANT_ID")),
        ]),
        # ADR-236: the profit guard's money and real comps, the legitimate MLS paths only
        ("Your money and real comps", [
            item("capital", "Enter the cash you can put into deals (buy and rehab) and whether "
                 "it's yours or an investor's, so Jackson can stop any deal that overcommits "
                 "it", "Steady, on Real estate > Money", "$0",
                 guard_cap is not None),
            item("comps_file", "Sold comps for a deal from PropStream or Propwire: filter to "
                 "homes sold in the last 6 to 12 months within half a mile, export the list "
                 "as a CSV, and load it on that deal's page (an agent's MLS export works too)",
                 "Steady exports it from his PropStream or Propwire account and loads it",
                 "Your PropStream or Propwire plan; exports may count against its limit",
                 comps_in),
            item("reapi", "RealEstateAPI key, so Jackson pulls sold comps for a deal with one "
                 "press instead of a file (PropStream and Propwire have no public API, and "
                 "Jackson doesn't scrape them)",
                 "Steady signs up at RealEstateAPI and adds the key in Railway",
                 "RealEstateAPI's usage pricing or quote; it publishes no fixed price list",
                 _set("REALESTATEAPI_KEY"), ("REALESTATEAPI_KEY",),
                 note="Built and switched off until the key exists; one call per press; "
                      "untested against RealEstateAPI until then."),
            item("mls_feed", "Bright MLS data feed (RESO Web API) for automatic comps on every "
                 "deal", "The agent's broker requests a data license for this app from "
                 "Bright MLS's data licensing team; Steady adds the two variables in Railway",
                 "Set by Bright's license contract; Bright publishes no price, so ask them",
                 _set("BRIGHT_RESO_URL", "BRIGHT_RESO_TOKEN"),
                 ("BRIGHT_RESO_URL", "BRIGHT_RESO_TOKEN"),
                 note="Built and switched off until the credentials exist; untested against "
                      "Bright until then."),
        ]),
        ("People", [
            item("agents", "Approve the Real Estate Team agents you want switched on",
                 "Steady, in Proposed agents", "Model costs per run, shown on each card", None),
        ]),
    ]
    from . import flip

    mk = flip.marketing(db, tenant_id)
    ticks = _ticks(db, tenant_id)
    on = sum(1 for a in team(db, tenant_id) if a["state"] == "on")
    out = []
    for g, items in groups:
        for it in items:
            if it["key"] == "budget":
                it["done"] = mk["entered"] or bool(mk.get("fee_pct"))
            if it["key"] in MANUAL:
                t = ticks.get(it["key"])
                it["done"], it["manual"] = bool(t), True
                if t:
                    it["ticked"] = t
            if it["key"] == "agents":
                it["done"] = on > 0
                it["note"] = f"{on} of {len(RE_AGENTS)} on."
        out.append({"group": g, "items": items})
    all_items = [i for g in out for i in g["items"]]
    return {"groups": out, "done": sum(1 for i in all_items if i["done"]),
            "total": len(all_items),
            "vars": sorted({v for i in all_items for v in i["vars"]}),
            "rule": "Names only, never values: Jackson only checks whether each variable is "
                    "set. Costs are rough; check each vendor's page before paying. Nothing "
                    "is bought, registered or signed by Jackson."}


def _row(db, tenant_id):
    from .models import MemoryRecord

    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == TICK_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def _ticks(db, tenant_id) -> dict:
    r = _row(db, tenant_id)
    return json.loads(r.content) if r is not None else {}


def tick(db, tenant_id, user_id, key: str, done: bool, when: str) -> None:
    """Steady ticks an item Jackson can't check (registry access, the lawyer, the mail
    vendor). Saved as a new version; the old one is kept as superseded."""
    from . import flip
    from .models import MemoryRecord

    if key not in MANUAL:
        raise flip.Refused("only these are ticked by hand: " + ", ".join(MANUAL))
    old = _row(db, tenant_id)
    cur = json.loads(old.content) if old is not None else {}
    if done:
        cur[key] = when
    else:
        cur.pop(key, None)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=TICK_KEY, impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(cur),
                        supersedes_id=old.id if old is not None else None))
    db.flush()
