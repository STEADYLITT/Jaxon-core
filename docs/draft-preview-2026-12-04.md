# Draft preview, Dec 4 2026: every draft Jackson can post or send, rated

Nothing here has been posted, sent or charged.

**Read this first: what this file can and can't show.** The live drafts are stored in the
live database behind your login, and I have no access to it from here. So this file has:

- the **exact fixed wording** Jackson uses for each draft (word for word from the code);
- the **instructions** Jackson gives Claude when Claude writes or rewrites a draft (the
  live words can differ from the template, within those rules);
- my **honest rating**, and a **rewrite** wherever the wording is weak or risky.

The new **Preview before posting** page (next PR) has a **Download all drafts** button.
It gives you this same file filled with the real live text, links and A/B versions.

## The big problem: the STU drafts were written for the wrong audience

Jackson's instructions for the **7 STU posts** (Track A) and the **week-plan "tip"
post** described Steady Trades University as "online trade lessons" for "tradespeople and
people starting a trade", meaning construction trades. STU is stock trading education.
Whatever Claude wrote from that is aimed at the wrong people.

**Verdict: reject all 7 STU posts.** The fix (ADR-160) does this for you on the next
deploy:

- it holds the 7 old drafts (they can't be posted);
- it writes a new week aimed at people learning to trade, in your voice, with the risk
  line.

The new weekly "What to say today" set had the same mistake. I fixed it before it ever went live.

## New rules for every draft (ADR-160)

These are checked by code on every draft and again when you press Post. They are also
given to Claude in every prompt.

- No hype or guru talk: "secret strategy", "holy grail", "game changer", "beat the market".
- No get-rich language: "get rich", "millionaire", "easy money", "financial freedom".
- No fake urgency: "act now", "hurry", "last chance", "3 spots left", "don't miss out". A
  real end date from your own codes is fine.
- No income, profit or win-rate claims: "make $500 a day", "quit your job", "90% win rate",
  "can't lose", "grow your account".
- Your voice: plain, direct, one trader talking to another. Teach one concrete thing
  (price action, an entry or exit, risk, sticking to the plan). Members are scored on
  execution, not profit.
- STU posts and emails end with this line, added by code: *Education only, not financial
  advice. Trading involves risk of loss.*

Rating key: **OK** = fine as is · **FIX** = usable after the rewrite shown · **REJECT** =
don't post.

---

## 1. STU week of posts (Track A): 7 posts, Facebook

- **Link:** your real Whop checkout link if Jackson found one. Otherwise the marked
  placeholder `[CHECKOUT LINK: PLACEHOLDER until Steady says where people buy]`, and Post
  is refused while it's there.
- **A/B:** yes, every post has a version B.
- **What Claude was told (old, wrong):** "one a day for a week, each a different useful
  trade tip or problem, for tradespeople and people starting a trade … offer: Steady
  Trades University (online trade lessons)".
- **Rating: REJECT all 7** (wrong audience; no risk line).
- **New instructions (ADR-160):** "one a day for a week, each a different useful lesson
  (read price action, plan an entry or exit, size the risk, stick to the plan, review on
  replay), then the invitation to join. Education only." Plus your voice and the rules
  above.
- **Example of what a new post should look like (A):**
  > Where are you wrong on this trade?
  >
  > Before you click buy, mark the price that proves you wrong and put your stop there.
  > Then practise it on replay until it's automatic. That's what we drill inside Steady
  > Trades University.
  >
  > Join the lessons here: {your checkout link}
  >
  > Education only, not financial advice. Trading involves risk of loss.

## 2. Weekend promo posts (BLACKFRIDAY / REPLAY1), 3 posts

These are set to **Instagram with no image or video, so Instagram will refuse them**.
Switch them to Facebook, or attach an image first. They have no link; they say "on Whop".
A/B: yes.

**2a. Countdown.** Fixed text:
> {codes} ends {date}. If you've been thinking about joining Steady Trades University,
> this is the week to do it. Questions? Ask here and a person will answer.

- **Rating: FIX.** It's honest (the date is real), but "this is the week to do it" is mild
  pressure, it teaches nothing, and "a person will answer" sounds like a call centre.
- **Rewrite:**
  > BLACKFRIDAY / REPLAY1 ends {date}. If you've been meaning to practise your entries and
  > exits on replay instead of live money, Steady Trades University is open on Whop.
  > Questions? Ask here and I'll answer.
  >
  > Education only, not financial advice. Trading involves risk of loss.

**2b. Last day.** Fixed text:
> Last day for {codes}: it ends tonight ({date}). Join Steady Trades University on Whop
> before it closes.

- **Rating: FIX.** The deadline is real, so it's allowed, but the post is only pressure.
- **Rewrite:**
  > {codes} ends tonight ({date}). Inside: price-action lessons and replay practice where
  > you're scored on execution, not profit. It's on Whop if you want in.
  >
  > Education only, not financial advice. Trading involves risk of loss.

**2c. After.** Fixed text:
> Thank you to everyone who joined Steady Trades University this weekend. The codes have
> ended; new members, welcome! Your first step is pinned in the community.

- **Rating: OK, if true.** Jackson can't check that "your first step is pinned" is true.
  Pin it first, or cut that sentence.

## 3. Offer push (BLACKFRIDAY / REPLAY1): 2 emails and 1 community post

These are never sent by Jackson, because Whop gives Jackson no member emails. You send
them from Whop. The subject lines are fixed; the bodies may be rewritten by Claude. A/B:
yes.

**3a. To lapsed members.**
- Subject: `Come back to Steady Trades University: {codes} ends {date}`
- Body:
  > Hi,
  >
  > You were part of Steady Trades University before. Until {date}, the code(s) {codes}
  > work(s) on Whop if you'd like to come back.
  >
  > If now isn't the right time, no problem: reply STOP and we won't email about it again.
- **Rating: OK.** Plain and honest. **Add** your business postal address at the bottom
  (US email law requires it) and the risk line.

**3b. To active members, "gift for a friend".**
- Subject: `Thank you, and a gift for a friend: {codes} until {date}`
- Body:
  > Hi,
  >
  > Thank you for being a member of Steady Trades University. If a friend has been
  > thinking about joining, {codes} works on Whop until {date}.
  >
  > Reply STOP to stop these emails.
- **Rating: OK.** Add your postal address.

**3c. Community post.**
> {codes} on Whop until {date}. If you've been waiting to join Steady Trades University,
> this is the week. Questions? Ask here and a person will answer.

- **Rating: FIX.** Same as 2a; use that rewrite.

## 4. Week plan (today's actions): 1 post and up to 3 messages a day

These are never sent or posted by Jackson; you copy them. The post is a topic picked by
weekday. **Version B is written but never shown to you.** That's wasted cost, and the
Preview page will show it.

- **Post:** `Steady Trades University: {topic}. Members, reply below.` Topics:

| Day | Old topic | Rating | New topic (ADR-160) |
|---|---|---|---|
| Mon | "member win or question of the week" | **REJECT.** A "member win" in trading reads as a profit claim. | "question of the week: ask members what they want to practise next" |
| Tue | "behind the scenes: what members get inside" | OK | same |
| Wed | "one practical trade tip from the course" | **REJECT** (wrong audience) | "one price-action or execution lesson from the course (education only)" |
| Thu | "answer a common question from the community" | OK | same |
| Fri | "what's coming next week inside the community" | OK | same |
| Sat | "weekend recap: real numbers (members, new joiners)" | OK. Member counts only, never P&L. | same |
| Sun | "Sunday planning: one task members can do this week" | OK | same |

- **Renewal DM:** "Hi! Your Steady Trades University access renews soon. If anything isn't
  working for you, reply and a person will help before then." **OK** (say "I" instead of
  "a person").
