"""ADR-162: Marketing mode. Jackson's job is to market what Steady already sells.

One plan per offer, in Steady's order:
1. Steady Ventures (AI and web builds for local businesses, plus the AI sales coach);
2. the Replay trainer, sold as a tool;
3. stock trading classes and the free-class webinar.

Every plan is a proposal for Steady's yes. Prices are marked ESTIMATE, and ad budgets are
small tests that need his approval. No clients, results or testimonials are invented: the
only examples are Steady's own builds. The scaling playbook follows Wojo Media's public
method (test small, kill losers fast, scale winners, creative volume, track every number),
cited, not copied, and their results are never presented as ours.
"""

S_WOJO = [
    {"title": "Wojo Media: paid ads strategy (offer, landing page, creative and KPIs together)",
     "url": "https://www.thewojomedia.com/post/paid-ads-strategy"},
    {"title": "Wojo Media: performance marketing ('test, promote, kill')",
     "url": "https://www.thewojomedia.com/post/performance-marketing-strategy"},
    {"title": "Wojo Media: ad creative testing (70/20/10 budget split; judge on lead quality)",
     "url": "https://www.thewojomedia.com/post/ad-creative-testing"},
]
S_META_FIN = {"title": "Meta: financial services ad policy (investment content, incl. "
                       "educational, needs verification in the US)",
              "url": "https://transparency.meta.com/policies/ad-standards/"
                     "restricted-goods-services/financial-services/"}
S_TIKTOK_FIN = {"title": "TikTok: financial services ad policy (conditional; licensing and "
                         "disclosures)",
                "url": "https://ads.tiktok.com/help/article/tiktok-ads-policy-financial-services"}
S_GOOGLE_FIN = {"title": "Google: financial services verification (US and Canada, early 2027)",
                "url": "https://blog.google/products/ads-commerce/"
                       "financial-services-verification-united-states-canada/"}
S_FTC_EARN = {"title": "FTC: earnings claims must reflect typical results",
              "url": "https://www.ftc.gov/business-guidance/blog/2026/06/"
                     "back-those-earnings-claims-other-lessons-ftcs-labor-task-force-work"}
S_FTC_REVIEWS = {"title": "FTC: Consumer Reviews and Testimonials Rule (no fake reviews)",
                 "url": "https://www.ftc.gov/business-guidance/resources/"
                        "consumer-reviews-testimonials-rule-questions-answers"}
S_CANSPAM = {"title": "FTC: CAN-SPAM compliance guide (postal address, opt-out; no B2B "
                      "exception)",
             "url": "https://www.ftc.gov/business-guidance/resources/"
                    "can-spam-act-compliance-guide-business"}
S_INSTANTLY = {"title": "Instantly: slow ramp for new cold email domains (about 30 a day per "
                        "inbox after warm-up)",
               "url": "https://instantly.ai/blog/slow-ramp-plan-for-new-cold-email-domains-"
                      "deliverability/"}
S_TCPA = {"title": "FCC: robocalls and texts (marketing texts need written consent)",
          "url": "https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts"}
S_SITE_PRICE = {"title": "Website cost ranges (freelancer about $3k to $8k)",
                "url": "https://www.wpzoom.com/blog/business-website-cost/"}
S_MCTB_PRICE = {"title": "Missed-call text-back tools (about $17 to $100 a month)",
                "url": "https://quo.com/blog/missed-call-text-back-software"}
S_SOCIAL_PRICE = {"title": "Social media management pricing (about $500 to $2,500 a month)",
                  "url": "https://www.blotato.com/blog/social-media-management-pricing"}
S_COACH_PRICE = {"title": "Yoodli pricing (AI roleplay coach, per seat)",
                 "url": "https://yoodli.ai/pricing"}

