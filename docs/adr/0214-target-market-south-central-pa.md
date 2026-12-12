# ADR-214: target market, south-central Pennsylvania

## Context
Steady set the market: six counties in south-central PA.

| County | Towns he named |
|---|---|
| Cumberland | Mechanicsburg, Camp Hill, Shippensburg |
| Dauphin | Harrisburg |
| Perry | |
| York | |
| Lancaster | |
| Franklin | Chambersburg |

They have to be the default in the Lead Source Hub, the daily pipeline run, the analyzer
and the morning brief. Leads rank by distance to Harrisburg and by neighborhood price
band. It all stays paste-based (MOCK for paid data) until data keys exist. No site that
forbids it is scraped, and no lead or comp is invented.

## Decision
`jackson_api/re_market.py` holds the market. Steady can change the county list
(`PUT /app/re/market`); the six are the default.

### Where a lead is
- **County.** On import, a lead without a county gets one from its ZIP, else from its town
  name. Only the part after the street counts, so "Paradise Rd" isn't the town of Paradise.
- **ZIP table.** The USPS standard ZIPs of the six counties, with centroids: 147 ZIPs from
  the open-source `zipcodes` dataset (MIT licence, data dated Oct 3, 2021). Embedded, never
  fetched.
- **Distance.** Straight-line miles from the ZIP's centroid (else the town's) to the State
  Capitol in Harrisburg. It is not driving time, and it says what it was located from.
  An address with no known ZIP or town has no distance, and says so.

### Price band
Four bands: under $150k, $150k to $250k, $250k to $350k, and $350k and up.

The band comes from the neighborhood median Steady types for a ZIP: from Akeem's MLS or a
public source he trusts, with a note saying which. Until he types one, the band is the
lead's own ARV, else its list price, and it says which. No neighborhood price is
invented. Census median values weren't reachable from the build sandbox, so nothing was
loaded from them.

### Ranking
`GET /app/re/hub?sort=` takes one of three orders. Each one puts target-county leads
before the rest.

| Sort | Order |
|---|---|
| `score` (default) | The ADR-192 score, then distance |
| `distance` | Closest to Harrisburg first |
| `band` | Lowest price band first, then closest |

The "best ten" list always stays by score.

### The source checklist (`GET /app/re/market/sources`)
Every county gets six items:
1. sheriff sale list;
2. Tax Claim Bureau (upset, judicial and repository sales);
3. delinquent tax;
4. probate (Register of Wills);
5. code violations by municipality;
6. pre-foreclosure (lis pendens) through the Prothonotary.

Each item has the official URL and how to get the list:
- a CSV or PDF to copy and paste;
- an HTML listing;
- a search-only lookup;
- or a phone or in-person request.

**Where the links came from.** The links were found by web search in December 2026. The
build sandbox could not open the county sites. So:
- **every link starts UNVERIFIED**;
- Steady opens it and presses Confirm (`POST /app/re/market/sources/{county}/{source}`,
  writers only, audited as `re.source_confirmed`);
- un-confirming is audited too;
- where no page was found, it says so and says who to ask.

**What isn't in the checklist:**
- No auction-vendor site is linked. The checklist only names the vendor (Bid4Assets,
  RealAuction, GovDeals).
- None of the six counties was found to publish a downloadable code-violation list.
  Those items say to ask the municipal codes office.

### The analyzer (`/app/flip/research`)
- **County.** It comes from the ZIP, and the county picker lists the six first.
- **Transfer tax.** It stays 1% state + 1% typical local unless Steady types the
  municipality's rate.
  - Lancaster: the analyzer quotes the City of Lancaster split (0.5% city + 0.5% school
    district), with its source, and warns that many Lancaster mailing addresses are in
    a township.
  - Cumberland: it quotes the county's note that the local 1% is split between the
    school district and the municipality.
  - Every other municipal rate in the six counties is **not confirmed**, so none is
    filled in.
- **Annual tax.** The holding line points to the county's assessment or tax lookup page.
  - Lancaster: it adds the county's own 2026 rate (3.201 mills), from the county
    resolution.
  - Other county rates conflicted or were only proposed, so they're left out.

### The daily run and the brief
- **Daily run.** It reports how many leads are in the target counties. It traces hot
  leads target-county first, then closest to Harrisburg.
- **Brief.** It shows:
  - leads per county;
  - the three closest leads;
  - how many source links are confirmed;
  - a "confirm the links" next step until all of them are.

## Consequences
- Lists still arrive by paste or CSV. Jackson doesn't scrape county sites, bid, register,
  call or mail.
- Paid data (comps and property data outside Philadelphia, skip trace) stays MOCK until
  its keys and Steady's caps exist (ADR-198).
- Steady should confirm each link once, and add the local transfer-tax rate for the
  municipalities he buys in.

## Tests
`tests/test_target_market.py` covers:
- the six counties and their ZIPs, and the distance math;
- the checklist: every county, every source, UNVERIFIED by default, official hosts only;
- confirming a link: writers only, audited, and only a real `true` counts;
- settings validation;
- placement and the three sorts;
- the run and brief text;
- no invented leads on an empty tenant;
- the analyzer defaults per county;
- the console on desktop and phone.
