"""ADR-177: the Steady Ventures portfolio page of four Base44 demos.

Steady fills in four slots: a name, a link and one line on what the demo shows. Every card
on the page is labelled DEMO and says it is not a client project. Jackson never invents a
demo, a client or a result: empty slots stay marked placeholders, and text that reads as a
result (percentages, dollar amounts, "revenue", "testimonial", "our client" and so on) is
refused. The page is a noindex download, not published anywhere.
"""

import json
import re
from html import escape
from urllib.parse import urlparse

from sqlalchemy import func, select

from .models import Business, MemoryRecord

SLOTS = 4
KEY = "portfolio:demo:"
BUSINESS = "Steady Ventures"
DEMO_LINE = ("A demo Steady built on Base44 to show what's possible. Not a client project; "
             "no results are claimed.")
_CLAIMS = re.compile(r"%|\$|\b(revenue|roi|profits?|increased|grew|doubled|tripled|"
                     r"leads generated|testimonials?|guaranteed?|our client|for client)\b",
                     re.I)


class Refused(ValueError):
    pass


def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def check(name: str, url: str, what: str) -> dict:
    name, url, what = (" ".join((x or "").split()) for x in (name, url, what))
    if not name or len(name) > 80:
        raise Refused("name: 1 to 80 characters")
    if len(what) > 200:
        raise Refused("what it shows: at most 200 characters")
    u = urlparse(url)
    if u.scheme != "https" or not u.netloc or len(url) > 300:
        raise Refused("link: a full https:// address")
    for field, text in (("name", name), ("what it shows", what)):
        m = _CLAIMS.search(text)
        if m:
            raise Refused(f"{field}: \"{m.group(0)}\" reads as a client or a result. A demo "
                          "says what it does, not what it earned")
    return {"name": name, "url": url, "what": what}


def slots(db, tenant_id) -> list[dict]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()
    got = {}
    for r in rows:  # the newest active row per slot wins
        got[r.key.removeprefix(KEY)] = json.loads(r.content)
    return [{"slot": n, "filled": str(n) in got, **(got.get(str(n)) or
             {"name": "", "url": "", "what": ""})} for n in range(1, SLOTS + 1)]


def save(db, tenant_id, user_id, slot: int, name: str, url: str, what: str) -> list[dict]:
    if not 1 <= slot <= SLOTS:
        raise KeyError(slot)
    clean = check(name, url, what)
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{KEY}{slot}",
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    b = _biz(db, tenant_id)
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=b.id if b else None,
                        kind="project_state", epistemic="fact", key=f"{KEY}{slot}",
                        content=json.dumps(clean), impact="low", source_type="owner",
                        created_by_user=user_id))
    db.flush()
    return slots(db, tenant_id)


def clear(db, tenant_id, slot: int) -> list[dict]:
    if not 1 <= slot <= SLOTS:
        raise KeyError(slot)
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{KEY}{slot}",
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    db.flush()
    return slots(db, tenant_id)


def page_html(items: list[dict], booking_link: str | None = None) -> str:
    link = booking_link or "#booking-link-placeholder"
    cards = []
    for s in items:
        if s["filled"]:
            body = (f"<h2>{escape(s['name'])}</h2>"
                    + (f"<p>{escape(s['what'])}</p>" if s["what"] else "")
                    + f"<p><a href=\"{escape(s['url'])}\" rel=\"nofollow noopener\">"
                      "Open the demo</a></p>")
        else:
            body = (f"<h2>[DEMO {s['slot']}: name and link from Steady]</h2>"
                    "<p>[One line on what it shows]</p>")
        cards.append(f"<section class=d><span class=tag>DEMO</span>{body}"
                     f"<p class=n>{escape(DEMO_LINE)}</p></section>")
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta name=robots content="noindex,nofollow"><title>Steady Ventures: demos</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;margin:0;color:#14171c;background:#fafbfc}}
main{{max-width:760px;margin:auto;padding:24px 16px}}h1{{font-size:2rem;line-height:1.2}}
.d{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;padding:14px 16px;margin:12px 0}}
.d h2{{margin:.3rem 0}}.tag{{display:inline-block;background:#14171c;color:#fff;font-size:.75rem;
font-weight:700;letter-spacing:.08em;padding:2px 8px;border-radius:6px}}
.n{{color:#5b6573;font-size:.85rem}}a{{color:#0b5cff}}a.b{{display:inline-block;background:#0b5cff;
color:#fff;padding:12px 18px;border-radius:10px;text-decoration:none;font-weight:600}}
.draft{{background:#fff3cd;padding:8px 12px;border-radius:8px;font-size:.9rem}}</style></head>
<body><main><p class=draft>DRAFT preview, not published.</p>
<h1>Demos: what Steady Ventures can build</h1>
<p>These are demos, built to show what's possible for a local business. They are not client
projects, and no results are claimed.</p>
{''.join(cards)}
<p><a class=b href="{escape(link)}">Book a free 15-minute consult</a></p>
</main></body></html>"""
