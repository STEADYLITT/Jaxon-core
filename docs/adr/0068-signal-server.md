# ADR-068: The Signal server and the six interrupts (operating model, phase 2)

## Context
Steady's spec (§3, §4): each company has a Signal server for leads, payments and tickets. Only six things interrupt the loop and reach Steady: a hot lead replies, an angry customer, an invoice 30 days late, a weird payment, a refund over the limit, AI credits running low. Everything else runs without him.

## Decision
- **New records** (migration 0031). Each table has row-level security and least-privilege grants: the worker can raise interrupts but never resolve them, and can't edit invoices beyond reminder counts.
  - `tickets` (channel, sender, mood, routed_to);
  - `invoices` (draft → sent → paid, with due date and reminder count);
  - `refund_requests`;
  - `interrupts`: one per (kind, subject), so the same thing is never raised twice.
- **Tickets.**
  - Created via the API, a web form, or an **inbound Twilio text**. Phone Support: any non-STOP text becomes a ticket; STOP still suppresses the number.
  - Mood is read by **plain rules** from the words actually written ("scam", "lawyer", "chargeback", ALL CAPS, "!!!" mean angry; "refund", "not working" mean upset), and the words are kept as the reasons. No guessing.
  - The Ticket Router assigns the company from the sender's contact (email or phone) and the agent from the text (refund → Refund Desk, invoice/payment → Billing Manager, else Support Manager).
- **`signal_scan`** (City: Escalation) is turned on from Companies and repeats every 10 minutes. It raises:
  - **hot_lead**: a contact moved to replied or meeting in the last 2 days.
  - **angry_customer**: an open ticket whose mood is angry.
  - **invoice_late_30**: a sent invoice 30+ days past due.
  - **weird_payment**, any of:
    - a sale over 3× this company's median (with at least 5 past sales);
    - the same amount twice within 5 minutes;
    - a refund larger than any recent sale.
  - **refund_over_limit**: a refund request above `REFUND_LIMIT_USD` (default 50).
  - **ai_credits_low**: model spend this month at 80% or more of `MODEL_MONTHLY_BUDGET_USD`.
- **Follow-ups the scan queues.**
  - **Reminder** (`invoice_remind`): one polite email with opt-out at 7 and 14 days past due. It is an outbound email, so policy decides: inside scope it runs, otherwise it asks.
  - **Refund Desk** (`refund_prepare`): a refund is a **payment**, so it **always** asks Steady, under the limit too. On his yes the request is marked approved and he issues it where the payment was taken. Nothing here moves money.
- **Invoices.** Drafted in the console. **Mark sent** is Steady's yes, and the Reminder and the 30-day watch start from then. **Mark paid** records the sale once (`revenue_entries`, source manual, referenced to the invoice).
- **Waiting on your yes** now counts open interrupts too, alongside pending approvals, venture asks and proposed launches. It shows in the Companies header and in the greeting. Only Steady resolves an interrupt (audited).
- **Console.**
  - The Companies panel lists the interrupts with Resolved, plus the scan toggle.
  - A company's page shows its tickets (mood chip, routed agent, Close), invoices (draft, Mark sent / Mark paid) and refund requests (Mark refunded).
- **Agents now built**: Support Manager, Ticket Router, Phone Support, Escalation, Expense Watcher, Invoicer, Reminder and Refund Desk. Chat Agent replies remain phase 3.

## Consequences
- Steady sees exactly six kinds of things, each once, with the facts behind it. Everything else is handled or queued.
- Refunds stay a human yes, as all payments are (vol. 04). "Over the limit" makes it an interrupt instead of a routine approval.
