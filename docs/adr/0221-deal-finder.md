# ADR-221: the Deal Finder, and what's ready for the investor portal

## Context
Steady asked for Jackson to find the real estate deals itself and to connect them to the
investor portal.

Where it stood (Dec 11, 2026):
- Leads came in only by paste or CSV in the Lead Hub (ADR-192). The daily run (ADR-197) did
  the free steps on leads that were already there. ADR-214 said no county site is read.
- The investor portal API (ADR-209, ADR-213) is built, MOCK until `INVESTOR_PORTAL_TOKEN`
  and `INVESTOR_PORTAL_TENANT_ID` are set. The portal itself is a separate Base44 app.
- A lead had no one-tap way into its property record (ADR-206), the step where comps, ARV
  and rehab get worked and the deal goes to the Deal Desk. Nothing showed which Deal Desk
  deals could be presented to the investor next.

Three of the six target counties publish the sheriff sale list on the same software
(CountySuite Sheriff by Teleosoft), checked by hand on Dec 11, 2026:

| County | Sale list | Read by Jackson |
|---|---|---|
| Dauphin | https://sheriffportal.dauphinc.org/SaleListing/ | yes |
| Cumberland | https://sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/ | yes |
| Franklin | https://sheriffportal.franklincountypa.gov/Sheriff.SaleListing/ | yes |
| York | poster pages and an online auction site | no, paste-only |
| Lancaster | a county page | no, paste-only |
| Perry | no online list | no, paste-only |

No terms of use or robots file was found on the three pages; the footer carries only the
vendor's copyright line.

## Decision
This reverses the ADR-214 line "no county site is read" for one source: the sheriff's
public sale list in the three counties above. Nothing else is read automatically.

**The finder (`jackson_api/re_finder.py`):**
- It reads the sale list page, which names every sale date. Then it reads the list for the
  next two upcoming dates (`SALES_AHEAD`). That's at most three requests per county.
- It keeps only what the page prints:
  - the case number, plaintiff and defendant as printed, and the address;
  - the UPI parcel number, the municipality and the judgment amount;
  - the status and the handbill link.
  The defendant goes in the lead's owner field "as the list printed it", like a pasted list.
- Active and postponed sales become Lead Hub leads (list type sheriff). A postponed sale
  takes the later date the page prints beside it. The judgment is not a price and is never
  used as one.
- Cancelled, stayed and sold rows are counted, not added. If one is already a lead, the run
  names it so Steady can dismiss it. The finder never changes a lead's status by itself.
- A second read merges by address; it never duplicates.
- A county that doesn't answer is reported in words ("the county site answered 500", "didn't
  answer"). Nothing is guessed. The other counties still run.
- It runs on the **Find deals now** button. With **Find automatically once a day** on (off by
  default), the daily pipeline run reads first and records a `found` step. The run is
  recorded once a day (`re:find:<date>`).
- Global Stop stops it. It runs in the API process (it writes leads), with a plain user agent
  that says what it is.

**Lead to property record:** `POST /app/re/hub/leads/{id}/record` opens the lead's property
record (ADR-206, source lead_hub). It carries over the numbers the lead has and a note with
the case, sale date and judgment, and marks the lead as a deal with a link to the record.
Opening it again returns the same record. From there the existing path runs: comps, ARV and
rehab, then the Deal Desk on fixed-return terms.

**Ready for the investor:** `portal.status` (the console's Investor portal box) now lists:
- `ready`: deals not yet shared that are on fixed-return terms, have the funding numbers
  filled and pass the protected return gate;
- `not_yet`: the other deals, each with what it still needs.
Presenting stays Steady's tap (`PUT /app/flip/deals/{id}/portal`). Listing is not sharing.

## Consequences
- Sheriff leads outside Philadelphia still have no ARV until Akeem's comps are pasted or
  paid property data is turned on (ADR-198, needs Steady's cap). So they score on distress
  and urgency, not deal math, until a person adds the numbers.
- If a county changes its page, the finder reports what it saw (no upcoming date, or no
  rows) instead of inventing rows. The parser is tested against a made-up page with the
  same shape. Our tests never call a real county site.
- The repository is public, so the test page uses made-up names and numbers only. Real
  defendants' names live only in each workspace's database.
- The Base44 side: see `docs/runbooks/investor-portal-base44.md`.
