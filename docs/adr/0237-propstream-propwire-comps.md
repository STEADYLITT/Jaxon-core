# ADR-237: sold comps from PropStream or Propwire instead of the MLS

## Context
ADR-236 took sold comps from an agent's MLS export. Steady would rather use PropStream and
Propwire than the MLS. Neither publishes an API or its exact export column names (checked
Dec 14, 2026). Both let a subscriber export a list to a spreadsheet; per resimpli, Propwire
allows 10,000 free exports a month. PropStream's comps report downloads as a PDF, so the list
export (CSV) is what Jackson reads. RealEstateAPI (REAPI) sells a PropertyComps endpoint
(POST /v3/PropertyComps, header x-api-key) with pay-as-you-go or quoted pricing and no
public price list.

## Decision
- `re_diligence.parse_comps(text, source)` reads any comps file: PropStream, Propwire, an MLS
  export or anything else with an address and a price. Column names are matched after
  lowercasing and dropping punctuation, from an alias list (Last Sale Amount, Last Sale
  Recording Date, Building Sqft, Living Square Feet, Property Address ...), then by key words
  ("sale" + "price"/"amount", "sq"/"area"). A split address (Address, City, State, Zip) is
  joined. The source is given by the user (the page guesses from the file name) or, left out,
  an MLS file is told by its RESO column names.
- Recorded sales (PropStream, Propwire) are not MLS sales: a $1 family deed or a foreclosure
  transfer looks like a sale. In a non-MLS file, a sold row under $10,000 is dropped and
  counted (`low_sales`), only sales from the last 12 months count toward the ARV, and the ARV
  is high confidence only with 5 or more of them (3 for an MLS file). The note says a deed
  doesn't show whether a home was renovated, so the user picks renovated comps.
- `reapi_feed.py`: one PropertyComps call per press of Pull comps on a deal, sold comps within
  half a mile from the last 12 months, only when `REALESTATEAPI_KEY` is set. No key, no call.
  The response's comp fields aren't documented publicly, so `to_rows` reads the likely names
  and drops what it can't price. Untested against REAPI until a key exists.
- The connect list swaps the MLS file item for "comps_file" (PropStream or Propwire export)
  and adds "reapi". The Bright MLS feed item stays.
- Jackson never scrapes PropStream, Propwire or the MLS and never uses someone's login.

## Consequences
- Steady can run comps today with a PropStream or Propwire export and no agent.
- Deed data is noisier than the MLS; the higher comp count and the 12-month window are the
  guard against it, and ARV and rehab stay labeled as estimates.
- REAPI costs money per call at a price it doesn't publish; it stays off until Steady adds a
  key, and each pull is one button press.
