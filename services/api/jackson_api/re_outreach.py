"""ADR-194: seller outreach drafts: letters, texts and call scripts per lead type.

Everything is a draft in Preview. Jackson never calls, texts, mails or posts. Legal wording
(Act 52 disclosure, opt-out, TCPA consent) is an editable [BRACKET] flagged "have a lawyer
verify", never Jackson's own legal promise.

The contact rules from skip tracing (ADR-193) are honored:
- a text draft for a person needs written consent and a fresh DNC check;
- a call script for a person needs a fresh DNC check;
- a letter needs a mailing address.
Generic templates (no person) can always be read and copied.

Rule Zero: the only names and addresses filled in are the lead's address and a contact
Steady or Akeem recorded from a public record. No claims: no "highest price", "guaranteed",
"stop foreclosure", "save your home" or fixed closing speeds.
"""

import json

from sqlalchemy import select

from . import flip, re_hub, re_skip
from .models import ContentItem

TAG = "ADR-194"
LAWYER = "[HAVE A LAWYER VERIFY]"
ACT52 = (f"[LICENSE / ACT 52 DISCLOSURE: we are not your agent; Akeem holds a PA real "
         f"estate license; if we assign or market our agreement for a fee, the Act 52 "
         f"disclosures are given before you sign {LAWYER}]")
# ADR-211: Jackson is the wholesaler. Every seller-facing draft says we contract with the
# right to assign.
ASSIGN = ("[RIGHT-TO-ASSIGN: our purchase agreement lets us close ourselves or assign the "
          "agreement to another buyer, who may pay us a fee; you are told this in writing "
          f"before you sign {LAWYER}]")
OPT_OUT = f"[OPT-OUT: how to stop hearing from us, e.g. call or write and we stop {LAWYER}]"
TEXT_STOP = f"Reply STOP to opt out. [TCPA wording {LAWYER}]"
SIGN = "[YOUR NAME], [COMPANY NAME], [PHONE]"
COUNSEL = ("If you are behind on your mortgage, a HUD-approved housing counselor can help "
           "for free; HUD lists them at hud.gov.")
NO_CLAIMS = ("highest price", "top dollar", "guarantee", "stop foreclosure", "stop the "
             "foreclosure", "save your home", "close in 7 days", "any condition, any price",
             "no fees ever", "best offer")

TYPES = {  # lead type -> (label, the reason line, extra paragraph)
    "foreclosure": ("Foreclosure / pre-foreclosure",
                    "I saw a public court filing about {address}.",
                    "Selling before a sale date is one option; there are others, and "
                    "it's worth talking to a housing counselor or lawyer first. " + COUNSEL),
    "sheriff": ("Sheriff sale",
                "{address} is listed for a sheriff sale on the county's public list.",
                "If you would rather sell before the sale date, we'd be glad to talk. "
                + COUNSEL),
    "tax": ("Tax-delinquent",
            "{address} appears on the county's public tax claim list.",
            "Some owners sell, some set up a payment plan with the Tax Claim Bureau; "
            "either is fine with us."),
    "probate": ("Probate / estate",
                "I saw the public estate notice that includes {address}. I'm sorry for "
                "your loss.",
                "If the estate decides to sell the house, we buy as-is, so no one has to "
                "clean it out or fix it first. There is no rush; reach us whenever it "
                "suits you."),
    "code": ("Code violations",
             "{address} has open items on the city's public code records.",
             "We buy houses that need repairs, so the work would be ours, not yours."),
    "absentee": ("Absentee owner",
                 "I'm writing about {address}, which public records show you own.",
                 "If managing it from a distance has become a chore, we'd be glad to talk."),
    "d4d": ("Driving for dollars",
            "I drove past {address} and wanted to reach the owner.",
            "If you have thought about selling, we'd be glad to talk."),
    "mls": ("Listed property (through the listing agent only)",
            "", ""),
    "general": ("Any owner", "I'm writing about {address}.",
                "If you have thought about selling, we'd be glad to talk."),
}


