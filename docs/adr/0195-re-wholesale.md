# ADR-195: Wholesale: buyers, matching, assignment fee, deal packet

## Context
Steady wants to wholesale as well as flip. His Base44 app has a Buyers list with a public
sign-up; Jackson's side is the math and the paperwork drafts. Act 52 of 2024 (effective
January 4, 2025) requires a PA real estate license to market or assign an equitable
interest in a contract for a fee, with written disclosures to the seller and the buyer.

## Decision
`re_wholesale.py` and `/app/re/wholesale...`, shown as a "Wholesale" section under the Lead
Hub and a "Wholesale" button on each lead.

### Act 52 licensee gate
- Steady records whether a PA licensee (e.g. Akeem) markets their contracts: name, license
  number and broker. Without one, every deal packet is headed **INTERNAL ONLY** and points
  to a licensee or a double close.
- The seller and buyer disclosures are `[ACT 52 ... DISCLOSURE]` brackets marked
  `[HAVE A LAWYER VERIFY]`; Jackson does not write the legal wording.

### Buyers list
- Added by hand: name, company, email, phone, counties, ZIPs, strategy (flip, rental,
  BRRRR), max price, max rehab, min beds, proof of funds seen. A buyer is only saved when
  "agreed to get deals from us" is ticked. No public sign-up page is published from here.

### Matching
- Each buyer against the deal: county, ZIP, price (contract + fee), rehab and beds. Each
  shows what fits, what misses and what is unknown; fits first.

### Assignment fee calculator
- From ARV, rehab and the contract price: the end buyer's 70% max, the room under it, and
  the fee (blank = half the room). The end buyer's projected profit uses the analyzer with
  the PA defaults (ADR-190) and 6 months.
- Assignment vs double close: a double close costs a second set of buying costs (title and
  the transfer-tax share), estimated from the PA defaults; "ask your title company first".
- Flags: no room, a fee over the room, a thin deal for the buyer. Labelled ESTIMATE.

### Deal packet
- Markdown: price, ARV with its source (public comps with links, or "your estimate"), rehab,
  the buyer's 70% max and projected profit, size/beds, comps, terms brackets (earnest
  money, closing, access), "as-is, buyer does own due diligence", disclosures, Equal Housing
  Opportunity.
- Download, or "Packet to Preview" (`ContentItem` kind `deal_packet`), where posting is
  refused. Jackson never sends it.

## Consequences
- A lead becomes a priced wholesale deal with matched buyers in one tap.
- Marketing a contract stays behind the license gate and a lawyer's wording.
