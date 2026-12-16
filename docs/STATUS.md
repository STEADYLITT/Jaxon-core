# Jackson OS: status

_Last updated: 16 December 2026: the Jarvis board is the first screen, nothing starts without Run it, and the Command Center and money lanes are on it (ADR-240 revision). Earlier, 15 December: Jackson as CEO, one board, and hands that check themselves (ADR-240), and n8n as his hands (ADR-239). Earlier, 12 December: Real Estate gives a verdict, BUY / PASS / MAYBE, for every deal and finds the comps itself (ADR-227, ADR-228). Earlier, 11 December: the Deal Finder reads the sheriff sale lists and the investor portal shows what's ready to present (ADR-221). Earlier, 10 December (later): approvals are jobs (ADR-217), the setup wizard (ADR-218), approve once per launch with weekly Preview batches (ADR-219), the City feels alive (ADR-220). Earlier on 10 December: Idea to Launch (ADR-215) and the AI influencer pilot (ADR-216). Before that, 8 December: target market is south-central PA (ADR-214); fixed-return funding (ADR-213); the Jackson sourcing service fee (ADR-212); Real Estate is Home (ADR-210)._

## Dec 15: n8n is Jackson's hands (ADR-239)

- **Built, not live yet:** Jackson installs its own n8n workflows (switched off) and you turn each on. Six are ready: Facebook/Instagram seller leads to the Lead Hub, Google Sheet rows to the Lead Hub, Gmail to Signal tickets, Steady University sign-ups to the CRM, BIDYARD contractor applications to the CRM (a hosted form), and workflow errors to the City.
- **Tested against a real n8n (local):** the sign-up address, the BIDYARD form and the error alert each went n8n to Jackson's hook to the CRM or the City. The Facebook, Sheets and Gmail ones need your accounts connected in n8n first.
- **Nothing sends:** n8n only records into Jackson; messages still go through Preview and Approvals.
- **Needs your yes:** running n8n adds about $6 to $8 a month on Railway (ESTIMATE from measured memory). Steps in docs/N8N.md.


## Dec 16: the Jarvis board (ADR-240 revision)

- **New: the CEO board opens first** and fits one screen: live counts, a brain map with Jackson at the center and his agents around him (pulses only for real jobs), Ask and Talk, the one thing to decide, and the jobs running now. Tabs below it: Today (mission and scoreboard), Money lanes, Agents, Brain, Everything. Every number is a real row.
- **Changed: nothing starts by itself.** When a launch's setup is green it waits for your **Run it** tap on the board, which shows its caps, what it does, who it contacts, how it makes money and when it stops.
- **New: money lanes.** Real-estate sellers first (leads through contract), then Steady University, then your other businesses.
- **Needs from you:** `BATCHDATA_API_TOKEN` in Railway (owner lookup) and your mailing address typed once (required on every cold email). `UNSUBSCRIBE_SECRET` gets set when this ships.

## Dec 15: Jackson as CEO, one board (ADR-240)

- **New: the CEO tab.** It shows Jackson's ranked pitches ("Hey Steady, ...") with BEST / GOOD / SKIP from the scan's own odds, and real-estate BUYs. Each running business shows as a workflow (Idea -> Hands -> Approved -> Running -> Results) with the agents doing the work and the real numbers. It also lists everything Jackson still needs from you, once each, and every hand LIVE / MOCK / ERROR. It refreshes every 30 seconds. It is read-only.
- **Fixed: approve, then nothing happens.** The Dec 11 EXECUTE launch waited for Done taps on setup rows whose keys were already in Railway. Jackson now checks those rows himself every 10 minutes (read-only) and starts the launch when the last one is green. Rows only you can do (an account, a link) still wait for you.
- **Fixed: unreadable logs.** Every request printed about 60 lines of "Logging error". Real errors show again.
## For Sunday (Dec 12): find the deal, give the verdict (ADR-227, ADR-228)

- **Live:** every lead and typed address gets one line: `BUY: <address> - ARV $X, rehab $Y (estimate), max offer $Z, profit about $P (confidence). Comps: ...`, or `PASS: <reason>`, or `MAYBE: <exactly what's missing>`. Home's **Today's best deals** shows the top 5 BUYs; **Send to investor** shows a preview (and runs her protected-return check) and sends only when you press **Approve and send**.
- **Live:** you never type ARV or rehab. Comps come from free county sale records in Philadelphia, York and Adams, and from RentCast everywhere else once it's connected. Rehab is Jackson's ESTIMATE by size and scope. A sheriff sale's judgment is shown as a lien, never as the price: for those, the max offer is the most to bid.
- **Live:** any address works ("4109 gettysburg rd"): the Census Bureau's free geocoder fills in the town, county, state and ZIP, and the 422 error is gone.
- **Fixed:** "RentCast didn't answer (HTTPStatusError)" hid the real error. Now the Deal Desk shows RentCast's code and cause (wrong key, no API plan, billing, limit, unknown address), a settings problem stops the run after one lookup and the leads are retried, and **Test RentCast** (one lookup) shows the answer on demand.
- **Overnight pass (ADR-230):** every screen (Home, Real estate, More, Approvals, Ideas, Jobs, Spend) was opened on desktop and phone with real-estate rows: no errors, no sideways scrolling. 11 confusing bits fixed: counts that didn't add up, SHOUTING sheriff addresses, a Dauphin MAYBE that falsely said "the daily run does it", a cut-off reason, "No deal is ready to send" under two BUY cards, a "type the ARV" hint, and a first-sale step that said "the posts are out" when none were.
- **More BUY / PASS, fewer MAYBE (ADR-231):** a York lead whose own size isn't on the county record is sized like its sold comps (their median). Every number says "size assumed", and confidence is always low. Also fixed: Adams prices that ignore size were shown as "high confidence".
- **Likely outbid (ADR-232):** when the lender is owed more than Jackson's max offer, the BUY line says "you'll likely be outbid" and Home ranks it below deals you can win.
- **Sale date counts (ADR-233):** a sheriff lead whose sale date has passed is a PASS that says how to bring it back (type the postponed date). A BUY now ends with when the sale is, e.g. "Sheriff sale Dec 20, 2026 (in 8 days)."
- **Needs a key from you:** the Dauphin, Cumberland and Franklin sheriff leads stay MAYBE until RentCast works (those counties don't publish sale prices for free). In Railway set `RENTCAST_API_KEY` (pasted with no quotes, from an account with an active API plan) and `RENTCAST_MONTHLY_CALLS` (the plan's included lookups). The free plan has 50 lookups a month, too few for 212 leads; Growth is $199/month for 5,000 lookups ($0.03 each after, per ADR-226). Then press Test RentCast on the Deal Desk.

## Dec 11: Jackson finds sheriff-sale deals; the portal shows what's ready (ADR-221)

**What it does:**
- **Find deals now** in the Lead Hub reads the sheriff's public sale list for Dauphin, Cumberland and Franklin: the next two sale dates, active and postponed sales only. Each becomes a lead with the case number, the defendant as printed, the address, the parcel number, the judgment, the sale date and the handbill link.
- Cancelled sales are counted, not added. One you already had is named so you can dismiss it.
- **Find automatically once a day** (off until you turn it on) makes the daily pipeline run read first.
- York, Lancaster and Perry stay paste-only: their lists aren't in a form Jackson can read. The finder says so.
- **Work this lead** opens the lead's property record (comps, ARV, rehab), then the Deal Desk as before.
- The Deal Desk's **Investor portal** box lists **Ready to present** (fixed-return terms, numbers filled, gate passed) and **Not ready for her yet** (with what's missing). Presenting is still your tap.

**Not live until you merge and deploy.** The portal API itself is still MOCK until the two Railway variables are set. Wiring the Base44 app: `docs/runbooks/investor-portal-base44.md`.

**Honest limits:** sheriff leads outside Philadelphia have no ARV until Akeem's comps are pasted or paid property data is turned on (needs your cap). The judgment is not a price. Tests use a made-up county page; the parser was also checked against a real Dauphin page by hand, and that page was not saved in the repository.


## Dec 10 (later): approvals do something, one step at a time, approve once (ADR-217 to 220)
- **Every approval is a real job** (ADR-217). Approving anything (an idea, a Launch, a
  launch plan, a Preview yes, the week's posts, an agent, a pivot, a DM's words, a campaign,
  an inbox approval) queues a job the worker picks up, and a chip shows **Queued, Running,
  Done or Failed** with the reason. If no worker picks it up within 10 minutes it says so
  ("check Health"). Approving an idea (EXECUTE) also starts its Launch Plan and setup.
- **Setup wizard** (ADR-218): one step at a time, "Setup 2 of 6": the one site, the exact
  link, numbered steps, and the Railway variable name to paste the key under (Copy button,
  set / not set). Done → Jackson checks → next. At the last green step: **"Building your
  business now. Check back tomorrow."** and the daily loop's first job is queued.
- **Approve once** (ADR-219): one standing approval per launch (scope, caps, rules: AI label,
  #ad, no income or testimonial claims, no finance/medical/politics). It can be given before
  setup is done. **Preview → "This week, in one tap"** approves the whole week; each post is
  queued for its own day. Exceptions stay with you, with the reason: email, DMs and replies,
  held drafts, PLACEHOLDER links, a clip to watch, anything that fails the rules. Spend over a
  cap and money/account changes still come to the inbox. The morning brief adds **WHAT RAN
  (last 24 hours, real jobs)**.
- **City** (ADR-220, still behind the City flag): real events send the agent across the
  street to Jackson's tower with a memo or medal; a new approval pops up as a memo; your yes
  sends a runner from the tower to the building doing the work. Max 10 walkers (4 on phones),
  none with reduced motion or "Motion: calm". No event, no movement.
- MOCK vs LIVE: jobs, wizard checks, weekly batches and the City are LIVE against real rows.
  Posting stays MOCK until Upload-Post is connected (the batch says so). The influencer's
  daily drafts are MOCK until the Claude key is set (as before).

## Dec 10: Idea to Launch + the AI influencer pilot (ADR-215, ADR-216)
Home, under "Other businesses": **IDEAS: GIVE JACKSON AN IDEA**.
- **Build it**: type an idea. Jackson answers on one page with a Launch Plan (what he builds
  and runs, daily loop, cost a month and per unit as ESTIMATES, risks, platform rules with
  sources, kill rule) and a Needs List (every login, key and purchase with why, URL, plan,
  cost, numbered steps, and the exact Railway variable name).
- **Jackson, find me an idea**: starts the existing sourced scan; "Plan it" on any idea.
- **Done** on a row runs a read-only check (spends nothing): Verified, or a plain-English
  reason and the fix. Keys never go in the app or chat: rows only say "set / not set".
- When every required row is Verified, one approval card (scope, daily and monthly caps, what
  goes live first). Approve once: an active Launch with your caps and **no auto-posting**;
  every post waits for Preview. Morning brief and Home show each plan's next step.
- **First idea seeded: AI influencer pilot.** Niche: home cleaning and organization gadgets
  (#CleanTok), picked over pets and kitchen with sources. Character "Juni Sweep" (working
  name), stylized AI, says she's AI in every video. 30-day calendar, 5 products to test,
  5 scripts that pass the new guardrails, pipeline ESTIMATE $0.85–1.30 a video, $50–74 a
  month; proposed caps $3/day, $75/month.
- **Guardrails** for AI characters in content review: affiliate disclosure on promo posts,
  no "I use/own/tried" claims, no income claims, no testimonials or ratings, no explicit
  content (on top of AI disclosure, no impersonation, no real likeness).
- MOCK vs LIVE: nothing is LIVE until its row's check passes. Printify isn't checked (no
  connector); Amazon is format only.

## Dec 8: your target market, south-central PA (ADR-214)
Six counties are now the default everywhere in real estate: **Cumberland** (Mechanicsburg,
Camp Hill, Shippensburg), **Dauphin** (Harrisburg), **Perry**, **York**, **Lancaster** and
**Franklin** (Chambersburg).
- **Lead Hub**
  - Each lead shows its county, miles to Harrisburg and price band, each with where it
    came from.
  - "Rank" sorts by score, by distance or by price band. Target counties always come first.
  - A county you don't type is filled from the ZIP.
- **Source checklist** (Lead Hub, "Target counties and source checklist")
  - 6 counties × 6 sources: sheriff sale, tax claim/upset sale, delinquent tax, probate,
    code violations, lis pendens via the Prothonotary.
  - Each has the official link and how to get the list (PDF or HTML to copy and paste,
    search-only, or call or ask).
  - **All 33 links are UNVERIFIED.** The build machine couldn't open the county sites, so
    they were found by search. Open each one and press Confirm.
  - Perry has almost nothing online. No county publishes a code-violation list: ask each
    borough's codes office.
- **Price bands**
  - Type a ZIP's median sale price (from Akeem's MLS) to set its neighborhood band.
  - Until then, the band is the lead's own ARV or list price, and it says so.
- **Analyzer**
  - The county comes from the ZIP, and the county list starts with your six.
  - The annual-tax line links the county's tax lookup page.
  - Lancaster City's transfer-tax split is shown with its source. Other municipal rates
    weren't confirmed, so it uses 1% + 1% until you type the real one.
- **Daily run and morning brief**
  - Both count leads per target county. The run traces closest-to-Harrisburg first.
  - The brief shows the three closest leads and how many links you've confirmed.
- Still paste-based and MOCK for paid data. Nothing is scraped, no lead or comp is made
  up, and nothing is sent, called, mailed or bought.

