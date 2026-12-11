# ADR-216: AI influencer pilot (the first idea through Idea to Launch)

## Context
Steady's first idea: one AI character with its own TikTok account; Jackson proposes three
niches with evidence and picks one (no finance, medical or political niches), and produces
the character bible, pillars and a 30-day calendar, product sourcing with margin math and
the best five to test, UGC-style scripts, the video pipeline with cost per video, posting
through Upload-Post with the AI label on, and analytics.

## Decision
`jackson_api/ai_influencer.py` is the playbook ADR-215 uses when an idea mentions an AI
influencer/character/persona. Research done 2026-12-10 from public pages; every figure
carries its source URL; prices and commissions are ESTIMATES; conflicting sources are marked
unconfirmed.

- **Niches:** home cleaning and organization gadgets (#CleanTok) **picked**; pet accessories;
  kitchen gadgets. Evidence and commission sources on each.
- **Character:** "Juni Sweep" (working name), an original stylized (not photo-real) animated
  AI character with a sidekick, Lint. Says "I'm Juni, an AI character" in every video.
- **Five pillars, 30-day calendar:** one video a day, at most 3 promo posts a week.
- **Products to test:** printable cleaning schedule (Gumroad), Amazon kitchen organizers
  (4.5%), Amazon home storage (3%), POD mug and tee (Printify via Shopify). TikTok Shop
  affiliate is "later" (1,000+ followers and identity verification of a real adult).
- **Pipeline:** Claude script → fal FLUX image → fal Veo 3.1 Fast clip ($0.10–0.15/s) →
  optional ElevenLabs voice → Upload-Post (Basic plan needed for TikTok) after Preview.
  ESTIMATE $0.85–1.30 a video, $50–74 a month; caps proposed $3/day, $75/month.
- **Needs:** TikTok account (Steady creates; verified through the Upload-Post link),
  Upload-Post Basic, Upload-Post key + TikTok link, FAL_KEY, ANTHROPIC_API_KEY, link-in-bio
  page (required); ElevenLabs, Amazon Associates (apply at week 3: 3 sales in 180 days rule),
  Gumroad, Printify (optional).
- **On approval:** creates the Juni persona (virtual_influencer, fictional, disclosure
  "AI-generated character") and the week-1 scripts as content drafts tied to the Launch,
  each reviewed; they wait in Preview. Clips are generated only from Preview (cost first).

### Guardrails
`content.review` now runs extra checks for virtual_influencer personas only (brand voices are
unchanged): promo posts need an affiliate disclosure (#ad, #CommissionsEarned, "affiliate
link", "I earn a commission"); no first-person ownership/usage claims; no income claims; no
testimonials or star ratings; no explicit terms. Existing checks still apply: AI disclosure,
no impersonation, no real-person likeness, platform limits, cleared asset rights.
Upload-Post posts set `is_ai_generated` (ADR-026 connector).

## Consequences
- Open risks shown in the plan: Upload-Post's support for TikTok's AI-label toggle isn't
  confirmed in their docs (the caption and video also say it); TikTok Shop needs a verified
  adult; AI demos are a grey area, so Juni explains listings and never shows herself using
  a product; small accounts often get few views (kill rule at 30 days, review at day 14).
- Nothing in the plan is a result. Results come from the launch ledger and real posts.
