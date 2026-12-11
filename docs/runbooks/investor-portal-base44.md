# Wiring the Base44 investor portal to Jackson

> **Update (ADR-222).** The Base44 app as built (Heartline Investments, "CapitalView")
> does not pull from Jackson. It is a push receiver: Jackson posts each funded deal to
> `POST /api/public-routes/jackson-sync` with header `X-Jackson-Token`, and reads the
> public site's seller leads from `GET /api/public-routes/seller-leads?limit=100` with the
> same header. Section 0 below is the way it works now. Sections 1 to 4 describe the pull
> API (ADR-209), which still exists for a portal that reads from Jackson.

## 0. The push (ADR-222)
Set on the Jackson API service (names only here):

| Variable | What it is |
|---|---|
| `BASE44_SYNC_URL` | The published Base44 app address, for example the `*.base44.app` one. |
| `JACKSON_SYNC_TOKEN` | A long random string, 24 characters or more. The same string goes into the Base44 app's Secrets under the same name. |

Then, in the console's flip API:
1. `PUT /tenants/{t}/app/flip/portal/push` with `{investor_id}`: her Investor record id
   from the Base44 app.
2. `POST /tenants/{t}/app/flip/portal/push/sync`: sends every presented deal whose money
   is in (Base44 starts at Funded). Stages: under contract with money deployed = Funded,
   rehab = Rehab, listed = Listed, sold = Sold, any money returned = Paid out.
3. `POST /tenants/{t}/app/flip/portal/push/leads`: seller-form leads into the Lead Hub
   (list "Seller form on our site"). Only the address, condition and how soon are kept.

Sent per deal: `investor_id, deal_id, address, stage, purchase_price, rehab_budget,
sourcing_fee, return_percent, expected_payout_date, photos, documents`. Purchase includes
the buying closing costs; rehab includes the buffer and any approved extra funding, so the
three add up to the same funding total Jackson shows her. If they don't, the deal isn't
sent. Never sent: ARV, comps, sale price, split, team profit, actual numbers. Nothing is
sent while Global Stop is on, and nothing runs on a timer.


The investor portal is a separate Base44 app. Jackson only serves its API (ADR-209,
ADR-213). This page is what to give the Base44 app so it reads the deals you present.

No token value is written here or anywhere in this repository.

## 1. Turn the API on (Railway)
Set two variables on the Jackson API service. Names only here; the values are yours:

| Variable | What it is |
|---|---|
| `INVESTOR_PORTAL_TOKEN` | A long random string, 24 characters or more. The same string goes into the Base44 app as a secret. |
| `INVESTOR_PORTAL_TENANT_ID` | Your Jackson workspace id. |

Until both are set, every portal route answers `503` with `mode: MOCK`.

## 2. Keep the token on the server side of Base44
The token opens every deal you present, so it must never be in the browser.
- Store it as a secret in the Base44 app.
- Call Jackson only from a Base44 backend function, never from page code.
- The Jackson API sends no CORS headers for these routes, so a browser call would fail
  anyway.

## 3. The calls
Base URL: your Jackson API's public address. Every call sends
`Authorization: Bearer <INVESTOR_PORTAL_TOKEN>`.

| Call | Body | What comes back |
|---|---|---|
| `GET /portal/v1/deals` | none | `{deals: [...], as_of, note}`: only the deals you presented, her side only |
| `GET /portal/v1/deals/{id}` | none | one deal plus `money_landed` (her reports and their status) |
| `POST /portal/v1/deals/{id}/decision` | `{decision: "yes" or "no", note}` | the deal with her answer |
| `POST /portal/v1/deals/{id}/money-landed` | `{amount, date, reference}` | her report, waiting for you to check the bank |
| `POST /portal/v1/deals/{id}/capital-calls/{call_id}` | `{decision: "approve" or "decline"}` | the deal with her answer on the extra funds |

Errors: `401` bad token, `404` not a presented deal, `409` refused (with a message to show
her), `503` MOCK.

Each deal has these fields:
- `id`, `address`, `status`, `source`;
- `projected`: `funds_you_provide`, `price_line`, `fee_line` (with `what`, the plain
  explanation of the fee), `return_pct`, `amount_returned`, `expected_return_date`,
  `expected_return` and `note`;
- `fee_terms`, `refund_policy`, `security`, `fee_release`, `capital_calls`, `payouts`;
- `your_answer`, `committed`, `deployed`, `returned`.

Show `projected.note` with the numbers: they are projections, not a promise.

## 4. Prompt you can paste into Base44
> Build an investor portal page that lists real estate deals from my backend. Store the
> secret JACKSON_PORTAL_TOKEN and the setting JACKSON_API_URL. Make one backend function
> that calls GET {JACKSON_API_URL}/portal/v1/deals with the header
> "Authorization: Bearer {JACKSON_PORTAL_TOKEN}" and returns the JSON; never send the token
> to the browser. For each deal show: address, status, funds you provide, the price line
> and the fee line (with the fee explanation), return %, amount returned and expected
> return date, plus the note that these are projections, not a promise. Add Yes and No
> buttons that call a backend function posting {decision, note} to
> /portal/v1/deals/{id}/decision. Add a "I sent the money" form (amount, date,
> reference) that posts to /portal/v1/deals/{id}/money-landed and then shows "Waiting for
> Steady to confirm it arrived". If a deal has capital_calls, show each with Approve and
> Decline buttons posting {decision} to /portal/v1/deals/{id}/capital-calls/{call_id}.
> Show the error message from a 409 to the investor as is.

## 5. How a deal gets there (ADR-221)
1. **Find deals now** in the Lead Hub reads the sheriff sale lists (Dauphin, Cumberland,
   Franklin). Other counties: paste the list.
2. **Work this lead** opens its property record. Add comps, ARV and rehab there.
3. Send it to the Deal Desk on fixed-return terms.
4. The Investor portal box lists it under **Ready to present** once the protected return gate
   passes. **Present to investor** is your tap; only then can the portal read it.
