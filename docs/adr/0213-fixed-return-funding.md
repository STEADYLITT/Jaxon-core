# ADR-213: fixed-return funding and the protected return gate

## Context
Steady changed the model. This replaces the waterfall framing of ADR-207/208/209:
- The investor funds **F** into escrow. F is the price line (purchase, rehab, buffer and any
  purchase closing costs) plus the Jackson sourcing service fee (ADR-212).
- At **purchase closing**, escrow releases the fee to the service company as its own line on
  the buy-side settlement statement. The rest buys and rehabs the house.
- At the **sale closing** she is paid **F x (1 + r)**, whatever the sale price. The return
  base is F with the fee included. `r` is set per deal.
- The team keeps everything above her payout and bears any shortfall.

Steady also set a hard rule: a deal may only go forward when her payout is covered in a
worst case.

## Decision

### The protected return gate (`waterfall.gate`)
**Worst-case sale net** = ARV x (1 - haircut) - sale closing costs at that price
(commission, transfer tax, other) - the rehab overrun the buffer doesn't cover - holding
costs for the worst-case timeline.

Editable defaults (Steady's settings only, never per deal):

| Setting | Default |
|---|---|
| Haircut | 15% |
| Overrun | 20% |
| Timeline | 90 days |
| Cushion | 5% of F |
| Yearly-rate flag | 36% |

- **PROTECTED** when the worst-case sale net is at least F x (1 + r) plus the cushion. The
  words read: "PROTECTED: covers her payout of $X in the worst case with $Y of cushion."
- **BLOCKED** otherwise: "BLOCKED: the worst case falls $Z short ..."

A BLOCKED deal:
- has no investor memo (409);
- has no Present button;
- can't be shared to the portal (422), and is hidden from her portal if it was shared;
- can't take her yes (422 in the console, 404 in the portal);
- can't take a request for additional funds that would break the gate.

Nothing in the UI overrides the gate. The only way forward is changing the inputs: price,
r, fee or rehab.

The gate reports:
- the largest fee that still passes;
- the base case;
- every input it used.

Manual entry and address intake show the gate. The audit log records its status and
inputs (`re.manual_deal`, `re.intake_to_deal`).

**One interpretation, stated plainly.** The budgeted rehab is already paid out of F at
purchase closing, so the worst case subtracts only the overrun beyond her buffer. Taking
"rehab x 1.2" off the sale price would count the rehab twice and block nearly every deal.

### Her side: only her numbers
Her memo (`memo.md`) and her portal view show only:
- funds you provide;
- the **price line** and the **fee line**, as two lines that add up (for example
  $150,000 + $5,000 = $155,000), never blended;
- return %;
- amount returned;
- expected return date: the purchase closing date + the planned days, or "about N days
  after purchase closing" before then;
- status;
- the fee terms, refund policy and security;
- the fee release, as its own line with a date once it is confirmed;
- requests for additional funds;
- payouts and rollovers.

They never show the ARV, comps, sale price, team profit or margin. "Closing" never stands
alone: it is always "purchase closing" or "sale closing".

### The team memo (`team-memo.md`, owner/admin only)
- ARV and comps;
- sale net;
- **team margin = sale net - F x (1 + r)**;
- the breakeven sale price;
- the downside at -5/-10/-15%;
- the rehab overrun;
- r as a yearly rate, against the flag;
- the lending/securities note (confirm with Akeem; not a gate);
- the gate with its worst-case table and the largest fee that still passes.

### Fee terms and the agreement (Money panel, writers only)

| Setting | Values | Default |
|---|---|---|
| When earned | analysis / approval and escrow / **purchase closing** | purchase closing |
| Refund policy | yes / no / partial % | yes |
| Fee charged if no deal | dollars | $0 |
| Security | **recorded mortgage** (recommended) / unsecured note | recorded mortgage |

- If the purchase never closes, all escrowed funds go back to her and no fee is taken,
  except the fee charged if no deal, when it is above $0.
- Once the house is bought, the fee is earned whatever happens at the sale.

The agreement DRAFT was rewritten for:
- escrow, with the signed escrow instructions authorizing the fee release at purchase
  closing;
- the two lines;
- F x (1 + r) whatever the sale price;
- the refi payoff, F x (1 + r) prorated by days past the target;
- additional funds only with her yes;
- the security choice.

A documents checklist includes the escrow instructions with the fee release.

### Ledger
**Escrow events.** "Funds confirmed in escrow" and "Jackson sourcing service fee released at
purchase closing" are recorded as **pending**:
- they don't count toward the balance until an owner or admin confirms them
  (`POST /ledger/{id}/confirm`);
- money she reports in the portal, once Steady checks it, lands as a confirmed escrow event.

**Payouts and rollovers.** "Payout to the investor" and "Rolled into another deal" carry
her principal and her return separately. A rollover also records "Rolled in from another
deal" on the target deal.

### Additional funds
`POST /deals/{id}/capital-calls` takes an amount and a reason. She approves or declines in
the portal (`POST /portal/v1/deals/{id}/capital-calls/{call_id}`). Approved funds join F
and earn the same r.

### Source
`deal_source` is one of jackson / akeem / manual / other. Every source gets the same fee,
the same Jackson run and the same portal push.

## Consequences
- Many deals that looked fine on the base case are now BLOCKED. That is the rule.
- ADR-207/208/209 docs are superseded in part by this one.
- Nothing is sent, charged or published.
- The lending/securities and licensing notes are notes for Akeem and the lawyer, not gates.

## Tests
`tests/test_fixed_return.py` covers:
- the $155k fund / $5k fee / $150k buy example at r = 15%: payout $178,250, her profit
  $23,250, evaluated with ARV $240k and rehab $40k. Worst-case net $190,260; PROTECTED with
  $12,010 of cushion; the largest fee that passes is $8,550;
- a deal that passes the base case but fails the worst case: BLOCKED everywhere, until the
  inputs change;
- the max-fee edge, and that the gate can't be set per deal;
- her views free of the ARV, comps, sale price, team profit and lone "closing";
- the fee terms, refund policy, no-deal fee and security;
- the documents list;
- escrow events confirmed only by an owner or admin, and the fee release date in her view;
- additional funds she approves in the portal;
- payouts and rollovers with principal and return apart;
- the refi payoff;
- every source treated the same;
- the gate on intake and in the audit log;
- the console on desktop and phone.

`test_waterfall`, `test_deal_money`, `test_portal`, `test_sourcing_fee` and
`test_wholesaler` are reworked to the new model.
