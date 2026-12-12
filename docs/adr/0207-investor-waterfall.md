# ADR-207: The investor waterfall: fee + flat return, solver, 60-day timeline

## Context
- Superseded in part by ADR-213: fixed-return funding (she is paid F x (1 + r) at the sale closing whatever the price) and the protected return gate.

Steady's deal structure: the investor's LLC is the buyer. She funds purchase + rehab +
the Jackson sourcing service fee. The fee comes off the top at closing, and the rest buys
and rehabs the house. At the sale she gets her money back plus a flat return % (per deal).
The team keeps the rest, plus the fee. Steady and Akeem personally guarantee her payback.

Steady's fixture, which must match exactly:
- $100,000 + $40,000 + $10,000 = $150,000 funded; $140,000 net deployed.
- $240,000 sale; she gets $172,500.
- The team keeps $67,500 + $10,000 = $77,500 before selling and holding costs.

## Decision
- **`waterfall.py`** is pure math.
  - Inputs:
    - purchase, rehab and sale price;
    - fee and return %;
    - days (default 60) and scope;
    - selling costs: agent %, the seller's PA transfer tax %, closing $;
    - holding costs: taxes and insurance a year, utilities a month (interest-free), scaled by days;
    - who pays selling/holding (default: from the sale proceeds ahead of team profit);
    - the rehab overrun to test (default +15%);
    - the minimum team profit.
  - Outputs:
    - funds required, fee off the top, net deployed;
    - her payout, flat and annualized (simple);
    - team gross and team after costs;
    - the breakeven sale prices (her payback; team zero);
    - the overrun line;
    - the −5/−10/−15% downside table with what the personal guarantee would owe.
- **Fee schedule:** suggested fee = 10% of the projected spread (ARV − purchase − rehab), with a $5,000 floor and a $20,000 cap.
  - It is all editable and labelled "Steady to set, estimate", with a per-deal override.
  - The fee is shown as a % of funded and a % of the spread.
  - Warnings fire under the minimum team profit, when the fee is over 10% of her money, or when her return is under her stated minimum.
- **Return tiers:**
  - By scope: cosmetic 12%, mid 15%, heavy 18%.
  - +1 point per 30 days past 60, and −1 point over $200k funded. All editable.
  - The solver shows a team-profit grid over return % × fee, the highest return keeping the team at its minimum, and the best mix: the highest return for her, then the largest fee.
  - A flat 15% over 60 days is shown as about 91% a year (simple), flagged very high, with its cost to the team.
- **Timeline:** close 10–14 days, rehab by scope, sale 20–30 days.
  - "FITS 60 DAYS" passes only cosmetic and mid scopes; heavy gets "Unlikely to fit 60 days".
  - Sensitivity at 45/60/90/120 days.
  - An honest note that buyer financing alone often takes 30–45 days.
- **Deal Desk:**
  - New investor terms `flat`, now the default in the console. Its inputs live under `wf`. Steady's defaults (`flip:wf:settings`, `GET/PUT /app/flip/waterfall/settings`) are snapshotted when a deal is saved.
  - `POST /app/flip/waterfall` is the stand-alone calculator.
  - The memo for flat deals lists the fee, return %, timeline, every cost and the downside table, all as PROJECTED, with the [LAWYER-VERIFY] fee/Act 52 note and the guarantee placeholder.
  - Board cards show what she funds, fee included; committed money includes the fee.
- **Intake:** the property report adds the projected deal structure.

## Consequences
- The three-way split, the ledger, the tax set-aside, refi-hold and the agreement draft follow in ADR-208.
