# ADR-238: PropStream and Propwire seller lists, stacked

## Context
Steady will use PropStream and Propwire instead of the MLS (ADR-237). Their main use for a
wholesaler is lists of motivated sellers: pre-foreclosure, tax delinquent, vacant, absentee
owners, high equity, inherited. A property on several of those lists at once ("stacked") is
the classic best lead. The Lead Hub (ADR-192) already scores stacked lists, but only one
list type per import, and a PropStream export read wrong: "Last Sale Date" became the
sheriff sale date, "Owner Occupied" became the owner's name, and equity was dropped.
Neither company publishes its exact export column names (checked Dec 14, 2026).

## Decision
- New list type `export` ("PropStream / Propwire list"). It scores nothing itself; each row's
  own flags become list types: foreclosure, tax, probate, vacant, absentee, bankruptcy,
  divorce, tired landlord, free and clear, high equity, code, liens, expired listing, owned
  15+ years. Flags come from yes/no columns (matched loosely), from Owner Occupied = No or a
  mailing address that isn't the property (absentee), from equity (50%+ is high equity; no
  open loans is free and clear), from MLS status (expired, failed, withdrawn) and from the
  last sale date (15+ years).
- Kept per lead: the list's est. value, est. equity, open loan balance, equity %, last sale
  date and amount, owner occupied. The est. value is shown as an as-is guess, never as ARV.
  The mailing address is only compared, not kept.
- Score: distress still caps at 30. A lead on 3+ scoring lists says "stacked on N lists".
  Equity under 20% costs 10 points with the reason (little room for a cash offer, often a
  short sale). Scores never go below 0.
- Column matching now skips the wrong look-alikes (mailing address, last sale, owner
  occupied, lot size, loan balance). Every CSV in the test suite parses exactly as before.
- Phone and email columns in a skip-traced export are left out and named in the import
  result; a number goes in only through Trace owner with its Do-Not-Call check (ADR-193,
  ADR-199).

## Consequences
- One PropStream export ranks the whole list by stacked distress and equity in one import.
- The flag words are a best guess at PropStream's and Propwire's headers; the first real
  export should be checked, and any missed column added to FLAGS or EXTRA.