def _fill(text: str, address: str, name: str | None) -> str:
    return text.replace("{address}", address).replace("{name}", name or "Property Owner")


def letter(kind: str, address: str, name: str | None = None) -> str:
    _, why, more = TYPES.get(kind, TYPES["general"])
    if kind == "mls":
        return ("MLS-listed: contact the listing agent only, through Akeem as a licensee. "
                "No letter to the owner of a listed property.")
    body = (f"Dear {{name}},\n\n{why} My name is [YOUR NAME] and I buy houses in "
            "[COUNTY] County. We sign a purchase agreement with the right to assign it: we "
            "either close ourselves or assign the agreement to another buyer.\n\n"
            f"{more}\n\n"
            "If you'd like, we can look at the house and make a written cash offer. A cash "
            "offer for a house that needs work is usually less than a fixed-up house would "
            "list for, and listing with an agent may get you more. You are free to say no, "
            "and there's no cost to talk.\n\n"
            f"Call or text [PHONE], or write to [MAILING ADDRESS].\n\n{SIGN}\n\n{ACT52}\n"
            f"{ASSIGN}\n{OPT_OUT}\nEqual Housing Opportunity.")
    return _fill(body, address, name)


def text_msg(kind: str, address: str, name: str | None = None) -> str:
    if kind == "mls":
        return "MLS-listed: no texts to the owner. Akeem contacts the listing agent."
    first = (name or "").split()[0].title() if name else "there"
    soft = "I'm sorry for your loss. " if kind == "probate" else ""
    return (f"Hi {first}, this is [YOUR NAME] with [COMPANY NAME]. {soft}Would you consider "
            f"an as-is cash offer on {address}? We contract with the right to assign. No "
            f"pressure either way. {TEXT_STOP}")


def call_script(kind: str, address: str, name: str | None = None) -> str:
    if kind == "mls":
        return "MLS-listed: Akeem calls the listing agent, never the owner."
    why = TYPES.get(kind, TYPES["general"])[1]
    who = name or "the owner"
    return "\n".join([
        f"Before you dial: the number was checked against the National and PA Do-Not-Call "
        f"lists in the last 31 days. Dial by hand, 8 a.m. to 9 p.m. {LAWYER}",
        f"1. \"Hi, is this {who}? This is [YOUR NAME] with [COMPANY NAME]. I'm calling about "
        f"{address}. Is now an OK time for two minutes?\" (If no: ask when, or thank them "
        "and stop.)",
        f"2. Why you're calling: \"{_fill(why, address, name)}\"",
        "3. Ask, then listen: \"Have you thought about what you'd like to do with the "
        "house?\" \"What condition is it in?\" \"Is there a timeline that matters to you?\"",
        "4. Be straight: \"We buy as-is under a purchase agreement with the right to assign "
        "it: we close ourselves or assign it to another buyer, who may pay us a fee. A cash "
        "offer is usually less than "
        "a fixed-up house would list for; listing may get you more. You're free to say no.\"",
        "5. If they want an offer: set a time to see the house. If not: thank them. If they "
        "ask you to stop: \"Understood, I'll take you off our list,\" and mark it now.",
        f"6. Say it if it's true: {ACT52}",
        f"7. Before any agreement is signed: {ASSIGN}",
        "Never: promise a price or a closing date, or say you can end a foreclosure.",
    ])


CHANNELS = {"letter": letter, "text": text_msg, "call": call_script}


def check(text: str) -> list[str]:
    low = text.lower()
    return [w for w in NO_CLAIMS if w in low]