## Dec 8: fixed-return funding and the protected return gate (ADR-213)

**The model now:**
- She puts **F** into escrow: the price line (purchase, rehab, buffer) **plus** the Jackson sourcing service fee. These are always two lines, never blended, for example $150,000 + $5,000 = $155,000.
- At **purchase closing**, escrow releases the fee to your service company and the rest buys and rehabs the house.
- At the **sale closing** she gets **F x (1 + r)**, whatever the house sells for. You keep everything above that and cover any shortfall.

Steady's example: $155,000 in, 15% → **$178,250** back, $23,250 her profit.

**The hard rule: PROTECTED or BLOCKED.** Every deal is checked against a worst case:
- the sale comes in 15% under the ARV;
- rehab runs 20% over (her buffer pays first);
- it takes 90 days;
- after the sale costs, her payout plus a 5% cushion must still be covered.

All four numbers are defaults you can change in the funding settings. A deal can't loosen them.
- **PROTECTED** shows how much room is left.
- **BLOCKED** shows how much it falls short, and the deal:
  - has no investor memo;
  - has no "Present to investor" button;
  - can't be shared to her portal (and disappears from it if it was there);
  - can't take her yes.

  Nothing overrides it: lower the price, the return, the fee or the rehab until it passes. Every deal shows the **largest fee that still passes**. Manual entry and address intake show the gate too, and the log keeps the numbers it used.

**Example 12 Market St** ($100k purchase, $40k rehab, $10k buffer, $5k fee, 15%, ARV $240k):
- worst-case sale net $190,260;
- PROTECTED with $12,010 of room;
- the largest fee that passes is $8,550.

**What she sees** (memo and portal): what she funds, the price line, the fee line, her return %, the amount returned, the expected return date and the status. She also sees:
- the fee terms, the refund policy and the security;
- the fee release (with its date once you confirm it);
- any request for more money;
- her payouts.

She never sees the ARV, comps, sale price or your profit. Those are in the new **Team memo** (owner/admin only), with:
- the team margin (sale net − her payout);
- the breakeven sale price;
- the −5/−10/−15% table;
- the overrun;
- the yearly-rate flag (36%).

**On each deal's Money panel:**
- **Fee earned:** at purchase closing (the default), on approval + escrow, or on analysis.
- **Refund policy:** yes, no or partial %.
- **Fee charged if there's no deal:** $0 by default.
- **Security:** a recorded mortgage (recommended) or an unsecured note.
- **A documents list.** It includes her signed escrow instructions with the fee release at purchase closing.
- **Ask her for more money:** amount and reason. She approves in the portal, and it then earns the same return.

**On the ledger:**
- "Funds confirmed in escrow" and "fee released at purchase closing" wait as PENDING until an owner or admin confirms them.
- Payouts and rollovers keep her principal and her return apart. A rollover shows on both deals.

**Notes for Akeem, not gates:**
- Lending/securities treatment of a fixed return depends on the state and the structure.
- Licensing of the sourcing fee: confirm with Akeem.

Nothing was sent, posted or charged.

## Dec 8: the fee is the Jackson sourcing service fee (ADR-212)

**What changed:** the fee on our structure is now named the **Jackson sourcing service fee** everywhere: the Deal Desk, the memo, the Money panel, the agreement draft, the portal and the checklist.
- **What it is:** what your service company charges the investor for using Jackson to find and analyze deals she buys herself. No contract is assigned or sold to her. It is not a brokerage commission and nothing about it goes through Akeem's brokerage. "Paid via licensed brokerage" is gone, and so are the "brokerage keeps %" box and the "fee to the brokerage" ledger line.
- **Still a line item off the top**, shown to her up front. Its size varies per deal: the schedule (10% of the spread, $5k floor, $20k cap) or your own number on the deal.
- **You fill these on each deal's Money panel:**
  - **Fee payee:** your service company. It is blank until you type it, for example Steady Ventures LLC or P&A Enterprise.
  - **Investor entity:** as it appears on the agreement. Blank shows [INVESTOR LLC], and no real name is built in.
  - **Fee earned when:** on analysis delivered, on investor approval, or at purchase closing (the default since ADR-213).
  - **Refund policy** if the purchase never closes (ADR-213: yes / no / partial).

  All of it shows in the agreement draft.
- **One small note, not a gate:** "Licensing treatment of a per-deal sourcing fee depends on how it is structured; confirm with Akeem."
- **Wholesaling a find to another buyer** (assigning the contract) is a separate flow that goes through Akeem. The Act 52 note now shows only on those deals.

Nothing was sent, posted or charged.

## Dec 8: Jackson finds the deals, your investor LLC is buyer #1 (ADR-211)

**What it does:** press **Wholesale** on any deal in the Deal Desk:
- **Two price views side by side.**
  - **Jackson:** contract price to the seller, the fee and the spread (ARV − contract − rehab), with the fee as a % of the spread.
  - **Buyer:** all-in cost including the fee, ARV, rehab, profit, ROI and her return %.
- **THIN FLIP** shows when the fee eats too much of the spread (over 25%) or leaves the buyer too little.
- **Your BUY BOX** (on the Deal Desk): counties, price and ARV ranges, most rehab, least ROI, property types. Each deal shows whether it fits, what misses and what isn't known.
- **Other buyers:** if a deal misses your box, it lists the other cash buyers on your list who fit, so it can go to them (through Akeem). Your fund is never the limit.
- **Flags on every deal and in the memo:**
  - **Related party:** the fee, who receives it (your service company, ADR-212) and a related-party disclosure line for your lawyer.
  - **Licensing:** a small note to confirm with Akeem (ADR-212). On deals Akeem wholesales to another buyer: Act 52 applies.
  - **Fee split:** shows NOT AGREED until you record it.
- **Every seller draft now says we contract with the right to assign:** letters, texts, call scripts, postcards, the email and the seller page. Each has a bracket for your lawyer.
- **The pipeline board adds the wholesaler's stages:** lead → analyzed → skip traced → contacted → seller conversation → offer → under contract → assigned/closed to a buyer → rehab → sold. You can now log "Assigned / closed to a buyer".

Nothing was sent, offered, assigned or charged.

## Dec 8: Real Estate is your Home; the City is hidden, not deleted (ADR-210)

**What changed:**
- **Home opens on REAL ESTATE:** property intake, the morning brief, the Flip Deal Desk and the Lead Hub come first. STU and the other businesses follow under **OTHER BUSINESSES**.
- **The City is hidden by default.** Nothing was deleted: tick **Show City views** in the Views card at the bottom of Home and the City links come back. `/city` still opens.
- **Marketing is $0 until you type a budget.** No $50k is assumed anywhere: not in the brief, the funnel plan, the tracker or the memo. With $0, the plan says start with the free sources (Lead Hub lists, driving for dollars, the funnel page).
- **Optional: fund marketing from Jackson sourcing service fees.** Type a % in the marketing tracker (default 0). Once a deal is under contract or later, that % of its fee shows as marketing money. It is an estimate until the fee is actually paid at closing.

Nothing was sent, posted or charged.

## Dec 7: Real Estate Team, phase 2 (one PR per piece)

Jackson works as a real estate team that buys houses. Every send or call still goes through your approvals. Nothing is bought, sent, called or mailed without your yes.

- **Daily pipeline and stage board (ADR-197)**
  - **Where:** a Home card right after the morning brief.
  - **Columns (13):** Leads in → Unique → Analyzed → Scored 50+ → Skip traced → Passed compliance → Outreach queued → Approved → Sent → Replied → Appointments → Offers → Contracts.
  - **Numbers:** real counts and real money spent per stage. $0 everywhere until a paid step runs.
  - **What the daily run does** (once a day when you open Home, or press Run): free steps only.
    - public comps (Philadelphia);
    - re-score;
    - put up to 5 hot leads on the manual trace queue;
    - draft up to 10 letters into Preview for owners with a mailing address of record.
  - **Logging outcomes:** you or Akeem record sent, replied, appointment, offer, contract or dead per lead.
  - **Global Stop** stops the run.
  - **Screenshots:** `docs/console-shots/197-re-pipeline/`.
- **Paid data: BatchData skip trace and comps, inside your cap (ADR-198)**
  - **Where:** a section in the Lead Hub.
  - **MOCK until you add the keys:** `BATCHDATA_API_TOKEN` and `BATCHDATA_CENTS_PER_RECORD` in Railway. Then only you (the owner) set two caps:
    - a per-run cap;
    - a hard daily cap.
  - **No cap, no lookups.**
  - **Each run:**
    - shows records × price first;
    - must fit both caps;
    - goes to Approvals: skip trace asks first for the personal-data yes, then for the spend yes.
  - **Spend:** lands in the ledger and on the pipeline board, with the cost per record.
  - **Do-Not-Call flags:**
    - numbers BatchData marks as Do-Not-Call or litigator are kept and marked "listed";
    - every other number stays "unknown" until the compliance scrub.
  - **Free fallback:** the manual public-record checklist.
  - **Screenshots:** `docs/console-shots/198-re-data/`.
- **Compliance gate for every outbound (ADR-199)**
  - **Where:** a panel in the Lead Hub, plus "Gate" buttons on each traced contact for letter, email, text, call and AI call. A blocked check says exactly why.
  - **What it checks:**
    - Global Stop;
    - opt-outs (the internal suppression list);
    - National and PA Do-Not-Call checked in the last 31 days;
    - 8 a.m. to 9 p.m. in their time zone;
    - texts: a written-consent record and your 10DLC/A2P attestation;
    - email: CAN-SPAM postal address and unsubscribe link;
    - scripts must say who is calling;
    - the Act 52 placeholder when you wholesale;
    - AI calls: consent plus a lawyer's review (the FCC treats AI voices as artificial voice).
  - **Opt-outs:** "stop", "don't call", "remove me" or the Opt out button suppress that person on every channel at once, for good.
  - **Registry:** the Do-Not-Call registry adapter is MOCK until you have registry access.
  - **Log:** every decision is in the audit log, with no phone numbers or emails stored.
  - **Screenshots:** `docs/console-shots/199-re-gate/`.
- **Seller email through Resend (ADR-200)**
  - **Where:** "Seller email (Resend)" in the Lead Hub.
  - **How:** write one email (a default is filled in), set a daily cap and a campaign cap, press Prepare. Every traced owner with an email goes through the compliance gate; anyone who fails is listed with the reason. Nothing is sent.
  - **Your yes:** read every prepared email, then press "Approve and send". Jackson sends at most your daily cap per day and checks the gate again right before each email. "Cancel campaign" stops it.
  - **Board:** prepared emails show as Outreach queued, approved ones as Approved, each sent email as Sent on its lead.
  - **Replies:** paste a reply and press Log reply. "Stop" or "unsubscribe" suppresses them everywhere; anything else moves the lead to Replied.
  - **MOCK until you add:** `RESEND_API_KEY`, `RESEND_FROM` (sending), `UNSUBSCRIBE_SECRET`, `PUBLIC_BASE_URL` (unsubscribe links), `RESEND_WEBHOOK_SECRET` (bounces and complaints). Also type your mailing address once (sales kit card).
  - **Screenshots:** `docs/console-shots/200-re-email/`.
- **Call sheet; texts and AI calls through Twilio (ADR-201)**
  - **Where:** "Call sheet" in the Lead Hub.
  - **Call sheet:** owners with a phone, ranked: callbacks due first, then the best leads. Each row shows the property facts, the script, objection answers, and whether the call gate passes right now. "Dial" shows only when it passes; otherwise it says why not.
  - **Log every call:** no answer, voicemail, not interested, call back (with a time), interested, appointment, wrong number, do not call. "Do not call" opts them out everywhere. Calls feed the pipeline board.
  - **Texts and AI calls:** off until you (the owner) switch each on with a per-day cap. Each one needs the exact words, passes the gate when asked and again before it goes, and waits in Approvals showing who (name and last 4 digits), what (the words) and when.
  - **AI calls:** only with written consent and your lawyer's review recorded (the FCC treats AI voices as artificial voice). Cold consumers: a person dials, or send a letter.
  - **MOCK until you add:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, and finish 10DLC/A2P registration (then record it in the gate panel).
  - **Screenshots:** `docs/console-shots/201-re-calls/`.
- **Direct mail: letters and postcards (ADR-202)**
  - **Where:** "Direct mail" in the Lead Hub.
  - **How:** pick letter or postcard, type your name, company and phone, press "Make mail batch". Every traced owner with a mailing address goes through the gate for mail; anyone who fails is listed with the reason. Mail needs no consent, so it is the default for cold owners.
  - **Your yes:** every piece waits in Preview. Download the CSV and mail the approved pieces yourself (or through a mail vendor). Then press "Mark mailed" and type what one piece really cost. Only approved pieces are marked; they show as Sent on the board with that cost.
  - **Opt-outs:** an opt-out now also blocks mail to that owner's mailing address.
  - **No vendor connected:** Jackson never prints or mails.
  - **Screenshots:** `docs/console-shots/202-re-mail/`.
