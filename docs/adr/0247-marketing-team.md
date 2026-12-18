# ADR-247: The Marketing team (the Marketing leg), switched off

## Context
Steady (Dec 17): Jackson's first goal is making money by selling Make It Command, Steady
Trades University and the Replay Trainer; Jackson should be "a 100% marketing monster".
His plan for Jackson's seven legs: build every leg first, then connect and turn them on one
at a time, and "a simple dashboard that I can watch all of this work". The Sales Team leg
shipped first (ADR-244, ADR-245). On Dec 18 he said: "keep building the next leg".

The Marketing leg from the org chart (Claude Doc "Jackson org chart"): a Marketing Lead
(AI) and eight workers: Copywriter, Video Maker, Clip Cutter, Social Poster, DM Setter, Ad
Launcher, Ad Optimizer, Newsletter Sender.

Most of the machinery already exists, so this ADR adds a coordinating layer, not new
senders: Preview with the exact-words yes (ADR-161), A/B posts (ADR-147), Upload-Post
posting on Steady's press, Resend, fal video and ElevenLabs voice connectors, paused ads
drafts that only run inside a Launch with an approved budget (ADR-048), real ad numbers as
reported (AdCampaign, ADR-125), and n8n as Jackson's hands (ADR-239).

Keys already in Jaxon-core: ANTHROPIC_API_KEY, UPLOADPOST_API_KEY/USER, RESEND_API_KEY/FROM,
FAL_KEY, ELEVENLABS_API_KEY, YOUTUBE_API_KEY. Missing: Meta Ads (META_ACCESS_TOKEN,
META_AD_ACCOUNT_ID), TikTok Ads, ManyChat, OpusClip.

## Decision
- `marketing_team.py`: the three offers (facts and real links only) and the nine agents,
  each with its job, whether it is AI or automation, the env var names it would use (the
  board shows set / missing, never a value) and what it does by itself when switched on.
  - Make It Command: Steady Ventures; link https://www.makeitcommand.com (its Book a call).
  - Steady Trades University: Steady's own pitch ("a university built for traders... not
    just some Zoom one-on-one session... graded... certificates... the Steady way") and the
    features that exist in the app (Classes 1-5, graded quizzes, practice cards and the
    Replay Trainer, certificates); link the free 15-minute call,
    https://steadytradesuniversity.com/apply?offer=one_on_one.
  - Replay Trainer: practise entries and exits on market replay, scored on execution, not
    profit; free members get one replay day a day; link https://steadytradesuniversity.com.
  - No prices, results, income or win-rate claims. Trading posts end with the risk line.
- Switches: MemoryRecord `marketing_team:switch:<agent>`, OFF with no row. Only the owner
  switches (`POST /tenants/{t}/app/marketing/leg/switch/{agent}`). Clip Cutter and Social
  Poster can't be switched on: the first needs OpusClip, the second posts only on Steady's
  press of Post, never by itself.
- Marketing Lead `plan_week()`: one week of drafts into Preview, once per ISO week
  (titles `Marketing team <week> · <offer> · <piece>`). Per offer: a Facebook post and an
  X post (280 characters: hook, link, risk line), each with an A and a B version; a video
  brief; a DM keyword script (BUILD, CLASS, REPLAY); an ad idea. Plus one Steady Trades
  University newsletter (email draft, `Reply STOP`, `{postal_address}` to fill). Fixed
  templates rotated by week; Claude rewrites any draft when Steady presses Improve.
  - Posts wait for Steady's yes to the exact words and his press of Post.
  - Video briefs, DM scripts and ad ideas are held drafts (`review.held`): Preview refuses
    to approve them as posts and they never ride in the weekly batch. Making a clip costs
    money and stays his press (Make video).
  - The newsletter is an email item: email is never posted by Jackson.
- `POST /tenants/{t}/app/marketing/leg/draft-week`: the Lead once, on Steady's press,
  all pieces, whatever the switches say ("Draft a sample week").
- n8n template `marketing-weekly` (Monday 8 AM, `reaches_people: false`) -> new event
  `marketing.week` -> `marketing_team.weekly()`: nothing unless the Lead is on, then only
  the pieces whose agents are on (Copywriter -> posts, Video Maker -> briefs, DM Setter ->
  DM scripts, Ad Launcher -> ad ideas, Newsletter Sender -> the newsletter).
- Ad Optimizer `optimizer()`: reads reported spend and results of the three offers' ads
  only. Spent $20 or more with no results -> "suggest pausing it (your yes)"; results ->
  cost per result, and the cheapest of two or more named. Jackson's rule, in one constant
  (`CUT_AFTER_CENTS`). It changes nothing. Shown on the board only when switched on.
- `GET /tenants/{t}/app/marketing/leg` and the console card "Marketing team" on Home: the
  agents with their switch, keys, what they need, drafts waiting, approved, posted, and the
  Optimizer's lines. Text only.

## What it will not do
- Post, send, DM, call or spend. Every draft waits for Steady; ads need Meta keys and a
  budget he approves inside a Launch.
- Use a key's value anywhere visible: only whether it is set.
- Claim prices, results, income, win rates or features the apps don't have.

## Sources
- FTC CAN-SPAM guide (postal address, opt-out) and FTC on earnings claims.
- Meta and TikTok financial-services ad policies (trading education needs a policy check
  before any ad).
