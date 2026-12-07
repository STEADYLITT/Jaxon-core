# ADR-189: Flip Deal Desk, part 4: Pennsylvania lead sources and the lead inbox

## Context
Akeem finds the deals. He needs one checklist of free, public Pennsylvania lead sources,
each with the exact next step, and somewhere to drop the addresses he pulls.

## Decision
`flip_leads.SOURCES` lists seven sources. Each has who does it, where, the steps, how
often, a caution and its public source link:

1. **MLS**, Akeem's own (Bright MLS, or West Penn Multi-List around Pittsburgh): saved
   searches for stale and as-is listings and for expired or withdrawn ones, exported as
   CSV and pasted into the inbox.
2. **Sheriff sales**:
   - Philadelphia: phillysheriff.com and Bid4Assets. The mortgage foreclosure sale is the
     first Tuesday of the month. Deposits are $10,000 for mortgage foreclosure and $1,500
     for tax sales.
   - Allegheny: the sheriff's site and the WPRDC current bid list. Bidders register 7
     days ahead.
   - Get a title search before bidding. Jackson never bids.
3. **Tax Claim Bureaus** under the Real Estate Tax Sale Law: upset, judicial and
   repository lists. Bidders register at least 10 days before an upset or judicial sale.
   Delinquent owners, and bidders who owe PA taxes, can't buy.
4. **Probate**: the personal representative advertises once a week for 3 weeks in a
   newspaper and the county legal journal. Write to the representative or the estate's
   attorney, without pressure.
5. **Code violations**: Philadelphia L&I on OpenDataPhilly, Pittsburgh PLI/DOMI/ES on
   WPRDC, and a Right-to-Know request elsewhere (answered within 5 business days).
6. **Driving for dollars**: public roads only, no trespassing.
7. **Wholesalers**: Act 52 of 2024 (effective January 4, 2025) requires them to be
   licensed and to disclose. Check the license on PALS, and never use their ARV as-is.

Rules shown with the checklist:
- public sources only;
- no list buying or skip tracing (BatchData stays MOCK);
- Jackson never calls, texts, mails, visits or bids;
- check the Do Not Call registry before any call you make yourself.

Each source has a "Mark done today" button (`POST /sources/{key}/done`), stored with an
optional note.

The lead inbox (`POST /leads`) takes either pasted "address, $price" lines, tab-separated
rows, or a CSV with Address (and optionally City and Price) columns. Only the address and
the asking price are read. A ZIP code is never taken as a price, a row without a street
number is skipped, and duplicates are skipped. Nothing is looked up.

"Analyze" on a lead puts the address and asking price into the analyzer form. The ARV
and rehab stay blank for their own estimates.

## Tests
test_flip_sources covers:
- every source has steps and public links, and the checked facts are present;
- parsing: CSV, tab-separated, "address, $price", ZIP codes, junk rows;
- the inbox: duplicates skipped, a bad source refused, remove;
- "done" marks;
- roles;
- the card on desktop and phone.