- **Seller marketing: live form, instant follow-up, money only after a yes (ADR-203)**
  - **Where:** "Seller marketing" in the Lead Hub.
  - **The form:** off until you (the owner) turn it on with your company and phone. Then the landing page is live at a long private link, and its form really works. Each seller who fills it in becomes a Lead Hub lead ("Seller form") with their consent record: whether they ticked the text box, when and how.
  - **Instant follow-up:** the first text (only if they ticked the box) and email go into Preview at once, filled in. Tick "Queue the first text at once" and Jackson also asks to send it; it still needs texts on, the gate (DNC check, consent, A2P, 8 a.m.-9 p.m.) and your yes.
  - **Small tests from the money you enter (none is assumed; $0 until you type a budget or a % of Jackson sourcing service fees):** for each test (mail, Google search ads, Facebook/Instagram, driving for dollars, opted-in calls), "Ask for a yes" with an amount and what it buys. Refused over the test's round-1 budget, over what's left, or once a test hits its kill rule. Each ask waits in Approvals. Jackson buys nothing: you pay, then "Record what I paid", up to what you approved.
  - **Screenshots:** `docs/console-shots/203-re-funnel/`.
- **Real Estate outcomes dashboard (ADR-204)**
  - **Where:** "REAL ESTATE OUTCOMES" on Home, under the pipeline.
  - **What it shows:** leads, contacted, replied, appointments, offers, contracts and deals closed, each with the % of the step before; money spent (pipeline steps plus marketing you recorded) and the cost per lead, contact, appointment, contract and closed deal; reply rate by channel; which lists bring replies and contracts; the last 8 weeks; her $250k fund.
  - **Real numbers only:** each lead counts once per stage. A cost per X stays "—" until X is at least 1. Closed deals and profit come from deals you marked sold with actuals on the Deal Desk. Today everything reads 0.
  - **Screenshots:** `docs/console-shots/204-re-outcomes/`.
- **Real Estate Team agents + "make it real" checklist (ADR-205)**
  - **Where:** "REAL ESTATE TEAM" on Home, after the Lead Hub.
  - **Agents:** Deal Finder, Skip Tracer, Analyst, Outreach, Call Coach and Closer / TC, proposed as drafts in the Agent Factory. Approve each card in More → Proposed agents; nothing runs until you do and its sandbox test passes. They only draft; every send, call, purchase and signature still waits for your yes.
  - **Make it real:** every key, account and registration, who does it and a rough cost, with what's already done. Jackson only checks whether each variable is set (names, never values); you tick the ones it can't see (DNC registry, the lawyer, the mail vendor). Written version: `docs/RE-MAKE-IT-REAL.md`.
  - **Screenshots:** `docs/console-shots/205-re-team/`.

## Dec 8: the investor portal API (ADR-209)

**What it does:** the investor's Base44 portal can now read the deals you choose to **Share with portal**. She sees only her side: what she funds, the Jackson sourcing service fee (what it is, shown up front), her flat return, her payout, the timeline and the downside table. She can answer yes or no and report money she sent. Her report waits in the Deal Desk under **Investor portal** until you check the bank and press "It's in the bank"; only then does it hit the ledger.

**MOCK until you set two Railway variables (names only):** `INVESTOR_PORTAL_TOKEN` (a long random string; give the same one to the Base44 app) and `INVESTOR_PORTAL_TENANT_ID` (your workspace id).

## Dec 8: the money on each deal (ADR-208)

**What it does:** press **Money** on a deal in the Deal Desk:
- **Split:** her payout, your service company (the fee payee, ADR-212), LLC 2 (the sale side), and what Steady and Akeem each get. Ownership is 50/50 until you change it, and the split shows NOT AGREED until you tick that everyone agreed.
- **Tax set-aside** per person: an estimate, not tax advice.
- **Refi-hold:** keep the house and refinance instead of selling.
- **Ledger:** one account per deal with a running balance and a CSV for your CPA.
- **Investor agreement DRAFT** for your lawyer.

On your example: the service company $10,000, LLC 2 $51,600 after selling costs, $30,800 each.

**Still yours to fill:** the lender's rate, rent and taxes for the refi; your real tax brackets (the 24% is a placeholder); every bracket in the agreement.

## Dec 8: the investor waterfall (ADR-207)

**What it does:** the Flip Deal Desk now defaults to **our structure**:
- She funds purchase + rehab + the Jackson sourcing service fee. The fee comes off the top.
- At the sale, she gets her money back plus a flat return %.

Your example matches exactly: $150,000 funded, $140,000 buys and rehabs, a $172,500 payout to her, and $77,500 to the team before selling/holding costs. Each deal shows:
- the fee (suggested at 10% of the spread, $5k floor and $20k cap, or your own number), as % of her money and % of the spread;
- her flat return and what it is as a yearly rate (15% over 60 days ≈ 91%, flagged very high);
- team profit after selling and holding costs;
- the sale price where she is still paid in full;
- a −5/−10/−15% table showing what your personal guarantee would owe;
- a +15% rehab overrun line;
- a 60-day stage plan with the FITS 60 DAYS check, and 45/60/90/120-day sensitivity;
- a solver grid of team profit by fee × return %.

Set your own defaults under "Fee schedule and return tiers". The memo lists every cost, the fee and the downside table, all as projected. Deal Desk committed money includes the fee.

