# ADR-125: console truth fixes (posted vs drafted, honest numbers)

## Status
Accepted

## Context
Claude, walking the live Console for Steady, found seven places where the Console was wrong
or misleading. Steady added: "I see nothing posting and no Instagram posts created."

## Decisions

1. **Apify cost cap.** Apify refuses a `maxTotalChargeUsd` below $0.50. We proposed $0.05 to
   $0.30 for small runs, so every run was refused. The minimum cap is now $0.50 and the
   Approvals card shows it ("capped at $0.50"). A refusal that mentions the charge says
   "Apify refused the $X cost cap (not retried)" and is never retried.
2. **Whop.** See ADR-127: Steady Trades University IS sold on Whop (Steady's second
   correction), so zero rows was a sync bug. The tile never shows $0.00 as if measured: with
   no rows it says why (no sync yet, the last sync's counts, or Whop's own refusal).
3. **Resend** (shipped with PR #109's follow-up). The "HTTP 401" came from Resend's
   list-emails call, which a valid Sending-access key may not use (`restricted_api_key`).
   That is now "sending-only key", not an error. Test no longer needs the signed-in user's
   email: without one it runs a read-only key check and sends nothing.
4. **Approved drafts never went out.** Approving a weekend post in Approvals only kept its
   text in a task result: no post item existed, so nothing could post it. Now:
   - the approved text becomes a post item that waits for Post;
   - **Post now / Schedule** (`POST /content/{id}/post`) is the posting approval: it approves
     the item (the review must pass) and schedules the publish through Upload-Post;
   - Instagram, TikTok and YouTube need an image or a video. A text-only post is refused at
     the press, with that reason, instead of failing later;
   - without Upload-Post the publish is MOCK and is never counted as posted.
5. **Posted vs drafted.** `GET /app/posts` and the Home tab show, per channel: posted (only
   what Upload-Post confirmed, with links), approved but not posted, drafts, scheduled,
   failed (with the reason) and MOCK. Home says in plain words that approving a draft does
   NOT post it.
6. **Companies.** All cards showed the same catalog numbers (agents ready, humans). Cards
   now show each company's own numbers: work runs in 7 days, posted / drafts, waiting on
   your yes, and revenue or "no sales yet". The setup counts stay on the company page,
   labelled as setup. Agents with no current task say what they have done
   ("Idle · 3 task(s) done") or "has not run yet", not "No task yet".
7. **EXECUTE.** It used to pre-approve "posts to instagram without asking again". Auto-
   posting is now a checkbox per channel, default OFF. A post on an unticked channel is
   written and kept as a draft that waits for Post.
8. **Metrics.** "Average run time 2207s" was a wall-clock average that includes runs
   waiting on Steady overnight. The Console now shows medians in plain time: task work
   time, run start-to-finish ("includes waiting on you") and the wait for your yes.