- **Check-in DM:** "Hi, welcome to Steady Trades University! How are your first days going?
  Reply with one question and we'll answer it." **OK.**
- **Comeback DM:** "Hi, it's been a while since you were in Steady Trades University.
  Here's what's new inside; if you'd like to come back, reply and we'll help. Reply STOP
  to stop these." **FIX.** "Here's what's new inside" promises a list that isn't there.
  Add one real new thing, or cut the sentence.

## 5. What to say today (new, ships with ADR-157; not live yet)

3 posts, 2 DMs and 1 email a week, each with A and B. Fixed **before** it went live: the
right audience, your voice and the risk line on the posts and the email. The email ends
with "Reply STOP and we won't email you again." DMs are copied by you; Jackson sends
nothing. **Rating: OK after the fix.** You approve each one on Home, and the Preview
page shows all of them.

## 6. Track B (the new-idea test): 3 posts plus a landing page

- **Facebook posts:** 3, with A/B, about the Shopify digital product Jackson picked. The
  instructions already ban income claims, guarantees, ratings, "best", financial-results
  claims and fake scarcity. The new hype rules now apply too.
- **Link:** the placeholder until the Shopify product is published, and Post is refused
  until then.
- **Rating: can't rate from here.** The words depend on the idea Jackson picked, which is
  in the live database. Open the Preview page.
- **Landing page:** a Netlify **draft** preview (unlisted; not published to a domain). The
  buy box says "CHECKOUT: PLACEHOLDER". Note: Jackson creates this preview without asking.
  The Preview PR makes it ask first.

## 7. After a real sale: thank-you and welcome emails (sent by Resend after your yes)

- **Thank-you:** "Hi {first name}, Thank you for buying {product} ({amount}). Your receipt
  is in your Whop account. If anything isn't right, just reply to this email and a person
  will help." **OK.**
- **Welcome:** "Hi {first name}, Welcome to {product}! You can open everything from your
  Whop dashboard (whop.com/hub). If a community is included, your access is given
  automatically once your Discord or Telegram is linked in Whop. Reply here with any
  question." **OK if** the Discord/Telegram auto-access is really on in Whop. Check once.

## 8. Other places Jackson can draft

- **Shopify product text:** OK. Plain, no prices, no claims.
- **Invoice reminders:** OK, but the approval card doesn't show the email text. The
  Preview PR fixes that.
- **Discord/Telegram announcements, the promo bot and Reddit posts:** the approval card
  shows only the first 120 characters (Reddit: only the title). Inside an active Launch
  they need no per-post yes. The Preview PR shows the full text and asks per post.

## 9. Videos, voice-overs and images

- **Files in the repository:** none (only screenshots of the app).
- **What Jackson can make:**
  - an 8-second fal.ai video from a draft's text (about $1.20 each, from the "Make 8s
    video" button);
  - an ElevenLabs voice-over (API only; there is no button).
  - It can't make images.
- **Can you watch them today? No.** The console only says "has video"; there is no player.
- **Paid generation without a per-clip yes:** outside a Launch, each clip asks first. Inside
  an active Launch with budget left, the Launch counts as the yes. The Preview PR changes
  this: every clip shows its script and cost, waits for your yes before anything is paid,
  and waits again for you to watch it before it can be posted.
- **What exists in the live app right now:** I can't see it from here. A clip exists only
  if someone pressed "Make 8s video" and approved the spend. The Preview page lists every
  generated clip and voice-over, with a player and whether it's approved.
