# ADR-206: Property intake: one address or a list, uploads, photo scope, manual deals

## Context
Steady's priority: give Jackson an address (or a list) plus photos, PDFs and notes, and
get back the facts, comps, ARV, rehab, timeline, max offer, the checklists and "what we
still need", saved on the property and its pipeline stage. Jackson is the wholesaler and
command center, so deals Steady finds himself go in by hand and get the same analysis.
Rule Zero: no invented comps, facts or rehab numbers.

## Decision
- `re_intake.py` keeps one record per property (`re:prop:`), deduped by normalized
  address, with a wholesaler stage (lead → analyzed → skip traced → contacted →
  conversation → offer → under contract → assigned → rehab → sold, or dead) and a source
  (jackson, manual, lead_hub). Sellers (`re:seller:`) group several properties.
- Research: Philadelphia gets LIVE public records (OPA sold comps, sqft) with links.
  Every other county is MOCK: "comps are manual", no ARV until comps are pasted. Paid
  BatchData is never called from intake.
- Pasted comps (CSV or tab lines: address, price, date, [sqft], source) are refused line
  by line without a price, a past date or a source. ARV needs 3+ comps: per-sqft when
  the subject and 3 comps have sqft, else price-based and labelled NOT adjusted for size.
  Confidence is high / medium / low by count and recency. Steady's own ARV overrides.
- Rehab: a live photo scope beats the scope rate, which beats a typed number. Max offer
  is the 70% rule on low/base/high. The flip analyzer (ADR-186) runs at the asking price.
- Uploads: `property_files` (migration 0042, RLS-forced, tenant-isolated): photos (JPEG,
  PNG, WebP, GIF), PDFs and text, real type checked by magic bytes, 10 MB each, 40 per
  property. Downloads are `nosniff`; the console shows thumbnails via authed blob URLs.
- Photo scope: task `re_photo_scope` sends up to 12 photos + 2 PDFs to Claude
  (`ModelRequest.attachments`). The text-only lane refuses attachments so the router
  falls back to Claude. Output is room-by-room work with low/high costs, labelled
  "ESTIMATE FROM PHOTOS ONLY: an inspector and a contractor's bid must verify", plus
  items for the inspector. With no live model it stores MOCK with no numbers.
- Report: `GET .../intake/{id}/report.md`, one page. `POST .../intake/{id}/deal` puts it on
  the Deal Desk; `POST .../intake/manual` takes a typed deal (address, price, ARV,
  rehab) with source manual through the same path.
- Console: "Property intake" card on Home (#intake206).

## Consequences
- Comps outside Philadelphia stay manual until a paid source gets Steady's yes.
- The investor waterfall, fee and 60-day fit (ADR-207) extend the report and memo next.
