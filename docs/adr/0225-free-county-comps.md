# ADR-225: free comps from county records (York and Adams)

Status: accepted, December 2026

## Context

Steady wants to type an address (or be handed one) and get the asking price, rehab, comps,
ARV and profit without typing anything else. Until now free comps came only from
Philadelphia's open data; every other county needed the ARV typed from Akeem's MLS comps
or BatchData (paid). He asked why the other counties can't do it too.

## What was checked (December 2026)

| County | Free sale prices in machine-readable records? | Used |
|---|---|---|
| York | Yes: York County Planning Commission open data parcels, updated weekly, with sale date, price and living area | Yes |
| Adams | Yes: the county's CAMA parcels map service, with sale date and price (no living area) | Yes |
| Cumberland | No: the free parcel layer has no sale fields; the county sells GIS data | No |
| Dauphin | No: the free parcel layer has no sale fields; sales show one parcel at a time | No |
| Franklin | No: the county charges for GIS data; no free layer with sales was found | No |
| Lancaster | No: sales data is a paid subscription; the free layer has only parcel ids | No |
| Lebanon | No: GIS data by paid request form | No |
| Perry | A layer with sale fields exists on ArcGIS Online, but its publisher couldn't be confirmed, so it isn't used | No |

Only open, keyless services are read. No login, block or terms is worked around.

## Decision

- `county_comps` reads York and Adams. The US Census Bureau's free geocoder places the
  address (and names its county when the ZIP table can't). The county service is asked for
  residential parcels within one mile whose last sale was $20,000+ in the last 12 months,
  widened to 24 months when 12 finds fewer than 3. Owner names and mailing addresses are
  never requested.
- York: comps within 25% of the subject's size (when there are 3+), ARV from the median
  $ per sqft; the subject's living area is filled in from its own record, so the rehab can
  be sized too.
- Adams: no living area is recorded, so the ARV range comes from the sale prices and says
  "not adjusted for size".
- `flip_research.free_comps` is the one entry point (Philadelphia, York, Adams, or a note
  saying the county has no free source). The Deal Desk, the analyzer and the daily lead
  research (`re_hub.research`) all use it, so York and Adams leads get an ARV each morning.
- Everything stays labelled ESTIMATE. A failed or empty lookup says so; no number is made up.

## Consequences

- Cumberland, Dauphin, Franklin, Lancaster, Lebanon and Perry still need the ARV typed or
  BatchData (paid, each run waits for the owner's yes).
- A parcel's "last sale" can be a family or distressed transfer above $20,000; the range is
  a starting point to check against Akeem's comps.
- Tests fake every outside answer (MockTransport); nothing reaches the real sites in CI.
