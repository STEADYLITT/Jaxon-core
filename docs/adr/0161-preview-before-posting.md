# ADR-161: Preview before posting

## Context
Steady wants to see exactly what Jackson would post before anything goes out. Before this:
- the Posts card showed only part of a draft and hid version B;
- **Post now** approved and posted in one press, and its confirm showed only the channel and
  title;
- a generated clip could not be watched (the console only said "has video");
- inside an active Launch, the Launch counted as the yes for paid fal.ai video and
  ElevenLabs voice;
- the "Make 8s video" button asked nothing and used a new key on every press;
- a Venture plan's `social_post` step wrote and posted in one go.

## Decision
- **New page, More → Preview before posting.** It is the first link in More's jump list,
  and a Home card links to it.
  - Every waiting draft is shown as it would look on its platform: a Facebook post, an
    Instagram caption plus the media it needs, a TikTok caption plus the video it needs.
  - Each draft shows its business, character count against the platform limit, the exact
    link and whether it is a placeholder, A/B (the other version is shown in full), and
    every house rule (ADR-160) passed or failed.
  - Media plays in place: a `<video>` player for fal.ai clips and an `<audio>` player for
    ElevenLabs voice-overs (fetched with the sign-in token). The CSP gains `media-src
    'self' blob: https://*.fal.media https://fal.media`.
  - Emails, DMs and paid-media asks waiting in Approvals are listed with their full text.
  - A list of every clip and voice-over, approved or not.
  - **Download all drafts (.md)**: the same as one markdown file.
- **Buttons:**
  - **Approve**: the yes is for the exact words shown (a hash of the text). Version B can be
    approved instead. A draft with a clip can't be approved until Steady says he watched it.
  - **Edit text**: his words, checked against the same rules; any yes is cleared.
  - **Reject, and why**: the reason is saved as a memory (`draft_rejected`). Jackson's next
    drafts get the reasons in their prompt (`drafting.write`, Make it better).
  - **Make it better: <instruction>**: Jackson rewrites the draft under the rules (Steady's
    voice, links kept, no hype; the risk line added by code for trading).
    - The worker may never change a draft's words or approve one (database grants), so the
      rewrite comes back as a suggestion with **Use this version**.
    - Any earlier yes is cleared.
    - A rewrite that breaks the rules is dropped, and the reason is shown.
- **Post requires the Preview yes for the current words.** Otherwise `POST
  /content/{id}/post` refuses with 409 `preview_first`. Any later change to the words, by
  Steady or by Jackson, clears it.
  - On Home, a draft without the yes shows **Look first (Preview)** instead of **Post
    now**.
  - **Post now** shows the full text once more ("Last look") before it goes.
  - A global stop is checked first (423).
- **Paid media always asks, with the script:**
  - A Launch no longer covers `ugc_video` or `ai_voice` spend.
  - The video ask shows the platform, the script, a storyboard (one shot per sentence, with
    timings) and the cost. The voice ask shows the voice and the script.
  - Every video prompt starts with safety rules: no real person's face or likeness, no
    money, P&L or account screens, and no on-screen claims of wins or income.
  - "Make 8s video" asks first and uses one stable key per draft, so a second press doesn't
    order a second clip.
- **Venture `social_post` steps only draft.** The post waits in Preview.

## Not changed
Nothing is posted, sent or charged by this change. There are no new tables or migrations
and no Railway changes. These still need their own pass (next PR):
- Discord, Telegram and Reddit posts inside a Launch;
- CRM campaigns;
- ads;
- the Track B Netlify draft;
- invoice reminder text on the card.

## Tests
`tests/test_preview.py` (11):
- the rendering (platform, count, link and placeholder, A/B, rules, media needed), the
  export and the Home count;
- Post refused without the yes, with a wrong hash, after an edit and after a hidden
  change;
- a hyped edit is saved but can't be approved;
- version B approved instead;
- reject and why saved and fed to the next prompt;
- Make it better (clean and hyped);
- a clip needs watching first;
- the CSP;
- desktop and phone UI (Home card → Preview → approve, the clip's "did you watch", reject
  and why, Post now's last look).

The existing tests that pressed Post now approve in Preview first. `test_video` now shows
that a clip inside a Launch still asks, with the script and storyboard. Screenshots:
`docs/console-shots/161-preview/`.
