"""ADR-176: the scope-and-proposal template for Steady Ventures custom builds.

A Markdown draft Steady downloads, fills in and sends himself. Jackson never fills the
price: every amount stays [PRICE] until Steady writes it. The client and project names can
be filled from what Steady types. Nothing here is sent, signed or charged, and it is not
legal advice: the signed agreement is reviewed separately.
"""

import re
from datetime import date

PRICE = "[PRICE]"
CLIENT = "[CLIENT]"
PROJECT = "[PROJECT]"
_CLEAN = re.compile(r"[\r\n\t\[\]<>`|#*_]")


def clean(text: str | None, fallback: str) -> str:
    """A name typed by Steady, one plain line (no Markdown or placeholder brackets)."""
    t = _CLEAN.sub(" ", (text or "")).strip()
    t = " ".join(t.split())[:120]
    return t or fallback


SECTIONS = [
    ("1. What you told us", [
        "[In the client's own words: the job that takes too long or goes wrong today.]",
        "[Who does it now, how often, and what happens when it's missed.]",
    ]),
    ("2. What we'll build (in scope)", [
        "- [ ] [Feature 1: what the user can do, in one line]",
        "- [ ] [Feature 2]",
        "- [ ] [Feature 3]",
        "- [ ] Set-up on your accounts (domain, calendar, phone number) where needed",
        "- [ ] A short how-to (one page) and a screen-recorded walkthrough",
    ]),
    ("3. Not included (out of scope)", [
        "- [Anything we talked about that isn't in section 2, named plainly]",
        "- Paid tools, ads, phone or text costs: you pay those directly, at their prices",
        "- New features after you approve the build: they are a change request (section 7)",
    ]),
    ("4. How we'll know it's done", [
        "- You test each line of section 2 on your own phone and computer.",
        "- [Number] rounds of fixes are included before you approve the build.",
        "- It's done when you say each line in section 2 works.",
    ]),
    ("5. Timeline", [
        "| Step | What happens | Date |", "|---|---|---|",
        "| Kick-off | We confirm this scope and get access | [DATE] |",
        "| First look | You click through a working version | [DATE] |",
        "| Fixes | We fix what you found | [DATE] |",
        "| Live | It's switched on for your customers | [DATE] |",
        "",
        "Dates move if access or answers arrive late; we tell you the new date the same day.",
    ]),
    ("6. Price", [
        f"- Build, one-off: **{PRICE}**",
        f"- To start: {PRICE}, paid when you sign. The rest: {PRICE}, when you approve "
        "the build.",
        f"- Monthly, if you want us to keep it running and make small changes: {PRICE} a "
        "month. Cancel any time with [notice period] notice.",
        "- Third-party costs (section 3) are not included and are billed to you directly.",
    ]),
    ("7. Changes", [
        "- Anything new is written down and priced before any work on it starts.",
        "- Nothing extra is billed without your written yes.",
    ]),
    ("8. What we need from you", [
        "- [Logins or access: domain, calendar, phone number, existing site]",
        "- [Logo, photos, wording you want used]",
        "- One person who can answer questions within [number] working days",
    ]),
    ("9. Who owns what", [
        "- Your domain, accounts, customer data and content stay yours.",
        "- [Confirm with Steady: who owns the build and what happens if the monthly plan "
        "stops.]",
    ]),
    ("10. Next step", [
        "- Reply yes to this proposal and we send the agreement to sign.",
        "- [PAYMENT LINK: Steady adds it. Jackson never charges anyone.]",
    ]),
]


def proposal_md(client: str | None = None, project: str | None = None,
                today: date | None = None) -> str:
    c, p = clean(client, CLIENT), clean(project, PROJECT)
    d = (today or date.today()).isoformat()
    out = [f"# Scope and proposal: {p} for {c}", "",
           "> DRAFT for Steady to fill in and send himself. Every amount says [PRICE] "
           "until Steady writes it; nothing is sent, signed or charged by Jackson. This is "
           "not legal advice: have the agreement you sign reviewed.", "",
           f"Prepared by Steady, Steady Ventures · {d} · Valid for [number] days", ""]
    for title, lines in SECTIONS:
        out += [f"## {title}", "", *lines, ""]
    out += ["---", "", "Steady Ventures · [postal address] · [email] · [phone]", ""]
    return "\n".join(out)
