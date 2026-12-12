# ADR-226: RentCast comps for counties with no free sale records

Status: accepted, off until the owner connects it (December 2026)

## Context

ADR-225 gave free comps in Philadelphia, York and Adams. Cumberland, Dauphin, Franklin,
Lancaster, Lebanon and Perry don't publish sale prices for free. Steady said paying for
services is fine. Options read on the vendors' own pricing pages on Dec 11 and 12, 2026:
BatchData (property data $1,000/mo, comps add-on $1,250/mo, skip tracing $2,000/mo), ATTOM
(from $500/mo; comps and AVM on a quoted plan), RentCast API (Growth $199/mo for 5,000
lookups, $0.03 each after).

## Decision

- Use RentCast's value endpoint (GET /v1/avm/value) for any Pennsylvania address with no
  free source. Its comparables become Jackson's comps; the ARV comes from their $ per sqft
  like everywhere else. The subject's size comes from RentCast's property record when it
  isn't typed, so the rehab is sized too.
- RentCast comps are listings (asking prices), not closed MLS sales; every answer says so.
- Off until two Railway variables are set: RENTCAST_API_KEY and RENTCAST_MONTHLY_CALLS.
  Lookups are counted per tenant per month; at the limit Jackson stops and says so. Set the
  limit to the plan's included lookups and Jackson never causes overage charges.
- The Deal Desk and the daily lead research use it; the older analyzer screen doesn't.
- BatchData stays wired but MOCK; at its prices it isn't the pick.

## Consequences

- Signing up and setting the variables is the owner's step; nothing is bought by Jackson.
- Tests fake RentCast; CI never calls it.