TRADING_RULES = [
    "No income, profit, win-rate or account-growth claims, anywhere (ads, posts, emails, "
    "webinar slides).",
    "Every trading post, email and page ends with: Education only, not financial advice. "
    "Trading involves risk of loss.",
    "Members are scored on execution, not profit. Results talk is about following the plan.",
    "No testimonials about money made. A testimonial about the practice (\"I finally stuck "
    "to my stops\") needs to be real and typical.",
    "Paid ads for trading education: Meta (US) treats investment education as needing "
    "verification, Google verification arrives early 2027, and TikTok is conditional. Plan "
    "on organic content and email first; test paid only after a policy check.",
]

STEADY_VENTURES = {
    "key": "steady-ventures", "business": "Steady Ventures", "line": "agency", "order": 1,
    "title": "Steady Ventures: get the first booked calls and the first paid project",
    "goal": "Founder-led pilot first (ADR-164): Steady (or his buddy) cold calls 20 to 30 "
            "local businesses a day for 14 days with ONE offer (the AI missed-call "
            "follow-up bundle) in ONE niche, demo first. Goal: a booked consult, then the "
            "first paid deal. Today every number is zero: no leads, no calls, no clients.",
    "audience": "Owners of local service businesses (salons, tattoo shops, contractors, "
                "clinics, gyms) that miss calls, answer inquiries late and have an old or no "
                "website. Second: small sales teams that want their reps to practise calls.",
    "offers": [
        {"name": "Fast local website with booking", "price": "$1,500 to $3,500 one-off "
         "(ESTIMATE; market for freelancer-built sites is about $3k to $8k)",
         "what": "A one-page or five-page site with a booking or contact form, live in about "
                 "two weeks.", "type": "one-off", "source": S_SITE_PRICE},
        {"name": "AI lead follow-up and booking", "price": "$300 to $800 setup plus $150 to "
         "$400 a month (ESTIMATE; standalone missed-call text-back tools are about $17 to "
         "$100 a month, bundles up to about $800)",
         "what": "Missed-call text-back, instant replies to web inquiries, and appointment "
                 "booking into the client's calendar. Texts only to people who contacted "
                 "the business first.", "type": "retainer", "source": S_MCTB_PRICE},
        {"name": "Done-for-you social content", "price": "$500 to $1,200 a month (ESTIMATE; "
         "market about $500 to $2,500)",
         "what": "Jackson drafts the posts, the client approves each one in a preview before "
                 "anything goes out.", "type": "retainer", "source": S_SOCIAL_PRICE},
        {"name": "AI sales coach", "price": "Pilot free for Steady and his first reps; then "
         "$30 to $60 per rep a month (ESTIMATE; Yoodli-type tools price per seat)",
         "what": "Roleplay practice calls and a review of real call recordings against the "
                 "team's script, with a score on the steps followed. Pilot: Steady himself, "
                 "then the first reps he onboards, or one friendly local business.",
         "type": "retainer", "source": S_COACH_PRICE},
    ],
    "ladder": ["Free 15-minute consult (booked through Atom Labs Studio)",
               "Fast website with booking (one-off)",
               "AI lead follow-up and booking (monthly)",
               "Done-for-you social content (monthly)",
               "AI sales coach for their team (per rep, monthly)"],
    "funnel": "Content and short case studies of Steady's own builds → a one-page offer site "
              "→ free 15-minute consult on the Atom Labs Studio calendar → a written quote → "
              "first paid project. The booking link is the existing Atom Labs Studio "
              "calendar; nothing new is built for booking.",
    "channels": [
        "Facebook and Instagram posts from Steady's own accounts (drafts in Preview).",
        "Cold email through Instantly, as drafts Steady loads himself: business addresses "
        "only, about 30 a day per warmed inbox, postal address and opt-out in every email "
        "(CAN-SPAM).",
        "Local Facebook groups and Google Business Profile posts (drafts).",
        "One small paid test (below), only after his yes.",
        "No cold texts or robocalls: marketing texts need written consent (TCPA).",
    ],
    "calendar": [
        "Mon: a 'before and after' post of one real Steady build (the tattoo shop site).",
        "Tue: a 60-second explainer: what a missed call costs a local business (no invented "
        "numbers; ask the viewer to count their own missed calls).",
        "Wed: Instantly batch: 3-email sequence drafts to the week's business list.",
        "Thu: a short case study of a real build (Lana McKenna site): what was built, how "
        "long it took.",
        "Fri: an offer post: the free 15-minute consult, with the booking link.",
        "Sat: answer one common question (\"Do I need a new website or just booking?\").",
        "Sun: the weekly report: posts out, emails sent, replies, booked calls, paid "
        "projects (zeros shown as zeros).",
    ],
    "hooks": [
        "How many calls did your shop miss last week? Most owners don't know.",
        "Your website should book the appointment, not just show your phone number.",
        "We built a tattoo shop's booking site. Here's what changed for the front desk.",
        "If an inquiry waits 3 hours for a reply, it usually books somewhere else.",
        "One page, one button, one booking form. That's most of what a local site needs.",
        "Your best leads text at 10pm. Who answers them?",
        "Before you pay for ads, fix where the clicks land.",
        "A sales script only works if the team practises it. We built a coach for that.",
        "Three things we check on every local business website in 15 minutes.",
        "No contracts to start: a free 15-minute look at how you book customers today.",
    ],
    "funnels": [
        {"name": "Content → consult", "steps": "Daily posts and case studies → link in bio "
         "to the one-page offer site → free 15-minute consult → quote."},
        {"name": "Cold email → consult", "steps": "Instantly sequence (3 emails over 8 days, "
         "plain text, real examples) → reply or booking link → consult → quote."},
        {"name": "Free audit → consult", "steps": "Lead magnet: a 15-minute 'how you book "
         "customers' check (sent as a short written note) → consult → quote."},
    ],
    "ads": [
        {"name": "Local lead-gen test (Meta)", "budget": "$10 a day for 7 days ($70 total), "
         "needs your yes", "concept": "3 to 5 short creatives (screen recordings of a real "
         "booking site, a missed-call text-back demo on a test number), one offer (free "
         "15-minute consult), one landing page. Kill any creative with no consult request "
         "after $25; move budget to the best one (Wojo's 'test, promote, kill').",
         "metric": "cost per booked consult; stop at $70 with zero bookings"},
    ],
    "lead_magnets": ["15-minute booking check (a written note of 3 fixes)",
                     "Missed-call checklist for local businesses (one page)",
                     "Before/after of Steady's real builds (with the owner's permission)"],
    "outreach": [
        {"name": "Instantly email 1", "subject": "Quick question about bookings at {business}",
         "body": "Hi {first_name},\n\nI build booking sites and missed-call follow-up for "
                 "local businesses. I looked at {business} and noticed {one real thing from "
                 "their site}.\n\nWould a free 15-minute look at how you book customers be "
                 "useful? Here's my calendar: {booking_link}\n\nSteady\nSteady Ventures\n"
                 "{postal_address}\nReply STOP and I won't email you again."},
        {"name": "Instantly email 2 (day 3)", "subject": "Re: bookings at {business}",
         "body": "Hi {first_name},\n\nHere's one I built for a tattoo shop: {tattoo_shop_url}"
                 ". Customers pick a time on the site instead of calling.\n\nHappy to show "
                 "you in 15 minutes: {booking_link}\n\nSteady\n{postal_address}\nReply STOP "
                 "and I won't email you again."},
        {"name": "Instantly email 3 (day 8)", "subject": "Close the loop?",
         "body": "Hi {first_name},\n\nLast note from me. If bookings or missed calls are a "
                 "headache later, my calendar is here: {booking_link}\n\nSteady\n"
                 "{postal_address}\nReply STOP and I won't email you again."},
    ],
    "partners": [
        "Local web hosts, print shops and accountants who serve small businesses: a referral "
        "fee per paid project (ESTIMATE 10%).",
        "Steady Sales Team reps (1099, $1,000 commission per closed deal), once switched on.",
        "Atom Labs Studio (Quinton) for consult capacity.",
    ],
    "scale": [
        "Productize: the three offers at fixed scopes and prices, one page each.",
        "Case studies: one per real project, with the client's written OK. Never invented.",
        "Referral system: a fixed referral fee and a one-line ask after every delivered "
        "project.",
        "Retainers over one-offs: the site is the entry; follow-up and content are monthly.",
        "Paid ads Wojo-style once one offer converts: many creatives, small tests, 70/20/10 "
        "budget split, kill losers fast, report on booked calls and paid projects, not "
        "likes.",
        "Agency model: the same playbook sold to outside clients once Steady Ventures has its "
        "own numbers.",
    ],
    "compliance": [
        "No invented clients, results or testimonials (FTC reviews rule).",
        "Cold email: business addresses, a postal address and an opt-out in every email, "
        "honoured within 10 business days (CAN-SPAM).",
        "No cold texts or autodialed calls (TCPA).",
    ],
    "sprint": {"days": 14, "metric": "a booked consult from the calls, then the first "
               "paid deal",
               "stop": "14 days or 200 calls with no booked consult: change the offer. "
                       "Jackson proposes the new one."},
    "cost": {"usd": 3, "what": "up to $3 of public business listings (Google Maps via "
             "Apify) after your yes; demos are free templates. The $70 Meta test and the "
             "rep team wait until the pilot closes a paid deal."},
    "steps": [
        {"kind": "human", "title": "Pick the pilot city on Home (the niche is HVAC and "
         "plumbing unless you change it)"},
        {"kind": "human", "title": "Approve the lead search cost, then call 20 to 30 a day "
         "from the scored list with the one-page script"},
        {"kind": "human", "title": "Paste the Atom Labs Studio booking link and your postal "
         "address (for email law)"},
        {"kind": "human", "title": "Send the URLs of the tattoo shop and Lana McKenna sites "
         "(the only examples Jackson may show)"},
        {"kind": "social_post", "title": "Draft the week's Steady Ventures posts (drafts in "
         "Preview)", "params": {"channel": "facebook",
                                "brief": "Steady Ventures week of posts from the plan"}},
        {"kind": "human", "title": "Load the 3-email Instantly sequence (drafts in Preview) "
         "into Instantly yourself"},
        {"kind": "ad_draft", "title": "Draft the $70 local lead-gen test (paused; going live "
         "is its own yes)", "params": {"platform": "meta"}},
    ],
    "sources": S_WOJO + [S_SITE_PRICE, S_MCTB_PRICE, S_SOCIAL_PRICE, S_COACH_PRICE, S_CANSPAM,
                         S_INSTANTLY, S_TCPA, S_FTC_REVIEWS],
}

