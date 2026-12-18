# ADR-245: Instantly replies read every 15 minutes (Growth plan)

## Context
ADR-244's `sales-instantly-replies` waits for Instantly to post each reply to an n8n webhook.
Instantly's pricing page (instantly.ai/pricing, read Dec 17, 2026) says "Webhooks are gated
to Hypergrowth and above": Hypergrowth is $107/mo, Growth is $47/mo (5,000 emails, 1,000
contacts a month). All plans include API access. Steady chose to stay on Growth (Dec 17) and
have the replies read instead.

Instantly's API: `GET https://api.instantly.ai/api/v2/emails` with a Bearer key (scope
`emails:read`), filters `email_type=received`, `min_timestamp_created`, `sort_order`,
`limit` (1-100), and a limit of 20 requests a minute on that endpoint
(developer.instantly.ai/api-reference/email/list-email). Each email has `id`,
`timestamp_created`, `lead` (the lead's email), `from_address_email`, `subject`,
`body.text`, `content_preview` and `is_auto_reply`.

## Decision
- New n8n template `sales-instantly-poll` (`reaches_people: false`), same event
  `sales.reply`, same handler as ADR-244: a schedule every 15 minutes -> "Since when"
  (the newest reply seen last time, from n8n's workflow data, minus one minute; first run
  the last hour) -> "Read Instantly replies" (a GET, oldest first, 100 at most) -> "Shape
  for Jackson" -> the Jackson hook.
- Each reply's `event_id` is `instantly-email:<Instantly id>`, so the one-minute overlap
  and any re-run are filed once (ADR-244 dedupes by it).
- From `mailer-daemon` or `postmaster`: `email_bounced` (opted out for good). Instantly's
  `is_auto_reply`: `auto_reply_received`. Everything else: `reply_received`, sorted from the
  lead's own words. Instantly's interest labels (`i_status`) aren't used: its API reference
  doesn't say what the numbers mean.
- More than 100 replies in 15 minutes: the rest come on the next run (oldest first).
- Steady connects his Instantly key in n8n himself; the template carries no key.
- Use this or `sales-instantly-replies`, not both. Nothing here sends anything.

## Consequences
- Replies reach Jackson up to about 15 minutes late. Four reads an hour is far under the
  20-a-minute limit.
- The API gives no first name or company, so a drafted answer opens "Hi there," and the
  CRM contact is filed by email alone. Steady can fix the name in the draft before he sends.
