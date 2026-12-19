# ADR-258: Jackson is a marketing agency only (for now)

Status: proposed (Dec 18 2026). Waits on Steady's word to merge.

## Context

Steady, Dec 18: "It's only gonna be a marketing team... where I put the offer in and he
markets it for me... Fuck all the ideas." The ideas engine had 114 pending ideas, venture
runs said "Done" with nothing visible, and the other six legs added noise. He wants one
flow: offer in, Research, then Marketing (Ads, Email, Landing page, Content), Content splits
into Create and Publish, Results loop back to Research. Every node shows live status and
links to what it made. Publishing, sending and ad spend keep needing his yes.

He also said yes to Google Veo as the video maker: "2 videos a day", "top quality",
"$15 cap a day for videos", stop at whichever limit hits first.

## Decision

- `JACKSON_MODE` (env). Unset or anything but `full` = marketing-only. `full` brings every
  part back. Nothing is deleted.
- Parked in marketing-only mode: Sales, Delivery, Research (the leg), Offers, Retention and
  Data legs (their switches can go off, never on: HTTP 409 `parked`); their n8n runs record
  "parked" and do nothing; worker jobs `venture_step`, `idea_scan`, `opportunity_research`
  end without running; CEO kit runs and idea Execute return 409 `parked`; the idea sweep
  and marketing-plan seeding don't start.
- New `offer_pipeline`: an offer (name, price, https link, who it's for, what they get,
  trading flag) is stored as a memory row. Adding it runs Research (trend and competitor
  readers plus search links) and drafts 9 pieces into Preview as `in_review`: ad idea,
  email, landing page, Facebook/Instagram/X/LinkedIn posts, UGC script, Veo prompt.
  Trading offers carry the risk line. Running again fills only what's missing.
- The console opens on a Marketing screen: Add offer, then each offer's flow with live
  states (queued, waiting on you, approved, posted, done) and links to Preview.
  The Web/tiers view stays, showing only the Marketing leg (now 4 sub-legs: Research;
  Ads & landing page; Emails & DMs; Content).
- New agents on the Marketing team: Offer Researcher, Landing Page Writer, Veo Video Maker.
- Veo budget: model `veo-3.1-generate-preview`, $0.40 per second, 8 s = $3.20 a clip
  (source: https://ai.google.dev/gemini-api/docs/pricing, read Dec 18 2026). Caps: 2 a day
  and $15 a day, whichever hits first; shown on the card before GO. Key: `GEMINI_API_KEY`.
  Videos run 8 to 20 seconds (Steady: "wiggle room to make 15-second or 20-second videos").
  The $15 counts each video's whole cost: 15 s = $6.00, 20 s = $8.00, so two 20-second
  videos ($16) don't fit in one day but a 20 s and a 15 s ($14) do. `veo_check()` is the
  gate any future generation call must pass first.

## Not done

- No Veo generation call. Google's Veo API page could not be read from here, so the call
  is not written; nothing can be generated or charged by this change.
- Copy is template drafts built from Steady's own words; Preview's Improve can rewrite them.

## Consequences

Merging and deploying parks the rest of Jackson. Setting `JACKSON_MODE=full` in Railway
undoes it without a code change.
