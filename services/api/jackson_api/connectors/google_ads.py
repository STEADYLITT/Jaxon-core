"""Google Ads: Search campaigns, drafted paused; spend only under an approved Launch (ADR-264).

Google Ads API v26 over REST (developers.google.com/google-ads/api, read 2026-12-31):
- POST https://www.googleapis.com/oauth2/v3/token {grant_type: refresh_token, client_id,
  client_secret, refresh_token} -> {access_token}
- headers: Authorization: Bearer, developer-token, login-customer-id (only when a manager
  account makes the call)
- POST /v26/customers/{id}/googleAds:mutate {mutateOperations: [{campaignBudgetOperation:
  {create: {...}}}, ...]}: all of it happens or none of it does. New things point at each
  other with negative ids.
- POST /v26/customers/{id}/googleAds:search {query}

Rules:
- Campaign, ad group and ad are created PAUSED. Turning them on is one call, all or nothing.
- Every campaign targets named countries in the same call. The EU political-ads declaration
  is only required without that (or when it targets the EU), so Jackson never declares
  anything in Steady's name: countries inside the EU are refused here.
- Google may spend up to twice the daily budget on a busy day, so limits count it twice
  (DAY_FACTOR in jarvis_launch.py).
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from ..worker_errors import NonRetryableError

API = "https://googleads.googleapis.com/v26"
TOKEN = "https://www.googleapis.com/oauth2/v3/token"
OBJECTIVES = ("SEARCH",)
# Google's geo target constants for whole countries (2000 + the ISO number). None in the EU.
LOCATIONS = {"US": 2840, "CA": 2124, "GB": 2826, "AU": 2036}
NEEDED = ("GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CLIENT_ID", "GOOGLE_ADS_CLIENT_SECRET",
          "GOOGLE_ADS_REFRESH_TOKEN", "GOOGLE_ADS_CUSTOMER_ID")


def configured() -> bool:
    return all(os.environ.get(n) for n in NEEDED)


def _digits(v: str) -> str:
    return "".join(ch for ch in v if ch.isdigit())


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=30)


def _check(r: httpx.Response, what: str) -> dict:
    if r.status_code == 429 or r.status_code >= 500:
        r.raise_for_status()
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400:
        err = body.get("error")
        if isinstance(err, dict):
            told = [e.get("message") for d in err.get("details") or []
                    for e in d.get("errors") or [] if e.get("message")]
            err = "; ".join(told) or err.get("message")
        raise NonRetryableError(f"Google Ads refused the {what}: {str(err or r.status_code)[:300]}")
    return body


def _texts(rows, least: int, most: int, length: int, what: str) -> list[dict]:
    out = [str(t).strip() for t in rows or [] if str(t).strip()]
    if not least <= len(out) <= most:
        raise NonRetryableError(f"a Google search ad needs {least} to {most} {what}")
    long = next((t for t in out if len(t) > length), None)
    if long:
        raise NonRetryableError(f"'{long[:40]}' is over Google's {length} characters for {what}")
    return [{"text": t} for t in out]


class GoogleAds:
    platform = "google"

    def __init__(self, client: httpx.Client | None = None, env=os.environ):
        self._env = env
        self.cid = _digits(env["GOOGLE_ADS_CUSTOMER_ID"])
        self._client = client or _new_client()
        self._h: dict | None = None

    def _headers(self) -> dict:
        if self._h is None:
            e = self._env
            b = _check(self._client.post(TOKEN, data={
                "grant_type": "refresh_token", "client_id": e["GOOGLE_ADS_CLIENT_ID"],
                "client_secret": e["GOOGLE_ADS_CLIENT_SECRET"],
                "refresh_token": e["GOOGLE_ADS_REFRESH_TOKEN"]}), "sign-in")
            self._h = {"Authorization": f"Bearer {b['access_token']}",
                       "developer-token": e["GOOGLE_ADS_DEVELOPER_TOKEN"]}
            manager = _digits(e.get("GOOGLE_ADS_LOGIN_CUSTOMER_ID") or "")
            if manager:
                self._h["login-customer-id"] = manager
        return self._h

    def _name(self, kind: str, rid) -> str:
        return f"customers/{self.cid}/{kind}/{rid}"

    def _mutate(self, ops: list[dict], what: str) -> list[str]:
        h = self._headers()
        b = _check(self._client.post(f"{API}/customers/{self.cid}/googleAds:mutate", headers=h,
                                     json={"mutateOperations": ops}), what)
        return [str(next(iter(x.values()), {}).get("resourceName") or "")
                for x in b.get("mutateOperationResponses") or []]

    def _search(self, query: str, what: str) -> list[dict]:
        h = self._headers()
        return _check(self._client.post(f"{API}/customers/{self.cid}/googleAds:search",
                                        headers=h, json={"query": query}), what
                      ).get("results") or []

    def account(self) -> dict:
        rows = self._search("SELECT customer.descriptive_name, customer.currency_code, "
                            "customer.time_zone, customer.status FROM customer LIMIT 1",
                            "account lookup")
        c = rows[0]["customer"] if rows else {}
        return {"account": c.get("descriptiveName"), "status": c.get("status"),
                "currency": c.get("currencyCode"), "time_zone": c.get("timeZone")}

    def draft(self, name: str, objective: str, daily_budget_cents: int, countries: list[str],
              special: list[str]) -> dict:
        if objective not in OBJECTIVES:
            raise NonRetryableError(f"Google objective must be one of {OBJECTIVES}")
        if not countries or any(c not in LOCATIONS for c in countries):
            raise NonRetryableError(f"Google targeting takes {sorted(LOCATIONS)} for now")
        budget, camp, group = (self._name(k, -i) for i, k in enumerate(
            ("campaignBudgets", "campaigns", "adGroups"), 1))
        ops = [
            {"campaignBudgetOperation": {"create": {
                "resourceName": budget, "name": f"{name[:200]} - budget",
                "amountMicros": str(int(daily_budget_cents) * 10_000),
                "deliveryMethod": "STANDARD", "explicitlyShared": False}}},
            {"campaignOperation": {"create": {
                "resourceName": camp, "name": name[:200], "status": "PAUSED",
                "campaignBudget": budget, "advertisingChannelType": "SEARCH",
                "targetSpend": {}, "networkSettings": {
                    "targetGoogleSearch": True, "targetSearchNetwork": False,
                    "targetContentNetwork": False, "targetPartnerSearchNetwork": False},
                "geoTargetTypeSetting": {"positiveGeoTargetType": "PRESENCE"}}}},
            *({"campaignCriterionOperation": {"create": {
                "campaign": camp, "location": {
                    "geoTargetConstant": f"geoTargetConstants/{LOCATIONS[c]}"}}}}
              for c in countries),
            {"adGroupOperation": {"create": {
                "resourceName": group, "name": f"{name[:200]} - group", "campaign": camp,
                "status": "PAUSED", "type": "SEARCH_STANDARD"}}},
        ]
        made = self._mutate(ops, "campaign")
        ids = {n.split("/")[2]: n.rsplit("/", 1)[1] for n in made if n.count("/") == 3}
        if not ids.get("campaigns") or not ids.get("adGroups"):
            raise NonRetryableError("Google Ads returned no campaign id")
        return {"campaign_id": ids["campaigns"], "adset_id": ids["adGroups"], "status": "PAUSED"}

    def add_ad(self, name: str, adset_id: str, c: dict) -> dict:
        """One responsive search ad and its keywords (phrase match), still paused."""
        heads = _texts(c.get("headlines"), 3, 15, 30, "headlines")
        descs = _texts(c.get("descriptions"), 2, 4, 90, "descriptions")
        words = _texts(c.get("keywords"), 1, 50, 80, "keywords")
        group = self._name("adGroups", adset_id)
        made = self._mutate([
            {"adGroupAdOperation": {"create": {"adGroup": group, "status": "PAUSED", "ad": {
                "finalUrls": [c["link"]],
                "responsiveSearchAd": {"headlines": heads, "descriptions": descs}}}}},
            *({"adGroupCriterionOperation": {"create": {
                "adGroup": group, "status": "ENABLED",
                "keyword": {"text": w["text"], "matchType": "PHRASE"}}}} for w in words)], "ad")
        ad = next((n.rsplit("~", 1)[1] for n in made if "/adGroupAds/" in n), None)
        if not ad:
            raise NonRetryableError("Google Ads returned no ad id")
        return {"creative_id": ad, "ad_id": ad}

    def insights(self, campaign_id: str) -> dict:
        rows = self._search("SELECT metrics.cost_micros, metrics.impressions, metrics.clicks, "
                            "metrics.conversions FROM campaign WHERE campaign.id = "
                            f"{int(campaign_id)}", "report")
        m = (rows[0].get("metrics") if rows else None) or {}
        clicks = int(m.get("clicks") or 0)
        return {"spend_cents": -(-int(m.get("costMicros") or 0) // 10_000),
                "impressions": int(m.get("impressions") or 0), "clicks": clicks,
                "results": clicks, "conversions": float(m.get("conversions") or 0),
                "result_name": "clicks"}

    def set_end_time(self, campaign_id: str, ends_at: datetime) -> None:
        """Make Google stop the campaign by itself when the Launch window ends. Google reads
        the time in the ad account's own time zone."""
        zone = self.account().get("time_zone") or "UTC"
        self._mutate([{"campaignOperation": {"updateMask": "end_date_time", "update": {
            "resourceName": self._name("campaigns", campaign_id),
            "endDateTime": f"{ends_at.astimezone(ZoneInfo(zone)):%Y-%m-%d %H:%M:%S}"}}}],
            "end time")

    def set_status(self, ids: list[str], on: bool) -> None:
        """ids = [campaign, ad group, (ad)]. On turns on all three; off needs only the
        campaign, but pauses all of them."""
        s = "ENABLED" if on else "PAUSED"
        ops = [{"campaignOperation": {"updateMask": "status", "update": {
            "resourceName": self._name("campaigns", ids[0]), "status": s}}}]
        if len(ids) > 1:
            ops.append({"adGroupOperation": {"updateMask": "status", "update": {
                "resourceName": self._name("adGroups", ids[1]), "status": s}}})
        if len(ids) > 2:
            ops.append({"adGroupAdOperation": {"updateMask": "status", "update": {
                "resourceName": self._name("adGroupAds", f"{ids[1]}~{ids[2]}"), "status": s}}})
        self._mutate(ops, "status change")
