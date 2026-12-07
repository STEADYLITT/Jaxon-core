# ADR-192: Real Estate Lead Source Hub

## Context
Steady wants to wholesale, fix and flip, and work sheriff sales, tax sales, foreclosures,
pre-foreclosures, probate, code violations and absentee owners. Leads come from many lists:
Akeem's MLS exports from his own licensed access, county sheriff and tax lists, legal
notices, and driving-for-dollars notes. Each list has its own columns, and the same house
often shows up on several. His Base44 app (PA Wholesale OS) has the CRM side; Jackson's job
is to take any list, find the deals and rank them.

## Decision
`re_hub.py`, `re_guides.py` and `routes_re.py` (`/app/re/...`), plus the **Real Estate Lead
Hub** card on Home (`console/re.js`).

### One inbox for any list
- Paste text or upload a CSV/TSV (2 MB at most). Header names are matched by synonyms
  (Address / Property Address / Situs, Price / List Price / Upset Price / Opening Bid,
  Sqft, Beds, Baths, DOM, Owner, Sale Date, Remarks...). Plain lines work too; a leading
  date becomes the sale date (a pasted sheriff-sale calendar).
- Each import is tagged with a list type: MLS, sheriff sale, tax sale, foreclosure / lis
  pendens, probate, code violations, absentee owners, driving for dollars, wholesaler.
- Duplicates merge by address (street up to its suffix, plus ZIP when both have one):
  "45 Pine Road, York 17401" and "45 PINE RD YORK PA 17401" are one lead. A merged lead
  keeps every list it came from and fills only blanks, never overwriting what was there.

### Analyze, score and rank
- When a lead has price, ARV and rehab, the ADR-186 analyzer runs (8% selling, 6 months
  by default) and shows profit, margin and the 70% max offer.
- ARV and rehab come from Steady's own typing, or for Philadelphia from "Find public comps",
  which uses the ADR-190 public sold comps (with links) once per lead. Anywhere else Jackson
  says it found no comps and leaves ARV blank. Rule Zero: no invented comps or prices.
- Score out of 100, printed on the card: deal math up to 50, distress up to 30 (each list
  the house is on; stacked lists add up), urgency up to 10 (sale date in 30 or 60 days),
  data up to 10. It is a ranking rule, not a valuation.
- The best ten show first; the rest are in "All leads, ranked". Watch, Dismiss and "Open
  in Deal Desk" (fills the analyzer form) on each.
- "Sheriff sales this week" lists sale dates in the next 7 days.

### County source guides
- 17 PA counties (Philadelphia, Allegheny, Montgomery, Bucks, Delaware, Chester, Lancaster,
  York, Berks, Lehigh, Northampton, Dauphin, Cumberland, Luzerne, Lackawanna, Westmoreland,
  Erie) plus statewide links: the sheriff page with format, cadence, deposit and the exact
  next click; tax claim bureau; legal journal for notices; Register of Wills; assessment;
  Recorder of Deeds; court dockets; code violation open data where it exists.
- Official pages only. They were checked from search results on Dec 7 2026, because the
  sandbox could not open county sites, so the card says "confirm on the page".

### What it never does
- No scraping. MLS data only by paste or export from Akeem's own access. Public records only
  through their official pages, opened by Steady or Akeem.
- No people lookups, no calls, texts or mail, no bids. Viewers can read but not import.

## Consequences
- A list from anywhere becomes a ranked list of deals in one step.
- Leads live in `MemoryRecord` under `flip:lead:` (shared with ADR-189), superseded on edit.
- Outside Philadelphia the hub needs Steady's or Akeem's ARV; a paid comps source would
  need Steady's yes.
