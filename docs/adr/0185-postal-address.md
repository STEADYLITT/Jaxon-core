# ADR-185: type the mailing address once; every Steady Ventures email draft shows it

## Context
Commercial email must show a real postal address (CAN-SPAM). Every Steady Ventures email
draft (ADR-162, 178, 181) carries `{postal_address}`, and there was nowhere to fill it in.

## Decision
The address works the same way as the booking link (ADR-184), and lives in the same
module, `booking.py`. It is kept as a MemoryRecord with key
`postal_address:steady-ventures`.

To be accepted, an address must:
- be 10 to 200 characters long;
- contain a number (a street number, PO box or ZIP);
- have no brackets.
Line breaks are joined with commas.

Saving it (`PUT /app/marketing/address`) puts it in place of `{postal_address}` in every
unposted Steady Ventures draft, and replaces the address it supersedes. A changed draft
loses its approval. Drafts prepared later get the address too.

`GET /app/marketing/booking` also returns the address and the count of email drafts that
wait for it. While the address is missing, "This week" asks for it. The sales kit card has
the field under the booking link.

Nothing is sent: Jackson never sends these emails (ADR-162).

## Tests
test_postal_address covers:
- one save fills every email draft and clears their approval;
- the booking placeholder is left alone;
- a new address replaces the old one, and later drafts get it;
- bad addresses are refused, and a viewer can't set one;
- the card works on desktop and phone.