REPLAY = {
    "key": "replay-trainer", "business": "Steady Trades University", "line": "courses",
    "order": 2,
    "title": "Replay trainer: sell it as a practice tool",
    "goal": "First paying Replay trainer members from people who already want to practise "
            "execution, without income or win-rate claims.",
    "audience": "People learning to trade who keep breaking their own rules: they want reps "
                "on entries and exits without risking money.",
    "offers": [
        {"name": "Replay trainer", "price": "$19.99 a month (Steady's current price)",
         "what": "Practise entries and exits on market replay with an AI coach; scored on "
                 "execution, not profit.", "type": "subscription"},
        {"name": "Free 7-day practice challenge", "price": "free",
         "what": "One replay drill a day by email or in the community.", "type": "lead magnet"},
    ],
    "ladder": ["Free daily replay drill", "7-day practice challenge", "Replay trainer "
               "($19.99/mo)", "Self-Paced course ($249)", "One-on-One ($1,499)"],
    "funnel": "Short replay-drill clips (screen recordings, no P&L shown) → 7-day practice "
              "challenge sign-up → daily drill emails → Replay trainer on Whop.",
    "channels": ["TikTok, Instagram Reels and YouTube Shorts: organic screen recordings of "
                 "drills", "Email: the 7-day challenge", "The STU community",
                 "Paid: only after a policy check (see rules)"],
    "calendar": ["Mon: one entry drill on replay", "Tue: one exit drill", "Wed: a common "
                 "execution mistake", "Thu: a member question answered", "Fri: the weekly "
                 "challenge", "Sat: replay review of the week's best-followed plan (no P&L)",
                 "Sun: weekly report"],
    "hooks": [
        "Practise the entry 50 times before you take it once with real money.",
        "You don't need more strategies. You need reps on the one you have.",
        "Where's your stop before you click buy? Let's drill it on replay.",
        "Scored on execution, not profit: did you follow your plan?",
        "Replay the open. Pause. What's your plan? Now play it.",
        "Most mistakes happen in the exit. Here's one exit drill.",
        "One rule you keep breaking. Practise keeping it.",
        "Paper trading feels fake. Replay with a coach feels like the real tape.",
        "Your journal says what went wrong. Replay lets you fix it.",
        "Ten minutes of replay a day: here's today's drill.",
    ],
    "funnels": [
        {"name": "Short clips → challenge", "steps": "Drill clips → 7-day challenge → daily "
         "drills → Replay trainer."},
        {"name": "Community → trial", "steps": "Weekly community drill → members try the "
         "trainer → subscription."},
        {"name": "Course buyers → tool", "steps": "Self-Paced and One-on-One students get "
         "practice homework in the trainer."},
    ],
    "ads": [
        {"name": "Practice-tool test (after a policy check)", "budget": "$5 a day for 7 days "
         "($35), only after your yes and a Meta or TikTok policy check",
         "concept": "Screen recording of a replay drill with the coach scoring execution. No "
         "returns, income or 'investment' language. 18+ only.",
         "metric": "cost per challenge sign-up; stop at $35 with zero sign-ups"},
    ],
    "lead_magnets": ["7-day practice challenge", "One-page 'plan before you click' checklist"],
    "outreach": [],
    "partners": ["Trading educators who teach strategy but not practice: affiliate link on "
                 "Whop (ESTIMATE 20% recurring)"],
    "scale": ["Creative volume: one drill clip a day", "Test small, kill losers, scale "
              "winners (Wojo's method) only where the ad policy allows",
              "Report on sign-ups and paid members, not views"],
    "compliance": TRADING_RULES,
    "sprint": None,
    "cost": {"usd": 35, "what": "$35 optional ad test after a policy check and your yes"},
    "steps": [{"kind": "human", "title": "Confirm the Replay trainer Whop link and price"},
              {"kind": "social_post", "title": "Draft a week of replay-drill posts",
               "params": {"channel": "facebook", "brief": "Replay trainer drill posts"}}],
    "sources": S_WOJO + [S_META_FIN, S_TIKTOK_FIN, S_GOOGLE_FIN, S_FTC_EARN],
}