**For your lawyer:** the fee note is marked [LAWYER-VERIFY] (PA licensing, Act 52, Akeem's license). The guarantee wording stays a placeholder.

## Dec 8: property intake (ADR-206), Steady's priority today

**What it does:** on Home, **Property intake**: type one address or paste a list. Each property gets facts, comps (with source and date), an ARV range with confidence, a rehab estimate, timeline, the 70% max offer, an inspector/contractor checklist and "what we still need". Upload photos, PDFs and notes per property; press **Draft the scope from the photos** for a room-by-room scope with cost ranges labelled ESTIMATE FROM PHOTOS ONLY, plus what an inspector must check. Download a one-page report, send it to the Deal Desk, group several properties under one seller, and enter a deal by hand (source: manual).

**MOCK / limited:** live comps only in Philadelphia (free city records). Everywhere else says "MOCK: comps are manual" until you or Akeem paste sold comps with a source. The photo scope needs the Claude key already on Railway; without it, it says MOCK and shows no numbers. Nothing paid is called, nothing sent.

## Morning summary for Steady (Dec 8): real estate in Jackson

**In one line:** Jackson now has a full real-estate side on Home: a morning brief, a lead hub that takes any list, the address-first analyzer, manual skip tracing, seller outreach drafts, a wholesale desk and the flip deal desk with your fund tracker. Nothing was posted, sent, called, mailed, bid, bought or charged, and no Railway setting or paid key was added.

**What exists (Home, top to bottom):**
1. **Real Estate This Morning**: what to do first today, from your real data.
2. **Flip Deal Desk**: type an address; Philadelphia gets public sold comps with links, everywhere gets PA closing/transfer-tax/holding defaults; low/base/high, 70% rule, profit, ROI, the investor's projected return; investor memo (download/Preview, guarantee left for your lawyer); pipeline Found → Sold; the fund tracker and a marketing line that stays $0 until you type a budget (ADR-210); seller-lead landing page and follow-up drafts; PA lead source steps for Akeem.
3. **Real Estate Lead Hub**: paste or upload any list (MLS export, sheriff, tax, foreclosure, probate, code, absentee, driving for dollars). Duplicates merge, leads are scored and ranked, sheriff sales this week are listed, 17 PA county guides point at the official pages.
   - Under it: **Skip trace** (free public-record checklist, contacts with source, DNC and consent flags), **Outreach drafts** (letters, texts, call scripts that follow the DNC/consent rules) and **Wholesale** (buyers, matching, assignment fee vs double close, deal packet).

**What is MOCK or limited:**
- BatchData (skip trace and comps by API): MOCK, no key. It returns no one.
- Comps: only Philadelphia (the city's free records). Other counties need your or Akeem's ARV.
- County guides were checked from search results because the build sandbox couldn't open county sites; each says "confirm on the page".
- Every legal line (Act 52 disclosures, opt-out, TCPA, the memo's guarantee) is a [BRACKET] marked **have a lawyer verify**. Wholesale packets are INTERNAL ONLY until you record a PA licensee.

**Your first three steps this morning:**
1. When the money lands, type it in the Deal Desk fund. Marketing stays $0 until you type a budget (or a % of Jackson sourcing service fees).
2. Paste a list into the Lead Hub: this week's sheriff-sale list for your county, or Akeem's MLS export.
3. Type ARV and rehab on the top lead, or press "Find public comps" for Philadelphia leads.

**Needs your yes (none added; costs not verified, so check pricing):**

| Service | What it adds | Keys (names only) | Cost |
|---|---|---|---|
| BatchData skip trace | owner phones and emails by API | `BATCHDATA_API_TOKEN`, `BATCHDATA_CENTS_PER_RECORD` | per matched record, by plan: check pricing |
| BatchData property search (or ATTOM) | sold comps in every PA county | same key | per record, by plan: check pricing |
| FTC Do-Not-Call registry account | required before any cold call | none (an account) | first few area codes free, more per area code: check pricing |
| Twilio (or another SMS provider) | texts to people who gave written consent | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | per message plus 10DLC registration: check pricing |
| Direct mail vendor | mail the letters at volume | the vendor's API key | per piece: check pricing |
| Ads, only from a budget you enter | traffic to the landing page | existing ad connectors | your test budgets from the funnel plan |
| PA real estate lawyer | Act 52, TCPA, guarantee and outreach wording | none | their fee |

## Dec 7: Flip Deal Desk (Pennsylvania fix-and-flip), Steady's priority

Research and drafts only: nothing is offered, sent, called, bought or charged. BatchData stays MOCK. Every number is Steady's or Akeem's own estimate; Jackson never invents comps, ARVs or prices.

- **Deal analyzer (ADR-186)**: Home, "Flip Deal Desk" card. Type a property's numbers. Jackson shows the max offer by the 70% rule and profit-first, the total cost, projected profit, ROI, and the investor's return % (profit split or interest + points, plus annualized). It flags thin or losing deals and blank costs. Deals are saved with history.
- **Address first (ADR-190)**: on the same card, type an address and press "Look it up". Jackson fills ARV, rehab and months into the form (all editable) and shows low / base / high cases.
  - In Philadelphia, the ARV comes from sold comps found in the city's free property records, each with a link. Anywhere else, Jackson says it found no comps and leaves ARV for you to type.
  - Rehab comes from cosmetic / mid / heavy $/sqft rates you can change, with a line-item split.
  - Pennsylvania-aware: county, transfer tax (Philadelphia 4.578% since July 2025; elsewhere 2% unless you type your municipality's rate), and closing, selling and holding defaults you can change. Type the annual property tax from the county assessment page.
  - Everything is labelled "ESTIMATE, verify with Akeem's comps and a contractor bid".
- **Investor deal memo (ADR-187)**: each saved deal has "Download memo" and "Memo to Preview". The memo is one page: the address, her money in and terms, the numbers, her projected return %, the rehab scope, the timeline, risks, what-ifs (ARV 10% lower, rehab 20% over, 3 months longer), how she gets repaid, and Yes/No. Her return is always called "projected". The personal-guarantee section is a marked `[LAWYER-APPROVED GUARANTEE WORDING]` spot for your lawyer's exact words. It ends with "not a promise of any return". You send it yourself.
- **Deal pipeline + investor fund (ADR-188)**: on the same card. Deals sit in Found → Analyzing → Offer made → Under contract → Rehab → Listed → Sold (or Passed). Record her yes or no, the money committed (only after her yes) and the actual prices. The fund tracker shows made available, committed and available, from what you enter only. Type her $250k once to start it.
  - The fund shows made available, committed, deployed, available and returned to her. All are $0 until you enter them; her money is only counted after you record her yes.
  - A separate **marketing budget** line ($0 until you enter one; ADR-210): you enter the budget and record each spend after you pay it. Jackson never spends.
- **Pennsylvania lead sources for Akeem (ADR-189)**: seven public sources, each with exact next steps, a caution and its source link: MLS saved searches, sheriff sales (Philadelphia/Bid4Assets, Allegheny), Tax Claim Bureau upset/judicial/repository lists, probate estate notices, code violations (OpenDataPhilly, WPRDC, Right-to-Know), driving for dollars, and licensed wholesalers (Act 52). "Mark done today" for each. A lead inbox takes pasted addresses or a CSV export, and "Analyze" puts one in the form for your own estimates.
- **Seller-lead funnel (ADR-191)**, drafts only, on the same card:
  - a "we buy houses" landing page draft to download: noindex, PA-careful wording, no false claims, with [BRACKETS] for what only you, Akeem or his broker can confirm;
  - a lead form with an unchecked, optional text-consent box;
  - 3 follow-up texts and 3 emails that go to Preview, which Jackson refuses to send;
  - a test plan sized to the budget you enter (ADR-210: $0 by default; 20% across five small tests, the rest held in reserve), with kill and scale rules built from your profit per deal. Record spend with the test name and type in leads, appointments and contracts, and each test shows KEEP TESTING, KILL, WATCH or SCALE.
  - Nothing is published, sent or spent.
- **Real Estate Lead Hub (ADR-192)**: a new card on Home. Paste or upload any list (Akeem's MLS export, sheriff sale, tax sale, foreclosure / lis pendens, probate, code violations, absentee owners, driving-for-dollars notes). The same house on two lists merges into one lead. Each lead is scored out of 100 (deal math, how many distress lists, sale date soon, data known; the rule is printed) and the best ten show first.
  - Type ARV and rehab on a lead and the analyzer runs. In Philadelphia, "Find public comps" proposes an ARV from the city's sold records, with links. "Open in Deal Desk" fills the analyzer.
  - "Sheriff sales this week" from any calendar you paste.
  - County source guides for 17 PA counties: sheriff page, tax claim bureau, legal journal, wills, assessment, deeds, dockets, with the next click. Official pages only; confirm on the page.
  - Nothing is scraped, looked up about a person, called, mailed or bid. Screenshots: `docs/console-shots/192-re-hub/`.
- **Skip trace, manual and free (ADR-193)**: "Trace owner" on any hub lead puts it on a queue under the hub.
  - Each lead gets a checklist of public records with the official links: assessment (owner and mailing address), Recorder of Deeds, court dockets, Register of Wills, tax claim and legal notices. The right one goes first (wills for probate, dockets for foreclosure).
  - Record what you found and where (required). Add contacts only from a record, with the source.
  - Each contact has a Do-Not-Call flag (with the date checked) and text consent. Jackson shows Mail / Call / Text OK or NO: calls only after a DNC check in the last 31 days, texts only with written consent. "Have a lawyer verify" is on the rules.
  - BatchData is **MOCK** (no key): it returns no one. With a key, each paid lookup still waits for your yes in Approvals with the cost first. Screenshots: `docs/console-shots/193-skip-trace/`.
- **Seller outreach drafts (ADR-194)**: letters, texts and call scripts for nine lead types (probate, foreclosure, sheriff, tax, code, absentee, driving for dollars, MLS, any owner), under the hub.
  - "Letter draft" on any lead, to "Property Owner". On a traced contact: Letter (needs a mailing address), Call script (needs a DNC check in the last 31 days), Text draft (also needs written consent). Jackson refuses the rest and says why.
  - Honest wording: a cash offer is usually less than listing; foreclosure letters point to free HUD counselors; no "highest price", "guaranteed" or "stop foreclosure". MLS homes: listing agent only.
  - Act 52, opt-out and TCPA lines are [BRACKETS] marked **have a lawyer verify**. Drafts go to Preview; Jackson never calls, texts or mails. Screenshots: `docs/console-shots/194-outreach/`.
- **Wholesale (ADR-195)**: a "Wholesale" button on each hub lead and a section under the hub.
  - **Buyers list**: investors you know who agreed to get deals, with their counties, ZIPs, max price, max rehab, min beds and strategy. No public sign-up page is published.
  - **Matching**: each buyer shows FITS or NO, with what fits, what misses and what's unknown.
  - **Fee calculator**: your contract price, the end buyer's 70% max, the room under it, your fee (blank = half the room), the buyer's projected profit with PA defaults, and assignment vs double close (the second closing's costs).
  - **Deal packet**: download or Preview. **INTERNAL ONLY** until you record a PA licensee (Act 52: marketing or assigning a contract needs a license). Disclosures are brackets marked have a lawyer verify. Screenshots: `docs/console-shots/195-wholesale/`.
- **Real Estate This Morning (ADR-196)**: the first real-estate card on Home. New leads, best five deals, sheriff sales this week, pipeline by stage, trace queue, drafts waiting, fund and marketing ($0 until entered), and up to six "Do next" items from your real data. "Needs your yes" lists the paid services, with keys and costs; none is added. Screenshots: `docs/console-shots/196-re-brief/`.

## Dec 5 (overnight, running log)

**In one line:** All 7 items on tonight's list are built and tested. Home now opens with **Overnight** (what Jackson did, what it spent, the one thing for you), then **Jackson's top pick today**. Posts have a version B, agents are one-tap cards, keys can't reach the logs, and the phone layout is fixed. Nothing was posted, sent, charged or published, and no Railway setting was changed.

**Your one thing this morning:** open Home. The Overnight card's "The one thing for you" line says it and links straight there.

### Dec 5, second queue: the road to the first real sale

- **Sales are seen without the webhook (ADR-155):** while `WHOP_WEBHOOK_SECRET` isn't set, Jackson asks Whop for new sales **every 15 minutes** instead of once a day. Each sale is counted once, even if the webhook sees it too later. A fresh one lights up Home and the City and starts the receipt check and thank-you/welcome drafts, just like a webhook sale. Home's "Do this next" box and More → First sale say "Sales are checked every 15 min until the webhook is set. Last checked N min ago." The live `/health` now says how sales arrive. Set the secret and sales become instant again. Screenshots: `docs/console-shots/155-sales-check/`.
- **More opens on the first sale; on a phone the next step comes first (ADR-156):** Tapping More always lands on the first-sale page, with one-tap links under it to Approvals, Connections, Payments, Whop webhook, Proposed agents and Global Stop. On a phone, Home now opens with the single "Do this next" step at the very top (shown once). Desktop Home is unchanged. Screenshots: `docs/console-shots/156-landing/`.
- **What to say this week for STU (ADR-157):** Once a week Jackson writes 3 posts, 2 DMs and 1 email for Steady Trades University from real Whop and lead data. Each has a version A and a version B and the real checkout link (or the marked PLACEHOLDER). The DMs go to real groups: newest leads, then lapsed members, then members renewing this week, then new members. Your names show only to you. If there is no one yet, it says so. Home has a new **What to say today** card with today's post and each DM and the email. Press **Approve A**, **Approve B** or **Reject**. That approves the words only and copies them for you; nothing is sent by Jackson. Posts still go out only with Post. The next set is queued a week later; **Write a fresh set now** does it at once. Screenshots: `docs/console-shots/157-say-today/`.
- **Track B pivot after 7 days with no sale (ADR-158):** On day 8 of a new-idea test with no real sale, Jackson drafts one pivot proposal and Home shows **Track B: pivot?** with four choices. **New price:** about 40% lower; Jackson rewrites the unposted drafts and you change the Shopify draft price. **New hook:** the drafts switch to their version B. **New idea:** this test stops now and the next best idea starts with a fresh 14 days and $20. **Keep going:** nothing changes. A price or hook change does not restart the clock: the stop rule still stops the test on day 15 with no sale, or at $20. Changed drafts need your Post again. Nothing is posted, sent or charged. Screenshots: `docs/console-shots/158-pivot/`.
- **The City shows your first real sale (ADR-159):** The first sale that Whop, Shopify or Stripe verifies opens a full-screen **FIRST REAL SALE** card in the City with the real amount, where it was verified and when, plus confetti and a gold ring at the plaza. There is no sound. Tap it to close it. If you open the City within a day of that sale, you see it once; after that a small "First real sale: $X" badge stays at the top. TEST sales, manual entries and old sales found by a backfill never set it off. Screenshots: `docs/console-shots/159-first-sale/`.
- **Draft rules: no hype, your voice, trading-safe (ADR-160):** Every draft is now checked by code, and again when you press Post. Anything with hype, get-rich talk, fake urgency, or income, profit or win-rate claims is refused or replaced with the plain version. STU posts and emails end with "Education only, not financial advice. Trading involves risk of loss.", added by code. **Bug fixed:** Jackson had described STU as lessons for construction tradespeople, so the 7 STU posts it drafted were for the wrong audience. On the next deploy those 7 are held (they can't be posted) and a new week is drafted for people learning to trade. Every draft is rated, with rewrites, in `docs/draft-preview-2026-12-04.md`.
- **Steady Ventures founder-led pilot (ADR-164):** a new Home card right under the Reality test. **You (or your buddy) call 20 to 30 local businesses a day for 14 days** with one offer, the AI missed-call follow-up bundle (text-back, booking, review requests). The price is an ESTIMATE: you set it. Pick the city on the card. The niche is HVAC and plumbing unless you change it. **Find leads** pulls public Google Maps listings, scored best-first with the reason, after your yes on the cost (about $0.50). Each lead has buttons (Answered, Interested, Consult booked, Demo sent, Closed, Do not call) that feed a call tracker of real numbers, plus +1 buttons. **Draft demo** puts a free branded demo with their name in Preview: you send it, Jackson never does. The card also has the one-page script with 7 objection answers (downloadable), the demo checklist, and your warm lead **Britney Worthington** (interested, DM sent; status only). Stop rule: **14 days or 200 calls with no booked consult = change the offer.** Rep onboarding, commissions and training show as "Later" until the pilot closes one paid deal. Screenshots: `docs/console-shots/164-pilot/`.
- **Preview is checked at the moment of posting (ADR-163):** the Schedule button and the posting job itself now refuse anything you haven't approved word-for-word in Preview, even inside a Launch. Email is never sent by Jackson. Not changed yet: Reddit, Discord/Telegram and email-list posting inside a Launch. They only run if you tick them in a Launch: leave them unticked until they go through Preview too.
- **Reddit, Discord and Telegram posts wait in Preview too (ADR-165):** inside a Launch, a plan's Reddit post, Discord/Telegram announcement and the pinned community welcome used to go straight out. Now each is a draft in **Preview** first, and nothing goes out until you approve those exact words and press **Post**. The promo bot only posts words you approved in Preview; new or changed words make one draft and the bot waits. Reddit tracking (1 day, 7 days) starts when the post really went out. Email lists: nothing to gate, Jackson never sends email.
- **Invoice reminders show the exact email (ADR-166):** before an overdue-invoice reminder goes out, your yes now shows who it goes to, the subject and every word, and it always asks. An audit of every other way Jackson can send something found no other gap.
- **Preview says where a community post goes (ADR-167):** Reddit, Discord and Telegram drafts in Preview now show **Goes to:**. For example: r/learnprogramming, #welcome on Discord (pinned), or the Telegram chat (every bot run). Screenshots: `docs/console-shots/167-where/`.
- **Campaigns wait for your approve press, even in a Launch (ADR-168):** an email, SMS or call campaign goes out only after you review its prepared messages and press approve. A Launch that names the list is no longer enough, and the database refuses it too. Bounces and complaints still count toward the Launch's stop rules.
- **Announcements show every word before your yes (ADR-169):** the approval for a Discord or Telegram announcement from the Community page used to show only the first 120 characters. It now shows the whole message.
- **Refund approvals show the whole reason (ADR-170):** the approval used to cut the customer's reason at 200 characters. It now shows every word, plus one line saying what your yes does: the refund is only marked approved, and you issue the money in Whop or Stripe.
- **Publish approvals say what goes live (ADR-171):** approving a Shopify product now shows its name and price. A course shows its price, its Whop checkout link (or that there isn't one yet) and its pages. A site shows its address and its pages. Before, each showed only an id.
- **Approval text is never cut silently (ADR-172):** approvals used to keep only the first 5,000 characters. An email to a big group lists everyone first, so its own words could be cut off. Approvals now keep the whole text. In the rare case it's still too long, the approval says so plainly.
- **The City's list shows one line per approval (ADR-173):** on a phone, the City's list and its ticker now show only the first line of each approval ("email to 300 members…") instead of the whole email. Open the inbox to read every word and approve.
- **Jarvis names approvals by their first line (ADR-174):** Jarvis's "waiting on you" list and a run's "why it was allowed" line now show an approval's first line, instead of cutting it at 90 or 120 characters.
- **Ad test plans per offer (ADR-175):** the missed-call bundle, custom builds and the AI sales coach each have a Wojo-style plan: 12 creatives, a paused $70 test, kill and scale rules, judged on booked consults. Round 1 (12 drafts) waits in Preview, held, and launching is its own yes. The Home "sales kit" card shows them and downloads the plans.
- **Custom-build proposal template (ADR-176):** a scope-and-proposal draft (scope, out of scope, done means, timeline, price, changes, ownership, next step). Every amount is [PRICE] for Steady to write; client and project names can be typed in. Download it from the Home sales kit card. Nothing is sent, signed or charged.
- **Demo portfolio page (ADR-177):** four slots on the Home sales kit card for Steady's Base44 demos (name, https link, one line). Every card says DEMO and "Not a client project; no results are claimed." Text that reads as a result or a client (%, $, revenue, testimonial, "our client"…) is refused. Empty slots stay placeholders. The page downloads as a noindex draft; nothing is published.
- **Consult kit (ADR-178):** a 15-minute consult question sheet whose answers feed each proposal section, and three follow-up emails (same day, day 3, day 8) as Preview drafts that Steady sends himself. Amounts stay [PRICE]; Jackson never sends email. Both are on the Home sales kit card.
- **Offer page shows the demos (ADR-179):** the downloadable offer page lists the demos Steady filled in, in their own section, each marked DEMO with the "not a client project" line. They stay separate from the real-build placeholders.
- **This-week card asks for the demos (ADR-180):** until all four Base44 demos are filled in, Home's "What Jackson would do this week" shows "Fill in your Base44 demos on the sales kit card (N of 4 done)" as one of your items.
- **Cold emails for every offer (ADR-181):** custom builds and the AI sales coach now each have a 3-email sequence (days 1, 3, 8), like the missed-call bundle: one real detail, free 15-minute consult, postal address and opt-out, no prices or results. Six drafts wait in Preview from the sales kit card; you load them into Instantly yourself.
- **Objection answers (ADR-182):** six answers each for custom builds and the AI sales coach (the missed-call ones are in the pilot script). No numbers, results or prices; each ends at the free consult. Download from the sales kit card.
- **Posts for every offer (ADR-183):** 8 Facebook post drafts (4 each for custom builds and the AI sales coach, one per ad-test angle) wait in Preview from the sales kit card. They need the real booking link and your yes before anything goes out.
- **Booking link, pasted once (ADR-184)**: one field on the Home sales kit card. Saving fills Steady's booking placeholder in every unposted Steady Ventures draft (posts, held ad creatives, emails) and the site and demos pages. Changed drafts need his yes in Preview again; held stays held; prospects' demo links untouched. Nothing posted or sent.
- **Mailing address, typed once (ADR-185)**: under the booking link on the sales kit card. Fills `{postal_address}` (required in every sales email) in all unposted Steady Ventures email drafts, now and later. Changed drafts need his yes again. Nothing sent.
- **Marketing mode (ADR-162):** Home now shows **What Jackson would do this week** (Steady Ventures first), the **Steady Ventures 14-day plan** (booked calls, paid projects, posts out, drafts waiting: real counts, plus the success metric and the stop rule) and **Switch on Steady Sales Team** (real zeros and an 8-step checklist). Ideas holds three plans with their cost: Steady Ventures ($70 ad test, needs your yes), the Replay trainer, and classes plus the webinar. Each plan has its offers (prices are ESTIMATES), funnel, calendar, 10 hooks, 3 funnels, ad tests, lead magnets, Instantly email drafts and the ad-policy rules. The first 3 posts and 3 Instantly emails wait in Preview. Posts can't go out until the Atom Labs booking link replaces the placeholder. Jackson never sends the emails. **Download the offer page (draft)** gives you an unpublished one-page site. Screenshots: `docs/console-shots/162-marketing/`.
- **Preview before posting (ADR-161):** More → **Preview before posting**, also linked from Home, shows every draft exactly as it would go out: the platform, the length, the exact link (and whether it's still a placeholder), both A/B versions, every rule it passed or failed, and its clip or voice-over in a real player. **Approve**, **Edit text**, **Reject (and why)** or **Make it better**. Jackson remembers your reasons for the next drafts. **Post only works after you approved those exact words here**, and Post now shows them to you one last time. Paid video and voice always ask first with the script, a shot plan and the cost, even inside a Launch. A clip can't be approved until you've watched it. **Download all drafts** gives you the whole set as one file. Screenshots: `docs/console-shots/161-preview/`.
- **Build fix (Dec 4):** A library released today (opentelemetry-api 1.46.0) broke FastAPI: every request in a fresh build failed with a TypeError. It is now held below 1.46 in `services/api/pyproject.toml`, so a fresh Railway build keeps working.

- **Walk up to a desk (ADR-144):** In the City, walk into a building's door and you stay walking, now inside its floor among the real agents' desks. Walk up to a desk and a card shows that agent and its current task. Press **E** or tap the card to open its screen. Walk out the front to get back on the street. This was the one unfinished City item. Screenshots: `docs/city-shots/144-desk-walk/`.
- **Agent Factory cards (ADR-145):** Every proposed agent now has a card in plain words: what it would do, what it costs (your real average when there is one, otherwise marked ESTIMATE, about 4¢ a run today), the risk (low or medium, with why), and anything stopping it (for example a tool you haven't granted). **Approve is one tap.** Jackson tests it in the sandbox first and only switches it on if the test passes and nothing blocks it. Where: Console → More → Proposed agents, and the City's Agent Factory. Screenshots: `docs/city-shots/145-proposals/`.
- **Top pick today (ADR-146):** The daily scan now looks for an idea in every business line and gives each one a small sales test (the offer, the first 3 drafts, 1 real sale in 14 days, under $20, no ads, a stop rule). Home shows **Jackson's top pick today** with why, sources and what blocks it, plus how many of the 11 lines got a sourced idea. The morning email has it too. Screenshots: `docs/console-shots/146-top-pick/`.
- **Better drafts + A/B (ADR-147):** Every STU and Track B post now starts with a short, specific first line, says the offer (and price when known), ends with one clear step and the **real** checkout link (added by Jackson's code, never made up). Each draft has a **version B** with a different angle: open the post on Home, see both, and tap **Use B** to swap (it then needs your Post again). A ✓/✗ list shows hook, offer, call to action, link, length and claims. Weekend posts and offer emails get a B version too. Screenshots: `docs/console-shots/147-ab-drafts/`.
- **Reliability + security pass (ADR-148):** Keys can no longer reach the logs: the request lines that carried the YouTube, Meta and Telegram keys are off, and every log line and saved error now shows only the key's name, like `[redacted: YOUTUBE_API_KEY]`. Firecrawl now retries when it's busy instead of giving up. Starting the Reality test while Global Stop is on now says so in plain words instead of crashing. A new test checks all 19 connectors (time limit, retry when busy, stop on a real refusal) and drills Global Stop on everything added since it was built. The backup check passes. No key was rotated and no Railway setting changed.
- **Overnight report (ADR-149):** Home now opens with **Overnight**: what Jackson finished since 8 PM last night (your time), what failed, drafts written, what went out for real (and MOCK practice, labelled), what it spent on AI, and **the one thing for you**, with a link straight to it. A quiet night just says so. The morning email starts with the same section. Screenshots: `docs/console-shots/149-overnight/`.
- **Phone polish (ADR-150):** On a phone, "No work yet." no longer stacks one word per line, filter chips wrap instead of hiding off the edge, long lists and tables fit, and buttons are easier to tap. In the City's list, the Jarvis orb shrinks to a corner button so it no longer covers the rows. Screenshots: `docs/console-shots/150-mobile/`.
- **Setup cards (ADR-151):** Upload-Post, Resend and both Telegram connections now show a step-by-step card on More → Connections while a key is missing: the exact Railway name with a **Copy name** button, where to get the value (with a link), what it looks like, then Railway → New Variable → paste → Deploy → come back and press **Test**. Names already set show ✓. Screenshots: `docs/console-shots/151-setup-cards/`.
- **TEST sale rehearsal (ADR-152):** More → First sale → **Run a TEST sale** sends a pretend $1.00 sale down the real path: the signature check (if `WHOP_WEBHOOK_SECRET` is set; if not, it tells you a real sale would be refused), the webhook handler, a TEST pop-up on Home and a grey TEST beam in the City. It is marked TEST everywhere and never counts: no payment, no revenue, and the first-sale step stays open. Screenshot: `docs/console-shots/152-rehearsal/`.
- **Weekly review + stop rule enforced (ADR-153):** Ideas now opens with "This week: tried, sold, stop". It lists each test (STU and every new idea) with posts, real sales, $ in and $ out, plus a verdict: keep, running, or stop. The stop rule is enforced every hour: a new idea with no real sale after 14 days, or at the $20 cap, is marked stopped. Its unposted posts are held, posting for it is refused, and it's never picked again. Jackson lists what only you can do (set a Shopify product you published back to draft). New migration `0039_stop_rule`: the worker may change a company's status and nothing else. Screenshot: `docs/console-shots/153-weekly-review/`.
- **Safe to leave running + cost audit (ADR-154):** Home now says in plain words whether it's safe to leave Jackson running. It checks the spend limits, that nothing goes out without your yes, the database safety and backup check, that the worker is keeping up, and failures in the last 24 hours. The audit found two gaps, now fixed: there was no daily AI limit and no per-job limit for ordinary jobs. Defaults: $5 a day (a quarter of the $20 month) and $2 per job. You can change them in Railway with `MODEL_DAILY_BUDGET_USD` and `MODEL_RUN_BUDGET_USD` (optional). Railway's own backup list is something only you can see: Railway → Postgres → Backups. Screenshot: `docs/console-shots/154-safe-to-leave/`.
- **Full crawl, desktop and phone (Dec 5):** Every Console tab and every City panel was opened with real test data, now including tonight's new cards (Overnight, Safe to leave running, This week, the TEST sale button and the setup cards). The TEST sale was pressed from the real page. Result: no errors, no failed calls, no sideways scrolling on a phone. One thing fixed: the weekly review counted all of STU's sales ever, while Home's Reality card counts only sales since the test started, so they disagreed (3 vs 0). Both now count since the test started. The crawl now checks the new cards every time.

### Verification, Dec 4 (checked on the live site, signed out)

Checked against https://jaxon-core-production.up.railway.app. Claude can't sign in (that needs your Clerk login), so everything here was checked without a login. The signed-in part is your 10 steps below.

| What | How it was checked | Result |
|---|---|---|
| The live app is up and on the latest merge | `/health` | ✓ status ok, commit `4c9ecca` (#132 merged), started 07:35 UTC |
| Agent Factory cards (#128, ADR-145) | the live `app.css` has the card styles (`pa45`) | ✓ live |
| Top pick today (#129, ADR-146) | the live `jackson.js` has `pick46` | ✓ live |
| Post drafts with a B version (#130, ADR-147) | the live `jackson.js` has `ab47` | ✓ live |
| Reliability and security pass (#131, ADR-148) | an unsigned call to the Whop webhook | ✓ refused in plain words, no crash |
| Overnight report (#132, ADR-149) | the live `jackson.js` has `night49` | ✓ live |
| Nobody gets in without a login | Home's data asked for without a login | ✓ refused (401) |
| The City loads | `/city` | ✓ 200, bundle `index-wb8YuPWW.js` (the #128 build) |
| Phone polish (#133, ADR-150) | | waiting for its checks, then merge |
| Setup cards, TEST sale, weekly review, safe to leave running (ADR-151 to 154) | | built and tested, merging one at a time after #133 |
| **Found: Whop webhook secret** | the live webhook's own answer | ✗ **`WHOP_WEBHOOK_SECRET` is not set on the live app, so a real Whop sale would be refused.** This is your step 1 below. |

### Verification, Dec 4 (checked in tests, local build, seeded data, fake Whop/Upload-Post/Shopify)

| What | Test | Result |
|---|---|---|
| The whole test suite | every test in `services/api/tests` (crawl run separately) | ✓ 943 passed, 0 failed, in 28 minutes; one harmless warning (an ads field named `copy`) |
| Every Console tab and every City panel, desktop and phone | `test_qa_crawl.py` (now also waits for Overnight, Safe to leave running, This week, the TEST sale button and the setup cards, and presses the TEST sale) | ✓ 4/4, no console errors, no overlaps, screenshots in `docs/console-shots/` |
| Whop webhook, bad signature | `test_first_sale_e2e.py` | ✓ refused (401), nothing counted |
| Whop webhook, good signature, sent twice | same | ✓ counted once ($49), the second says "already recorded" |
| The sale lights up Home and the City | same | ✓ one live event, Home revenue $49, City "revenue today" $49 |
| Draft approved, then Post now (fake Upload-Post) | same | ✓ posted once; pressing Post again is refused |
| Global Stop | same | ✓ Post now refused, the worker runs nothing, no post goes out |
| The $20 test cap | same | ✓ the test is stopped and Post now is refused ("stop rule") |
| The AI money cap | same | ✓ stops the job before any AI call |
| Every Connections Test button, no keys | `test_verify_buttons_connections.py` | ✓ each answers in plain words and names the missing variable; every row says MOCK |
| Every Connections Test button, fake keys | same | ✓ AI, Shopify, social, email and video all test OK |
| Every Connections row on desktop and phone | same | ✓ the mode (LIVE/MOCK/ERROR) is shown; Test works, or is greyed out with "MOCK … needs" |
| Approve, Execute, Reject respond everywhere | `test_console_actions.py` + the Reject tests above | ✓ desktop and phone, with a toast and the list updating |
| **Found and fixed:** the worker couldn't mark a business stopped | the stop-rule test | ✗ → ✓ fixed with migration `0039_stop_rule` (ADR-153 PR) |
| **Found and fixed:** STU sales showed 3 on This week but 0 on Home | the crawl | ✗ → ✓ both now count from when the test started |
| `/health` matches main after each merge | `/health` vs main after each merge | ✓ #133 `57c238d`, #134 `3d6cd55`, #135 `d8a86f4`, #136 `157ada9` all went live; #137 deploying at the time of writing |
| …and from now on, automatically | new `live-check` GitHub check on every merge to main: waits for Railway, then checks `/health` is on that commit, `/city` and `/console` load, Home refuses no login, and an unsigned Whop webhook is refused | ✓ dry-run against the live site passed (it warns while `WHOP_WEBHOOK_SECRET` is missing) |

### Your 10-step signed-in click-through (about 10 minutes, on your phone or computer)

1. **Railway → jackson-api → Variables → New Variable:** `WHOP_WEBHOOK_SECRET`. The value is in Whop → Developer → Webhooks → your Jackson webhook → Secret. Press **Deploy**. This is the only step that changes anything.
2. Open the Console and sign in. **Home** should open with **Overnight** first. Check its "The one thing for you" line and tap its **Go** link.
3. Still on Home, under Overnight: **Safe to leave running?** should say ✓ on each line. Any ✗ line shows its fix.
4. On Home, **Jackson's top pick today**: one idea, with why, sources and what blocks it.
5. Tap a post draft on Home. You should see **version A and B** and the ✓/✗ checklist. Don't press Post unless you mean it.
6. **Ideas** tab: the top card is **This week: tried, sold, stop**. Each test shows keep, running or stop.
7. **More → First sale → Run a TEST sale.** The signature line should be ✓ (after step 1). A TEST pop-up appears, and nothing is counted.
8. **Open the City** from that list. A grey TEST beam fires on the CEO tower. Walk into a building and up to a desk to see that agent's card.
9. **More → Connections:** Upload-Post, Resend and Telegram show their setup cards while a key is missing. **Copy name**, follow the steps, then press **Test**.
10. **More → Proposed agents:** each card says what the agent does, what it costs and its risk. Approve one only if you want it, and it's tested in the sandbox first.

## Dec 4

**In one line:** You never have to guess the next step. Home and the City show one plain instruction, More shows every step to the first real sale with ✓/✗, and each company now says where it takes the money. Nothing was posted, sent, charged or published, and no Railway setting was changed.

**Shipped today:** #122 (Do this next), #123 (Payments), #124 (first-sale check), #125 (run history), #126 (QA fixes). Each has tests, an ADR, and desktop and phone screenshots.

**What only you can do, in order:**
1. Add the Whop webhook secret in Railway, then press **Send a test event** in Whop.
2. Make sure STU's Whop plan is visible. Jackson reads its checkout link from Whop.
3. Connect Upload-Post: set the key in Railway and link one social account.
4. Review the drafts, then press **Post now**. That's your approval.

The first-sale check (More, top) shows which of these are done, from real data.

- **Do this next (ADR-140):** Home starts with ONE instruction for you, in plain words, with a **Go** button to the right place. The City shows the same instruction in a strip at the top. It follows the road to the first sale, in this order:
  1. the Whop webhook secret;
  2. "Send a test event";
  3. STU's Whop plan;
  4. Upload-Post;
  5. press "Post now";
  6. wait for the sale. Track B's steps come after these.

  The instruction changes as soon as a step is done. Screenshots: `docs/console-shots/140-next-action/`.
- **Payments (ADR-141):** More → Connections now has a **Payments** block.
  - It shows the three ways to get paid:
    - Whop: LIVE (STU sells here).
    - Shopify checkout: DRAFT ONLY. A link exists only after you publish the product.
    - Stripe: NOT BUILT.
  - Each company has a **Sells on** picker. Until you choose, Jackson guesses (STU = Whop, the test business = Shopify) and says it's a guess.
  - The pick decides the checkout link in that company's post drafts. With no link, they carry the PLACEHOLDER and can't be posted.
  - A link you typed yourself always wins.

  Screenshots: `docs/console-shots/141-payments/`.
- **First-sale check (ADR-142):** **More** now opens with **First real sale: what's left**. It lists every step between today and the first real sale, in order:
  1. Claude;
  2. the Whop webhook secret;
  3. the Whop test event;
  4. where STU sells;
  5. the real checkout link;
  6. the drafts;
  7. Upload-Post;
  8. your Post-now approval;
  9. the sale.

  Each step shows ✓ or ✗ from real data, who it's for, and a Go link. To get there, press **Every step** under "Do this next" on Home. Screenshots: `docs/console-shots/142-first-sale-check/`.
- **Run history (ADR-143):** In the City, Jarvis → **Second Brain** now has a **Run history** search box. It shows everything Jackson ever did, newest first. Each run has a summary built from its real rows: the outcome, its steps, the result, and any problem or needed yes. Typing a word (for example "netlify") finds every run that mentions it in its goal, company, steps, results or errors. Screenshots: `docs/console-shots/143-run-history/`.
- **QA crawl (Dec 4):** I re-crawled the Console (all 5 tabs plus More) and every City panel (now including the Second Brain), on desktop and phone, with real seeded rows. There were no page errors, no failed API calls and no sideways scrolling. I fixed:
  1. On desktop, the Reality Test card's single track used only half the width. It now uses the full width.
  2. A post blocked by the PLACEHOLDER now tells you to pick where the company sells (More → Payments) or set the link on the card. Before, it only pointed at the card.
  3. On phone, an open City panel half-covered the Walk / List / Replay buttons. They now step aside while a panel is open.
  4. On desktop, the City's "Do this next" strip covered Jarvis's hub orb. It now sits top-left, and it hides while the List is open.

## Morning brief (4 December): what I built overnight

_Final overnight PR (#121): this brief, the key list below, and the `/health` fix._

**In one line:** Connections now tell you exactly what's missing and what breaks without it. Jackson keeps itself moving, remembers what worked, has 15 agents waiting for your yes, can research with Firecrawl, and you can command it from Telegram or Discord. Nothing was posted, sent, charged or published, and no Railway setting was changed.

**Shipped overnight (each PR has tests, an ADR and desktop and phone screenshots):**
| PR | What it does | Live or MOCK |
|---|---|---|
| #117 | **Connections audit (ADR-135).** Every connector shows LIVE/MOCK/ERROR, the exact Railway names it needs, **what breaks without it**, and a working **Test**. Also: Core settings by name only, Jarvis voice status with a **Test voice** button, Resend errors in plain words, and honest file storage (Railway disk; S3 isn't built). | Shows the truth for whatever is set in Railway |
| #118 | **Hands-off patterns (ADR-136).** Every run shows *why* it exists (company › parent command › this one). After a run you approved goes well, its steps are saved as a **playbook** and reused next time. A 15-minute **wakeup** closes stuck runs and reminds you once a day about approvals that are a day old. You can roll an agent back to **any** earlier version. | Works now; no keys needed, no AI cost |
| #119 | **15 proposed agents (ADR-137)** from The Agency in the Agent Factory, plus **Firecrawl** page research (read-only, about 2¢ a call, at most 100 calls a day). | Proposals: shown now (none runs until you approve). Firecrawl: MOCK until `FIRECRAWL_API_KEY` is set |
| #120 | **Talk to Jackson from your phone (ADR-138).** On Telegram (message the bot) or Discord (`/jackson`): send a command, **status** or **stop**. It listens only to you, and approvals stay in the Console. | MOCK until the owner ids are set, then press **Connect** |

**Checked and already there (nothing new needed):**
- **Whop:** every call uses `account_id`, and checkout comes from the plan.
- **Shopify:** Track B's paid orders are read every hour.
- **Task checkout:** two workers can never take the same task.
- **Agent configs:** they keep versions with a passing-test gate.

**Verified vs not verified:**
- **Verified in tests (mocked services):** everything above, including signature checks, Global Stop from chat, caps, and that nothing happens for anyone but you.
- **Verified live:** `/health` showed the new commit after each merge. It now also gives a count of configured connectors (no names, because `/health` is public). Its old fixed text, "none (no external connectors are live)", was wrong.
- **Not verified live:** these need your sign-in or keys, which my build machine can't reach.
  - Anything behind sign-in. My machine can't reach Clerk.
  - The real Firecrawl, Telegram and Discord calls. Their hosts are blocked here, or they need your ids.
  - Whop's docs, which I couldn't open from here.

**Blockers (only you can do these):**
1. **Whop webhook:**
   - add it in Whop, then paste the secret into `WHOP_WEBHOOK_SECRET`;
   - press **Send a test event**.
2. **Create STU's plan in Whop** (visible, with a price), then press **Re-check Whop** on the Reality card. Until then, STU's posts keep a PLACEHOLDER link and can't be posted.
3. **Approve Track B's Shopify DRAFT product** in Approvals. It stays a draft until you publish it.
4. **Pick the post channel.** Facebook works for text. Instagram needs an image or video.
5. **Look at the 15 proposals** in the Agent Factory. Evaluate the ones you want, then approve them.

### FINAL list: every key or variable still needed, most useful first
Paste these into **Railway → Jaxon-core → Variables**. I list names only, never values. Console → More → Connections shows which ones are already set (LIVE) and tests each one. Costs are my **ESTIMATES** from the providers' public plans, so check their price pages before you pay. Nothing is charged by Jackson without your approval.

| # | Railway name(s) | What it unlocks | Human-only step | Cost (ESTIMATE) |
|---|---|---|---|---|
| 1 | `WHOP_WEBHOOK_SECRET` | The first Whop sale lights up Home and the City within seconds (Track A). | In Whop, Developer → Webhooks, add the URL shown on Connections, then copy the secret. | Free |
| 2 | (none: in Whop) | STU's real checkout link goes into the posts. | Create STU's plan in Whop (visible, with a price), then press Re-check. | Whop's fee per sale |
| 3 | `SHOPIFY_*` (already set) + the **read_orders** scope | Track B's real sales are read every hour. | In the Shopify app's settings, add `read_orders` and reinstall the app. | Free |
| 4 | `UPLOADPOST_API_KEY`, `UPLOADPOST_USER` | Approved posts actually go out (Facebook text; Instagram/TikTok need media). | Connect your social accounts inside Upload-Post. | About $16–$40/month |
| 5 | `OWNER_TELEGRAM_ID` (+ `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`) | Command Jackson from Telegram: commands, status, stop. | Get your id from @userinfobot, create the bot with @BotFather, then press **Connect**. | Free |
| 6 | `RESEND_API_KEY` (full access), `RESEND_FROM`, `RESEND_WEBHOOK_SECRET` | Receipts, welcomes and the morning brief by email, plus delivery stats. | Verify your domain at resend.com/domains, and make a full-access key. | Free up to 3,000 emails/month |
| 7 | `FIRECRAWL_API_KEY` | Firecrawl page research for the agents. | Sign up at firecrawl.dev. | Free trial credits, then about $16/month |
| 8 | `ELEVENLABS_API_KEY`, `JARVIS_VOICE_ID` | Jarvis speaks in the City, and voice-overs for clips and courses. | Pick a voice in ElevenLabs and copy its voice ID. | About $5–$22/month |
| 9 | `OWNER_DISCORD_ID`, `DISCORD_APPLICATION_ID`, `DISCORD_PUBLIC_KEY` (+ `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`) | `/jackson` in your Discord server. | Create the app in the Discord Developer Portal, invite the bot with `applications.commands`, press **Connect**, then paste the URL into Interactions Endpoint URL. | Free |
| 10 | `DISCORD_MEMBER_ROLE_ID`, `TELEGRAM_CHAT_ID` | Paying members get their Discord role and Telegram group access automatically. | Create the role and the group. | Free |
| 11 | `APIFY_TOKEN` | Google search, Trends and Maps research (each run asks you first; at most $0.50). | Sign up at apify.com. | Free $5/month of usage, then pay as you go |
| 12 | `META_ACCESS_TOKEN`, `META_AD_ACCOUNT_ID`, `META_PAGE_ID` | Meta ad drafts and ad numbers (spend always needs your yes). | Business Manager → System user token with ads permissions. | Free to connect; ad spend is yours |
| 13 | `TIKTOK_ACCESS_TOKEN`, `TIKTOK_ADVERTISER_ID` | TikTok ad drafts and numbers. | Get app approval in TikTok for Business. | Free to connect; ad spend is yours |
| 14 | `FAL_KEY` | Short video clips for posts. | Sign up at fal.ai. | Pay per second of video (capped per run) |
| 15 | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USERNAME`, `REDDIT_PASSWORD` | Read community rules, plus posts inside a Launch you approved. | Create a "script" app at reddit.com/prefs/apps. | Free |
| 16 | `YOUTUBE_API_KEY`, `YOUTUBE_CHANNEL_IDS` (likely set) / `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | Clip scouting and subscriber numbers. | Google Cloud API key / Twitch dev app. | Free |
| 17 | `NETLIFY_AUTH_TOKEN` | Website and landing-page previews. | Netlify personal access token. | Free tier |
| 18 | `GITHUB_APP_TOKEN`, `GITHUB_OWNER` | The App Factory can create code repos. | A fine-grained token limited to new repos. | Free |
| 19 | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | SMS and calls, with STOP handling. | Buy a number and register A2P. | About $1–2/month per number + per message |
| 20 | `BATCHDATA_API_TOKEN`, `BATCHDATA_CENTS_PER_RECORD` | Real-estate records. | Sign up at batchdata. | Per record |
| 21 | `AMAZON_SP_*` / `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET` | Marketplace product research. | Developer approval from Amazon or eBay. | Free (approval needed) |
| 22 | `LOCAL_MODEL_BASE_URL`, `LOCAL_MODEL_NAME` | A cheaper model for bulk tasks (optional). | Run Ollama or Hermes somewhere reachable. | Your server's cost |
| 23 | `CLIP_PAYOUTS_SOURCE`, `CREATOR_EARNINGS_SOURCE`, `PLATFORM_ANALYTICS` | Clip payout, creator earnings and follower numbers. | Choose the source on Connections. | Free |

**Core settings** (already working if the site loads; listed under Core settings on Connections): `DATABASE_URL`, `AUTH_ISSUER`, `AUTH_JWKS_URL`, `CLERK_PUBLISHABLE_KEY`, `PUBLIC_BASE_URL`, `OWNER_EMAIL`, `OWNER_AUTH_SUBJECT`, `UNSUBSCRIBE_SECRET`, `MODEL_MONTHLY_BUDGET_USD`. Optional ones:
- `CITY_SHARE_SECRET` (share links);
- `AUTH_AUDIENCE` and `AUTH_AUTHORIZED_PARTIES` (lock sign-in to your site);
- `REFUND_LIMIT_USD`;
- `CITY_AGENT_DAILY_LIMIT_USD`;
- `WAKE_SECONDS` (wakeup interval, default 900);
- `FIRECRAWL_DAILY_CALLS`.

**Not needed:** `S3_BUCKET`. S3 storage isn't built, and files stay on the Railway disk.


## Morning brief (2 December)

**Choices I made while you were away** (you said not to wait for answers):
- **Whop, final word (your third message):** STU has never sold on Whop. Selling starts now, so **0 members and $0 is correct today**. The Whop tile says "No sales on Whop yet: selling starts now" and shows an error only when Whop itself errors. No "past sales" or "before the test" line is shown anywhere.
- **Whop company:** every Whop list call names your company, `biz_TLS5MlVYAoxajF`; a `WHOP_COMPANY_ID` variable would override it.
- **Whop docs couldn't be checked:** docs.whop.com isn't reachable from my build machine, so the exact Whop parameter names are unverified. If Whop refuses anything, the Whop tile now shows Whop's exact message instead of $0.
- **Whop sync:** it runs on deploy and then daily, and the webhook adds each sale the moment it happens. Each payment is recorded once.
- **Which Whop product is STU:** a Whop product whose name matches a company name (for example "Steady Trades University") is that company's. A product that matches nothing counts only in totals, never on the wrong company.
- **STU checkout:** the purchase link of STU's visible Whop plan, read from the Whop API; the cheapest paid plan if there are several. If Whop gives none, the posts carry a marked PLACEHOLDER and Post refuses them until you set the link on Home.
- **Reality Test counting:** Track A counts verified sales from when the test started. There's no Whop history to keep apart.
- **First real sale:** Home now listens live. The first verified Whop sale pops up as "New sale: $…" and refreshes Home within seconds, and the City lights up from the same event.

**Live check (2 Dec, 18:00 UTC, after #113 deployed):** I opened the live site in a real browser, desktop and phone.
- `/health` says ok, commit `492b5ba` (#113), branch main.
- `/console` and `/city` load. The live Console serves the new code (the REALITY TEST card and Posts card are in its scripts), and the live City bundle has the same files as the build on main.
- **What I couldn't check:** anything behind sign-in. My build machine's network blocks Clerk's servers (`clerk.accounts.dev`), so sign-in can't start from here. It shows "Sign-in couldn't start", which is my machine's network, not your site. The signed-in Home, Reality card and Whop tile need your eyes, or Claude in your browser.

**Fixes from Claude's look at the live Console (2 Dec, evening), ADR-129:**
- **Whop sync:** Whop's own error said "Use account_id instead of company_id", so every Whop call now sends `account_id=biz_TLS5MlVYAoxajF`. After this deploys, the Whop tile shows whether the next sync works. If it reads nothing, it says "No sales on Whop yet: selling starts now".
- **Research Scout:** it now reads any page you link in your command, without a separate permission, but only that exact page, read-only. The trailing comma is stripped from links. Other pages still need a permission.
- **REALITY TEST card:** #113 is deployed. The live `/health` showed commit `492b5ba` since 17:49 UTC, and the live Console's scripts contain the card. The look that didn't show it was most likely taken before that deploy.
- **Apify card:** new cards say in plain words that Apify may charge at most $0.50 for that one search (its smallest allowed cap), usually less, and nothing else is spent. The older card asking for less than $0.50 now explains that if you approve it, Jackson asks once more at $0.50.

**Live check after #114 (2 Dec, 19:46 UTC):** `/health` shows commit `3cc085a` (#114) live since 19:45 UTC. The live Console scripts contain the first-sale listener and the plain-words Apify note, and the City stream refuses requests without sign-in (401), as it should. This deploy ran the Whop backfill sync with `account_id`. Its result is on the Whop tile (and in Home → Recent activity): "No sales on Whop yet: selling starts now" if it worked, or Whop's exact reason. I can't see behind sign-in from here.

**City visuals (#115, merging when CI is green):**
- **Motion:** agents walk the streets to their building when hired, the routed letter flies, the follow cam rides along, and meeting attendees walk in.
- **Buildings:** steel-and-glass or brick facades with window rows, entrances with doors, awnings and plaques, rooftop units, a sign on every building (up close), trees and parked cars, and a style per business: campus, tower, studio, warehouse.
- **Walk mode is free roam:** WASD, drag to look, Shift to run, a phone joystick, buildings block you, a door takes you inside, and a Walk/Sky toggle.
- **Not done:** walking inside a floor up to a desk. Inside, you click the monitor instead.

**Update (3 Dec):**
- **Track A checkout.** The "Use account_id instead of company_id" message on the card was an old answer saved when the STU drafts were written, before the fix. Nothing ever asked Whop again. Now Jackson re-checks STU's checkout on every deploy and when you press **Re-check Whop** on the card:
  - **plan found:** the real Whop link goes into all 7 STU drafts;
  - **no plan:** the card says "No plan for Steady Trades University in Whop yet: create the plan in Whop first (visible, with a price), then press Re-check".
  A link you set yourself always wins over Whop's. (ADR-133)
- **"Real $ out $0.02"** is what was really paid: Claude writing that track's drafts (live AI cost). Nothing was spent on tools or ads. Each track now shows that split on the card.
- **Next real-data improvement:** Track B's real Shopify sales are now read every hour (read only), counted once each, and they light up Home and the City. If Shopify refuses (it needs the `read_orders` permission on the app), the card's "First real sale" step says why. (ADR-134)

**Overnight 3→4 Dec, PR: connections audit (ADR-135).**
- Every connector on Console > More > Connections shows LIVE/MOCK/ERROR, the exact Railway variable names it needs, and **what breaks without it**.
- Every connector has a **Test** (Whop webhook, DNS and storage were missing one).
- A new **Core settings** list shows sign-in, database, caps and secrets by name only.
- **Jarvis voice** has its own row and a voice status line in the City, with a **Test voice** button.
- **Resend** errors are in plain words.
- **File storage** says honestly that it's on the Railway disk: S3 isn't built.

**Overnight PR: hands-off operating patterns (ADR-136).**
- **Why each run exists:** every Ops card shows "Why: company mission › parent command › this command", and the planner gets that same chain. A command can name the run it continues.
- **Playbooks:** when a run you approved finishes well, Jackson saves its steps as a **playbook** memory and reuses it next time a similar command comes in. Ops marks the run "Playbook saved", and the Brain lists playbooks. Runs you didn't approve never become playbooks.
- **Wakeups every 15 min:** read-only, no AI cost, nothing sent.
  - Each business with work waiting gets a wakeup event.
  - A run left open with no work in it is closed.
  - An approval that has waited over a day gets one reminder a day on Home and in the City.
- **Agent versions:** each agent now has a version history, and you can roll back to **any** earlier version that passed its test (owner only).
- **Already there:** the safe task checkout, where two workers can never take the same task.

**Overnight PR: 15 proposed agents and Firecrawl (ADR-137).**
- **Agent Factory:** it now holds **15 proposed agents** from The Agency (agency-agents). They are proposals only: none runs until you evaluate and approve it.
- **Who they are:** growth hacker, content creator, TikTok, Instagram, Reddit, email, YouTube, SEO, paid social, ad creative, offer, support, finance tracker, trend researcher, experiment tracker.
- **Firecrawl page research:** read-only and capped (about 2 cents a call, at most 100 calls a day).
  - **Until `FIRECRAWL_API_KEY` is set:** it says MOCK and reads nothing.
  - **On Connections:** it has its own row and a Test button.

**Overnight PR: talk to Jackson from your phone (ADR-138).**
- **Telegram:** message your bot. Send a command in plain words, **status** (what's waiting, what's working, today's AI spend) or **stop** (Global Stop).
- **Discord:** type `/jackson` in your server. Replies are visible only to you.
- **Only you are listened to.** Approvals stay in the Console, and the reply links there.
- **To turn it on:** set `OWNER_TELEGRAM_ID` (and/or `OWNER_DISCORD_ID`, `DISCORD_APPLICATION_ID`, `DISCORD_PUBLIC_KEY`) in Railway, then press **Connect** on Connections.

**Three things only you can do this morning:**
1. **First-run step: connect the Whop webhook** so the first sale shows in seconds:
   1. In Whop, add a webhook pointing to the Whop URL shown under Connections.
   2. Copy its secret into `WHOP_WEBHOOK_SECRET` in Railway.
   3. Press "Send a test event" under Live data. Track A's first step turns green when that test call is verified.
   4. Then check that the STU posts carry the real Whop checkout link. If the Whop tile shows an error, it quotes Whop's reason (usually a missing key permission: `member:basic:read`, `payment:basic:read`, `plan:basic:read`, `product:basic:read`).
2. **Look at Jackson's Track B pick** (Ideas tab, top card: the top 3, the pick and why). Then approve the **Shopify DRAFT product** in Approvals. It stays a draft: nobody can buy it until you publish it.
3. **Pick the channel for the posts.** Drafts are written for Facebook, because Upload-Post posts text there. Instagram needs an image or a video, so a text-only post can't go there.

**What shipped overnight** (each its own PR, merged when CI was green):

| PR | What |
|---|---|
| #109 | Resend: the watchdog no longer fails every run. The "HTTP 401" most likely meant a **sending-only** Resend key, which can send mail but can't read delivery stats. It's now labelled that way, not as broken. |
| #110 | **Approve and EXECUTE always respond.** They used to do nothing because embedded browsers silently block the browser's own confirm box, and failed Approves were hidden. Now an in-page confirm appears, then "Approving…" or "Executing…", then the result or the exact reason it failed. |
| #111 | **Whop sync fixed:** it never named your company and never ran by itself. Now it does both, on deploy and daily (ADR-127). **Posted vs drafted.** Approving a draft never posted it: the post item didn't even exist. Now Post now / Schedule really posts through Upload-Post. Home shows posted per channel with links. Instagram text posts are refused with the reason. Other fixes: Apify $0.50 minimum cap; companies show their own numbers; EXECUTE auto-post is a checkbox per channel, off by default; metrics are honest medians. |
| #112 | City polish: the LIVE list is a drawer, nothing overlaps, FOR LEASE only shows inside a neighborhood, a calm district map, and the Jarvis orb as the big hero with 4 coloured states. |
| #113 | **REALITY TEST**: both tracks and the Home card. |

### REALITY TEST: what's set up (all drafts; nothing public, posted or charged)
- **Track A, Steady Trades University:**
  - a week of post drafts (one a day), each ending with STU's real Whop checkout link, read from Whop (or a marked placeholder if Whop gives none);
  - Post is refused while a placeholder is in a post;
  - the lead and sale counters count only verified events: webhook or API rows from Whop, Shopify or Stripe, and inbound leads with a source. Manual and estimate rows don't count.
- **Track B, a new business Jackson picked himself** from the sourced ideas. The scoring: a digital product or simple offer, a price, fits a $20 cap, no ads, the hands it needs are LIVE, sources, odds. Prepared as drafts:
  - a landing page **preview** (a Netlify draft deploy: an unlisted link, nothing published);
  - 3 post drafts;
  - a one-page plan with the checkout path;
  - a Shopify DRAFT product, waiting for your approval.
- **Goal and stop rule:** 1 real sale in 14 days, $20 cap, no ad spend. Stop if no sale after 14 days or $20 is really spent. The card shows the day count and the spend against the cap.
- **Home → REALITY TEST card:** steps done, posted, leads, real sales, real $ in, real $ out, per track.

**Not done, honestly:**
- Jackson doesn't read Shopify orders yet. A Shopify sale shows only through its order webhook or your word.
- Jackson can't make post images for free. An image or a short clip for Instagram is a paid fal.ai call that asks you first.

**Paused at your request** ("do not add more features outside this"): City item 6 (walk, letters, follow cam, meetings) and the new City design (realistic buildings, signs, free-roam walk).

Rules held throughout:
- No Railway changes.
- No spending beyond the existing caps.
- Nothing published, posted, sent or charged without an approval.
- Real data only (Rule Zero); MOCK is labelled.
- Every change went in as its own PR, with tests and desktop and phone screenshots, and merged only when CI was green.

## The Jackson app in the console (top priority)

_All of this, the City V3 work below and the content skills shipped together in **PR #108** at Steady's request (one batch instead of 21 small PRs waiting on slow CI). Each piece keeps its own design note and screenshots._

The console now opens on a phone-first app with five tabs: **Home, Ideas, Ops, Spend, More**. More is the old console, unchanged.

| PR | What Steady gets |
|---|---|
| #108 | **Home.** Jackson's message for today, real KPI tiles (money this month, waiting on you, working now, AI spend), and recent activity. |
| #108 | **Ideas.** Ideas sorted into Pending, Executing, Completed and Rejected. Each idea shows Jackson's analysis with sources, and a profit range labelled ESTIMATE. The range moves only the guessed inputs (±50%); the sourced inputs stay fixed. You also see the cost to execute, the risks and the departments. **EXECUTE** is your one Launch approval, with the cap shown before you confirm. **Reject** sets the idea aside. |
| #108 | **Execute pipeline.** After EXECUTE, the idea's departments each get a real progress bar, plus every step's state (queued, working, waiting on you, failed, done), who is on it, and when it started. A step's ETA is the median of how long that kind of step really took before; it says "estimating" until there is history. Steps that need you say exactly what to do. Failures show the reason and a **Retry**. When everything is done it shows LIVE with the real link and real sales. |
| #108 | **Ops.** Every command that went out, with its state, tasks done/failed, the agents on it, what it built (files, posts, Shopify drafts), and start and finish times. Filter by Working, Waiting on you, Done or Failed, or search. |
| #108 | **Spend.** What Jackson spent today or this month, as line items by task, agent, department, model or tool. Each line opens its runs in Ops. It also shows the AI cap left, and the projected month as an ESTIMATE with its assumptions. The City's AI cost number has a "What did I spend on? →" link to this page. |
| #108 | **Replay any day in the City.** Pick a day, then play or pause at 1×, 4×, 16× or 60×, or scrub to a moment. "Skip quiet" jumps over gaps between events. "At their desks" shows each agent's real last action at that moment. Every motion comes from the event log; an empty day stays empty. |

Design notes: `docs/adr/0104` to `0109`. Screenshots: `docs/city-shots/49-app-home` to `54-replay-day`.

### What really runs end to end today, and what waits on a connection
- **Runs end to end:**
  - Course and site builds.
  - Drafts of posts, emails and ads, written by Claude when Claude is LIVE.
  - Shopify DRAFT products, after one yes.
  - Community setup, with the Discord and Telegram keys.
  - Opportunity scans (YouTube plus Claude).
  - Whop sales, members and the webhook log.
  - The AI cost guard.
- **Waits, and says exactly what is missing:**
  - Research on the web needs `APIFY_TOKEN`, and its paid search asks your OK.
  - Publishing a post needs Upload-Post.
  - Live ads need the Meta or TikTok keys.
  - Sending email needs Resend plus your approval for each send.
  - Going live on a domain is its own production approval.
  - Real sales on the LIVE line need Whop (or Shopify) sales for that business.
- **Never without you:** sending, posting, publishing, charging, and spending beyond the cap.

## City V3

| PR | What Steady gets |
|---|---|
| #108 | **The Jarvis core and the Second Brain.** A holographic orb replaces the bottom bar. Its four states are driven by real activity: idle, listening (mic open), thinking (a question is in flight) and speaking (it pulses with the real loudness of the spoken reply). Click the orb to open Jarvis: type, hold-to-talk, voice replies, a **Performance** toggle (on by default on phones) and **Second Brain**. The Second Brain is Jackson's real memory as a 3D graph: businesses, kinds of memory, every memory, and customers. Customer names are shown to you only; anyone else sees just a count. |
| #108 | **HUD style.** Orbitron and Oxanium fonts (free licence, self-hosted) and clipped corners. Edge gauges along the sides show real numbers: agents online, tasks OK today, AI budget used, and waiting on you. Cyan is normal, amber needs attention, green is good, and red appears only when something failed. "Failed today: 0" is no longer red. |
| #108 | **Neighborhoods and navigation (part 1 of 12).** The map has four neighborhoods: Front Street, East Side, Back Bay and West Side. Each is a quarter of the City, tinted, with its name on the ground. Every empty lot says FOR LEASE. Zooming in shows a breadcrumb (City › neighborhood › building › floor › agent) with **Back**; Escape also goes back. Type "take me to marketing" (or a neighborhood, agent, the CEO tower, the factory, the board) and the camera flies there. If nothing matches, Jarvis says so. |

Design notes: `docs/adr/0103`, `0110`, `0111`, `0112`. Screenshots: `docs/city-shots/55-jarvis-core` to `57-neighborhoods`.

**Why quarters, not themes:** departments' lots never move, and same-theme departments sit all around the ring. So a "Media Row" would have been four scattered blocks. Quarters are places you can actually fly to.

**The rest of City V3, built the same night:**

| PR | What Steady gets |
|---|---|
| #108 | **Building cutaway.** Zoom to a building and its shell turns to glass. Every floor opens with one desk per real agent, lit in its real status colour, and a lit figure where an agent is working. A tag per floor says "8 agents · 2 working · 1 waiting on you". Click a floor to go inside. |
| #108 | **Agent Farm.** Every agent as one pod on its own lot, in rows by department, lit by real status. Click a pod to open the agent. "Take me to the farm" flies there. |
| #108 | **Mail letter.** Click a flying envelope, or the ✉ on any ticker line, to read the real event as a letter: from, to, when and its fields. It never shows ids, keys or secrets. It links to the run and, for approvals, to your inbox. |
| #108 | **Follow cam.** "Follow" on an agent (or "follow Jaxon Planner" to Jarvis) keeps the camera with that agent. It moves only on that agent's real events, to where its letter lands. A bar shows its status and last action, with Stop. |
| #108 | **Click the monitor.** An agent's screen opens big: its task, time on it, log lines and tool calls. **Cancel never cancels by itself.** It files a "Cancel run …" approval in your inbox. Approve and the run stops; reject and it carries on. |
| #108 | **Meetings.** When two or more department agents work on the same run within 15 minutes, they meet at a table on the plaza. The table shows the run's topic, with lines from each attendee's floor. When the work goes quiet, the table goes away. |
| #108 | **Phone list.** Neighborhoods, then departments folded to one line with real counts. Filters for Working, Waiting on you and Failed, plus search, meetings now, and "Show in City". |
| #108 | **Idle costs nothing.** With no event, touch or motion for 20 seconds, the City stops drawing frames. A hidden tab stops polling too. The next real event or tap wakes it at once. The corner says "idle: drawing paused…" so you know. |
| #108 | **Effects (last).** A green ring rolls across the plaza when you approve something, grey when you reject, and a gold ring for a real new Whop member. Performance mode keeps only the essentials. |

Design notes: `docs/adr/0113` to `0121`. Screenshots: `docs/city-shots/58-cutaway` to `66-effects`.

All twelve City V3 parts are built. Every motion comes from a real event in the log. Nothing in the City is staged, so nothing needs a DEMO label.

**A CI note, honestly:** PR #106 (the quality gate) failed one City test the first time: a ticker line in "typing a command…" didn't show within 15 seconds on a very slow CI runner. That PR doesn't touch the City. The test passes locally on the same commit and was green on main. It was re-run once, as the rules allow. If it fails again it gets a real fix, not another re-run.

## What changed this evening

| PR | What Steady gets |
|---|---|
| #103 | **Whop names and purchase history.** The week plan and contact drafts say who each member is (name or @username exactly as Whop sends it) and what they bought: count, total and last purchase. Only you see names; anyone else sees ids. A member Whop sent no name for shows as "member <id> (no name from Whop)". Nothing is invented. |
| #104 | **Whop webhook log and Test event.** Every call to the webhook is logged with "signature OK" or the exact reason it was refused: secret not set, missing headers, stale timestamp, or a secret that doesn't match (re-copy it). A verified sale or join lights up the City and console in the same moment. "Send a test event" proves the secret works and changes nothing. In the console under Live data, and in the City under "Live data →". |
| #105 | **Tile warnings fixed.** They were partly stale. The YouTube tile named the API key even when it was set, and MOCK or ERROR tiles were cached for 10 minutes. Now each tile names only what is actually missing and re-checks on every load. |
| #106 | **Draft quality gate** (a proposal, built as rules at no model cost). Every number and link in a Claude draft must come from the real facts. No shouting, and emails keep the opt-out. A draft that fails falls back to the template, and the card says why. |
| #107 | **Customers (owner only).** Top spenders, the most recent buyers, and lapsed members who spent the most, from real Whop history, on the Money page. |

Design notes: `docs/adr/0098` to `0102`. Screenshots: `docs/city-shots/44-whop-people` to `48-customers`.

**The webhook, once WHOP_WEBHOOK_SECRET is set:** open Live data and press "Send a test event". It should say "signature OK". Then real Whop calls appear in the same list. If one is refused, the line says why.

## Skills added for content work (Claude Code, `.claude/skills/`)
Open-source (MIT) skills, read in full before adding. Licenses and source commits are in `.claude/skills/THIRD_PARTY_LICENSES.md`.
- **Instagram (13):** `ig-audit`, `ig-caption`, `ig-carousel`, `ig-comment`, `ig-dm`, `ig-human`, `ig-plan`, `ig-profile`, `ig-reel`, `ig-reply`, `ig-repurpose`, `ig-story`, `ig-viral`. From Jakeschincariol/instagram-agent-skill.
- **YouTube (11):** `yt-audit`, `yt-chapters`, `yt-comment`, `yt-edit`, `yt-package`, `yt-plan`, `yt-retention`, `yt-script`, `yt-seo`, `yt-shorts`, `yt-viral`. From jakeschincariol/youtube-agent-skill.
- **`watch`** (Claude sees video frames). From bradautomates/claude-video.

Both content packs only write drafts and run local scripts: nothing is posted, uploaded or sent. They say so themselves ("the user posts it").

`watch` can upload video to Google (Gemini) or audio to Groq or OpenAI when their keys exist, and its setup script can install tools. So it was added with a Jackson policy at the top of its SKILL.md:
- the local engine only (`--engine local --no-whisper`);
- no keys, no installs, no sudo;
- no browser cookies unless you ask.

Its startup hook, tests and build script were not copied. It needs `ffmpeg` and `yt-dlp` already on the machine. No API keys were added anywhere.

## What changed overnight

| PR | What Steady gets |
|---|---|
| #94 | **Claude really writes the drafts.** The Claude key was already being used. But the weekend posts, the offer emails and the thank-you and welcome emails were fixed templates, so they read like MOCK. Now Claude writes them from the real Whop numbers whenever Claude is LIVE. Each approval card says "Written by Claude", or why the template was kept. The words you approve are exactly the words kept. The System line proves Claude is live: calls today, cost, last call, and drafts by Claude vs template. |
| #95 | **Proof of life: real opportunity scans.** The scan used to wait for a yes on the paid Google search before doing anything. Now YouTube trends per business line plus Claude produce sourced ideas straight away, each with evidence links. The capped Apify search asks your OK as its own step. Every scan shows its sources and what it cost. A real scan runs on every deploy (if none ran in 24 hours), and a daily scan runs at 12:00 UTC. The City board has "Scan now". |
| #96 | **Live tiles.** Real numbers wherever a connection is LIVE, each with when it was read: YouTube subscribers, views and videos; Shopify products and drafts (read only); Whop members and sales; Resend delivery states; Claude usage; connection health. In the console under "Live data", and in the City under "Live data →". |
| #97 | **Work timeline.** What each agent actually did: the task, every tool call (Claude LIVE or MOCK), cost, the last log lines and the outcome. It refreshes live in the console and the City ("Work timeline →"). Running work pulses, waiting work is gold, failed work is red. |
| #98 | **Shopify drafts ready to approve.** STU's real Whop offers (products with paid sales, at their real price) are staged as one batch. One yes creates them all as verified Shopify DRAFT products; nothing is published or made active. Button: Money page → "Stage Shopify drafts from Whop offers". |
| #99 | **Safety** (the four proposals you approved; all internal). Failed work grouped by cause, with the exact fix and a Retry. Key-age reminders: rotate at 90 days; values are never read. A backup check that the live database still has what a restore needs. A weekly safety report. Approval expiry is not built, as asked. |
| #100 | **STU week plan.** For the next 7 days, from real Whop members: who to contact (renewing, new, lapsed), what to post and what to offer. "Draft today's actions" puts each one in Approvals; nothing is sent. |
| #101 | **QA pass.** A crawl of the console and every City panel on desktop and phone found no errors and no sideways scrolling. Fixes from the screenshots: approval drafts keep their line breaks, empty panels step aside, the duplicate Activity list is gone, and the week plan and readiness steps fold away. The console is about 30% shorter with the same information. |

Design notes: `docs/adr/0090` to `0097`. Screenshots: `docs/city-shots/36-claude-drafts` to `43-qa`.

## Run it once now: what to expect
This environment has no access to the live keys, by design: they live only in Railway. So the first real scan runs on Railway, not here. Now that #95 is merged and deployed, `deploy_init` queues a "Proof of life" scan, and you can also press **Scan now** on the City board.
- **What it produces** shows on the board and in the Work timeline: sourced ideas with YouTube evidence links, the sources by kind, and the cost.
- **Cost:** one Claude call (standard profile, about 16k output tokens at most). YouTube quota is free (about 1,100 of the 10,000 daily units). Apify is $0 until you approve its capped step.

## Waiting on Steady's yes
Nothing is blocked; these only move when you act.
1. **Approvals:**
   - the Claude-written weekend posts and offer emails;
   - today's week-plan actions;
   - the Shopify draft batch (one yes);
   - the Apify search step of each scan (capped).
2. **Live tiles:** each MOCK tile now names exactly the variable it is missing. If `YOUTUBE_CHANNEL_IDS` and `RESEND_API_KEY` are already set in Railway, the tiles turn LIVE on the next load after this deploy.
3. **Whop webhook:** set `WHOP_WEBHOOK_SECRET`, then press "Send a test event" under Live data.
4. **Key ages:** the Safety section lists any key at 90+ days to rotate.
5. **Morning email:** switch "Morning scan + email" on if you want the brief emailed. It replaces the automatic email-less daily scan.

## Whop sales check and purchase history fixed (ADR-229)
- **Bug: the 11th past sale crashed the Whop sync.** After 10 sales in one sync, Postgres plans the save differently and refused it ("no unique or exclusion constraint matching the ON CONFLICT"). The whole sync was undone. That hits the full sync and the 15-minute sales check (which reads the newest 100 payments) once Whop has more than 10 past sales. Fixed with a one-line change; a new test runs the real sync over 25 past sales.
- **Bug: "last bought" named the first purchase.** Whop lists payments newest first, and the backfill put each older one in front, so a member's history ended up oldest first. The week plan, the contact drafts and Customers read the top of the list as the latest buy, and with more than 50 payments the newest ones were dropped. History is now kept newest first (the newest 50). Histories saved in the wrong order fix themselves on the next full Whop sync, with no migration.
- Nothing is sent, posted or charged, no Railway setting changes, and Whop is only read.

## Proposed next (not built; nothing here sends, spends or publishes)
1. **Approval expiry and a daily digest.** On hold, as you asked.
2. **External uptime ping.** A third-party monitor of `/health` that texts you when the app is down. It needs a monitor account.
3. **Whop promo-code usage.** Read how often BLACKFRIDAY and REPLAY1 were used, if Whop exposes it. You skipped this for now.
4. ~~**Backfill purchase history.**~~ Not needed: the regular Whop sync already reads every past payment, so every member's history is filled (checked Dec 6). Checking that sync found two bugs, fixed in ADR-229 (above).
5. **Brand-voice check with Claude.** A second, model-based check on top of the rules gate. It adds a small cost per draft.
6. **Faster CI.** The Python CI job takes 45 to 60 minutes, and 25 of those are the 3D City browser tests (they draw in software on GitHub's 2-CPU runner; locally they take about 7 minutes). On slow runs a City test can time out (seen on #154 and #155; each passed on its re-run). Running the City browser tests as their own job in parallel would roughly halve the wait per change. It uses a few more GitHub Actions minutes per run, so it's not built without your yes.

Built from the earlier list: the draft quality gate (#106, as rules) and Whop member names (#103).