def templates() -> dict:
    """Every lead type x channel, with placeholders, for reading and copying."""
    out = []
    for k, (label, _, _) in TYPES.items():
        out.append({"type": k, "label": label,
                    "letter": letter(k, "[PROPERTY ADDRESS]"),
                    "text": text_msg(k, "[PROPERTY ADDRESS]"),
                    "call": call_script(k, "[PROPERTY ADDRESS]")})
    return {"templates": out, "placeholders": [ACT52, ASSIGN, OPT_OUT, TEXT_STOP],
            "lawyer": LAWYER,
            "rules": ["Drafts only: Jackson never calls, texts, mails or posts.",
                      "Texts only to people with written consent and a DNC check in the "
                      "last 31 days; calls only after that DNC check; letters to an address "
                      "of record.",
                      "MLS-listed homes: only through the listing agent.",
                      f"Every [BRACKET] is yours to fill; legal wording is {LAWYER}."]}


def _kind(lead: dict) -> str:
    order = ("probate", "foreclosure", "sheriff", "tax", "code", "absentee", "d4d", "mls")
    src = set(lead.get("sources") or [])
    return next((k for k in order if k in src), "general")


def draft(db, tenant_id, lead_id: str, channel: str, contact_id: str | None = None,
          touch: int | None = None) -> dict:
    """Put one draft in Preview for a hub lead (and a traced contact, if given). `touch`
    (ADR-235) numbers a follow-up so the second letter isn't taken for the first."""
    if channel not in CHANNELS:
        raise flip.Refused("channel: letter, text or call")
    lead = next((re_hub._lead(r) for r in re_hub._rows(db, tenant_id)
                 if r.key == f"{re_hub.LEAD_KEY}{lead_id}"), None)
    if lead is None:
        raise KeyError(lead_id)
    kind = _kind(lead)
    name = None
    to = None
    if contact_id:
        t = next((json.loads(r.content) for r in re_skip._rows(db, tenant_id)
                  if r.key == f"{re_skip.TRACE_KEY}{lead_id}"), None)
        c = next((x for x in (t or {}).get("contacts", []) if x["id"] == contact_id), None)
        if c is None:
            raise KeyError(contact_id)
        ok = re_skip.contactable(c)
        if channel == "text" and not ok["text"]:
            raise flip.Refused("no text draft for this person: it needs written consent and "
                               "a Do-Not-Call check in the last 31 days")
        if channel == "call" and not ok["call"]:
            raise flip.Refused("no call script for this person: check the Do-Not-Call lists "
                               "first (every 31 days)")
        if channel == "letter" and not ok["mail"]:
            raise flip.Refused("no letter: record a mailing address from a public record first")
        name = c["name"]
        to = {"letter": c.get("mail"), "text": c.get("phone"), "call": c.get("phone")}[channel]
    elif channel in ("text", "call"):
        raise flip.Refused("texts and call scripts are drafted for a traced contact only "
                           "(Trace owner, then add the contact with DNC and consent)")
    body = CHANNELS[channel](kind, lead["address"], name)
    bad = check(body)
    if bad:  # a template bug, never shipped
        raise flip.Refused(f"draft has a claim we don't make: {bad}")
    title = (f"Seller {channel} ({TYPES[kind][0]}): {lead['address']}"
             f"{f' to {name}' if name else ''}{f', touch {touch}' if touch else ''} "
             f"({TAG})")[:300]
    have = db.scalar(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title == title,
        ContentItem.status.in_(("draft", "in_review", "approved"))))
    if have is not None:
        return {"added": False, "title": title, "body": have.body}
    db.add(ContentItem(
        tenant_id=tenant_id, business_id=None, channel="email", kind=f"seller_{channel}",
        title=title, body=body + (f"\n\nTo: {to}" if to else ""), hashtags=[], assets=[],
        status="in_review",
        review={"passed": True, "template": True,
                "note": f"A {channel} draft for you to use yourself after your yes. Fill "
                        f"every [BRACKET]; legal wording is {LAWYER}. Jackson never sends, "
                        "calls or mails."}))
    db.flush()
    return {"added": True, "title": title, "body": body}