CLASSES = {
    "key": "stu-classes-webinar", "business": "Steady Trades University", "line": "courses",
    "order": 3,
    "title": "Stock trading classes and the free-class webinar",
    "goal": "Fill one free class a month and turn attendees into Self-Paced, Options or "
            "One-on-One students, honestly.",
    "audience": "Beginners and early traders who want a structured way to learn price "
                "action and execution.",
    "offers": [
        {"name": "Free live class (webinar)", "price": "free", "what": "45 minutes: one "
         "price-action lesson and a live replay drill; Q&A.", "type": "lead magnet"},
        {"name": "Self-Paced course", "price": "$249", "what": "Pre-recorded lessons plus AI "
         "coaching.", "type": "one-off"},
        {"name": "Options course", "price": "price to confirm with Steady", "what": "Options "
         "basics, pre-recorded plus AI coaching.", "type": "one-off"},
        {"name": "One-on-One", "price": "$1,499", "what": "Personal coaching with Steady.",
         "type": "one-off"},
    ],
    "ladder": ["Free class", "Replay trainer ($19.99/mo)", "Self-Paced ($249)",
               "Options course", "One-on-One ($1,499)"],
    "funnel": "Posts and drill clips → free class sign-up page → reminder emails → live class "
              "→ replay of the class for 48 hours (a real end time) → course offer.",
    "channels": ["Organic posts and clips", "Email reminders", "STU community",
                 "Paid: only after a policy check"],
    "calendar": ["Week 1: announce the class", "Week 2: one lesson clip a day",
                 "Week 3: reminders, Q&A posts", "Week 4: the class; replay for 48 hours"],
    "hooks": [
        "Free class: how to read price action on one chart, live.",
        "Bring one trade you got wrong. We'll replay it together.",
        "Entries are easy. Exits are where plans fall apart. Free class on exits.",
        "No signals, no hype: one lesson and a live replay drill.",
        "What to look at before the open, in 45 minutes.",
        "Learn the plan, then practise it. Free live class.",
        "Questions about options? Free intro class, education only.",
        "How we score practice: execution, not profit.",
        "One hour, one chart, one plan.",
        "Watch a plan get built on replay, step by step.",
    ],
    "funnels": [
        {"name": "Webinar", "steps": "Sign-up page → 3 reminder emails → live class → 48-hour "
         "replay → offer."},
        {"name": "Mini-course", "steps": "3 free lesson emails → free class invite → offer."},
        {"name": "Community", "steps": "Weekly live drill in the community → class → offer."},
    ],
    "ads": [
        {"name": "Free-class sign-up test (after a policy check)", "budget": "$5 a day for 7 "
         "days ($35), only after your yes", "concept": "A plain invite to a free education "
         "class, 18+, the risk line on the page. No returns or income language.",
         "metric": "cost per sign-up and show-up rate"},
    ],
    "lead_magnets": ["Free live class", "Class replay (48 hours, a real end time)"],
    "outreach": [],
    "partners": ["Other educators co-hosting a class (split attendees, no income claims)"],
    "scale": ["Monthly class rhythm", "Clip every class into a week of posts",
              "Track sign-ups, show-ups, sales; not views"],
    "compliance": TRADING_RULES,
    "sprint": None,
    "cost": {"usd": 35, "what": "$35 optional ad test after a policy check and your yes; a "
             "webinar tool if you don't have one (price to check)"},
    "steps": [{"kind": "human", "title": "Pick the first class date and the webinar tool"},
              {"kind": "social_post", "title": "Draft the class announcement posts",
               "params": {"channel": "facebook", "brief": "Free STU class announcement"}}],
    "sources": S_WOJO + [S_META_FIN, S_TIKTOK_FIN, S_GOOGLE_FIN, S_FTC_EARN],
}

PLANS = [STEADY_VENTURES, REPLAY, CLASSES]

SALES_TEAM = [
    {"key": "booking_link", "step": "Paste the Atom Labs Studio booking link (free 15-minute "
     "consults)"},
    {"key": "offer_sheet", "step": "Approve the offer sheet: the four offers and their "
     "ESTIMATE prices"},
    {"key": "script", "step": "Approve the call script and the objection answers"},
    {"key": "coach_pilot", "step": "Do 3 practice calls yourself with the AI sales coach "
     "(the pilot)"},
    {"key": "rep_agreement", "step": "Have the 1099 rep agreement ready ($1,000 commission "
     "per closed deal) and reviewed"},
    {"key": "first_rep", "step": "Onboard the first rep"},
    {"key": "lead_source", "step": "Decide where reps' leads come from (marketing replies "
     "and booked consults first; no bought lists)"},
    {"key": "tracking", "step": "Agree what is tracked weekly: leads, calls, bookings, deals"},
]
