"""ADR-224: one area per login. A `realestate` member works the real estate pipeline and sees
nothing else in the workspace: not the other businesses, not the investor's money, not
spending, settings or anything that contacts people. Allow-list, so a new route is closed to
this role until it is added here on purpose.

Checked in deps.tenant_membership, the one place every /tenants/{id}/... route goes through.
"""

from __future__ import annotations

import re

RE_ROLE = "realestate"
AREAS = {RE_ROLE: "Real estate"}

_T = r"^/tenants/[0-9a-fA-F-]{36}"
_ID = r"[0-9a-fA-F-]{36}"

# (methods, path after /tenants/{id}) a real estate login may use
_RE_ALLOW: list[tuple[frozenset[str], re.Pattern]] = [(frozenset(m), re.compile(_T + p + "$"))
                                                      for m, p in [
    # the real estate desk (ADR-224): best deals, any address checked
    (("GET",), r"/app/re/desk"),
    (("POST",), r"/app/re/desk/check"),
    # the lead hub, the sale lists, the pipeline and property records: read and work them
    (("GET",), r"/app/re/(hub|finder|pipeline|brief|guides|market|market/sources|wholesale"
               r"|intake|outcomes|skip|outreach)"),
    (("POST",), r"/app/re/(hub/import|hub/research|finder/run|pipeline/run|pipeline/outcome"
                r"|intake|intake/manual|wholesale/calc|outreach/draft)"),
    (("POST",), r"/app/re/hub/leads/" + _ID + r"/record"),
    (("PUT",), r"/app/re/hub/leads/" + _ID),
    (("POST",), r"/app/re/wholesale/deal/" + _ID),
    (("GET",), r"/app/re/intake/" + _ID + r"(/report\.md|/files/[A-Za-z0-9._-]{1,120})?"),
    (("PUT",), r"/app/re/intake/" + _ID),
    (("POST",), r"/app/re/intake/" + _ID + r"/(files|scope|deal)"),
    (("DELETE",), r"/app/re/intake/" + _ID + r"/files/[A-Za-z0-9._-]{1,120}"),
    # the Deal Desk numbers (no investor money, waterfall, ledger or portal)
    (("POST",), r"/app/flip/(analyze|research)"),
    (("GET",), r"/app/flip/(deals|board|buybox|sources)"),
    (("POST",), r"/app/flip/deals"),
    (("GET",), r"/app/flip/deals/" + _ID + r"(/memo\.md|/wholesale)?"),
    (("PUT",), r"/app/flip/deals/" + _ID + r"(/stage)?"),
    (("POST",), r"/app/flip/deals/" + _ID + r"/memo"),
]]


def allowed(role: str, method: str, path: str) -> bool:
    """True if this role may make this call. Roles without an area are not limited here."""
    if role != RE_ROLE:
        return True
    m = method.upper()
    if m == "HEAD":
        m = "GET"
    return any(m in ms and rx.match(path) for ms, rx in _RE_ALLOW)


def area_of(role: str) -> str | None:
    return AREAS.get(role)
