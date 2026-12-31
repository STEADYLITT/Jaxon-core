"""Jackson's business operating model (ADR-067; spec: claude/jackson-business-operating-model.md).

Every business Steady owns (and every one Jackson launches) is its own company:
- the Brain (its AI CEO) owns weekly goals, strategy, delegation and the numbers;
- four chiefs (CMO, CRO, COO, CFO), each with 12 named agents;
- Steady (the Boss) sits above and only appears through Human Handoff.
The 15 departments (lines.py) are the holding company's shared services every company uses.

Each agent is defined once, here, by Steady's spec (agents can't create agents):
role, playbook, hands (connections it acts through), triggers, KPIs (real rows only: no
data -> null with the reason), what it escalates, and its default autonomy level:
  0 off        - does nothing
  1 drafts     - prepares work; every outward action asks Steady
  2 in launch  - acts on its own inside an approved Launch's scope and budget
  3 standing   - also acts on the business's standing rules (its autonomy level)
Effective autonomy = min(agent level, business level) for standing rules; a Launch only
covers an agent at level 2 or more (governance.decide). Restricted actions (payments,
account creation, sensitive data, live trades) are never covered, at any level.

`kinds` are the worker task kinds that ARE this agent. An agent whose work isn't built yet
says so (`gap`); it is never shown as working.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

CHIEFS = {
    "cmo": ("AI CMO", "content, brand, ads, growth"),
    "cro": ("AI CRO", "sales, outreach, customer success"),
    "coo": ("AI COO", "delivery, operations, support"),
    "cfo": ("AI CFO", "billing, collections, finance, analytics"),
}
AUTONOMY = {0: "off", 1: "drafts only", 2: "acts inside a Launch", 3: "standing rules"}
INTERRUPTS = {
    "hot_lead": "a hot lead replied",
    "angry_customer": "an angry customer",
    "invoice_late_30": "an invoice 30 days late",
    "weird_payment": "a weird payment",
    "refund_over_limit": "a refund over the limit",
    "ai_credits_low": "AI credits running low",
}
FOLDERS = ("company", "brand", "offer", "sales", "operations", "finance", "compliance",
           "reporting")


@dataclass(frozen=True)
class Role:
    key: str
    name: str
    chief: str            # cmo/cro/coo/cfo, or "ceo" for the Brain
    role: str
    playbook: tuple[str, ...]
    kinds: tuple[str, ...] = ()          # worker task kinds that are this agent
    hands: tuple[str, ...] = ()          # connections.CONNECTORS ids it acts through
    triggers: tuple[str, ...] = ()
    kpis: tuple[str, ...] = ()
    escalates: tuple[str, ...] = ()
    autonomy: int = 1
    gap: str = ""                        # what isn't built yet (honest)
    shared: str = ""                     # holding-company department it uses
    extra: dict = field(default_factory=dict)

    @property
    def escalation(self) -> str:
        """Its escalation rule in plain words (ADR-078): every agent has one."""
        return ESCALATION[self.key]


ESCALATION = {
    "brain": ('Raises only the six interrupts to Steady; anything needing money, '
        'a send or a publish waits for his yes'),
    "content_manager": 'Off-brand or risky topics go to the CMO before anything is briefed',
    "trend_researcher": ('Uncited or doubtful trends are dropped, never passed on; big '
        'shifts go to the CMO'),
    "writer": ('A failed claims check goes back to the Content Manager; nothing '
        'unchecked is published'),
    "video_maker": ('Anything that could pass for a real person goes to the CMO; AI is '
        'always labelled'),
    "voiceover": "Any request for a real person's voice is refused and sent to the CMO",
    "publisher": 'Posts only approved content; a rejected or failed post goes to the CMO',
    "growth_manager": ("A community rule it can't meet, or a removed post, stops it and "
        'goes to the CMO'),
    "ad_writer": "A claim it can't support goes to the CMO; it never invents results",
    "ad_creative": 'Creative that fails the claims or likeness check goes back to the Ad Writer',
    "media_buyer": 'Spend outside an approved Launch or past its cap goes to Steady for a yes',
    "budget_guard": 'A tripped cap or kill rule pauses the Launch and tells Steady at once',
    "lead_capture": 'A lead without a lawful basis is not saved; unclear sources go to the CRO',
    "sales_manager": 'A hot lead goes to Steady at once; pipeline risks go to the CRO weekly',
    "speed_responder": 'A hot lead goes to Steady; no consent, no message',
    "call_booker": 'A lead who wants a call beyond the calendar goes to the CRO',
    "voice_agent": 'No consent, no call; an upset or confused caller is handed to a human',
    "follow_up": 'Stops on any reply or opt-out; a reply that needs a person goes to Sales',
    "proposal_writer": "Every proposal waits for Steady's OK before it is sent",
    "success_manager": 'An angry customer goes to Steady; a stalled customer goes to the CRO',
    "onboarding": "Access it can't grant (missing role or server) goes to the CRO",
    "check_ins": 'An unhappy customer is flagged as an angry-customer interrupt',
    "upsell_spotter": "Suggests only; every offer waits for Sales and Steady's OK",
    "review_requester": 'Asks once; never writes or rewards reviews; complaints go to Support',
    "win_back": 'One honest invite; opt-outs are final; any reply goes to Sales',
    "operations_manager": 'Work stuck over a day goes to the COO; a broken Launch goes to Steady',
    "job_starter": 'A build that fails twice stops and goes to the COO',
    "project_tracker": ('A late step is reported to the COO; anything waiting on Steady '
        'shows in his yes counter'),
    "vendor_coordinator": 'Every vendor message is a draft; Steady sends or approves it',
    "quality_check": 'Anything that fails a check is blocked and goes back to the Job Starter',
    "sop_writer": 'A process that conflicts with the rules goes to the COO before it is saved',
    "support_manager": 'An angry customer goes to Steady; a slow queue goes to the COO',
    "chat_agent": "Says it is AI; what it can't answer, or anyone upset, is handed to a human",
    "phone_support": 'Says it is AI; anyone upset or asking for a person gets a ticket for a human',
    "ticket_router": 'Angry or urgent tickets jump the queue and raise an interrupt',
    "help_center": 'An article that would promise results goes to the COO first',
    "escalation": 'Brings Steady exactly the six interrupts with the facts, nothing else',
    "billing_manager": 'A weird payment raises an interrupt; nothing is changed by hand',
    "invoicer": "Every invoice waits for Steady's OK; 30 days late raises an interrupt",
    "reminder": 'Polite at 7 and 14 days; at 30 days it raises the late-invoice interrupt',
    "payment_matcher": 'A duplicate or odd amount raises a weird-payment interrupt',
    "refund_desk": 'Every refund is a payment: Steady approves; over the limit raises an interrupt',
    "subscriptions": 'A churn spike goes to the CFO; a failed charge goes to Billing',
    "finance_manager": 'A loss-making business or a cost jump goes to the CFO and the Brain',
    "bookkeeper": "A movement that doesn't match a source row is flagged, never guessed",
    "expense_watcher": 'AI credits running low raises an interrupt',
    "cash_forecaster": 'No real recurring revenue, no forecast; it says so instead of guessing',
    "tax_prep": 'Never files; the export goes to Steady for his accountant',
    "morning_reporter": "If a number can't be measured it says so; it never fills a gap",
}


R = Role
BRAIN = R("brain", "The Brain", "ceo", "AI CEO: weekly goals, strategy, what matters, "
          "handing work to the four chiefs, owning the numbers",
          ("Every Monday: read last week's real numbers and the knowledge base",
           "Set this week's goals and assign concrete tasks to each chief",
           "Every morning: send the page (came in, went out, numbers, waiting on Steady)",
           "Escalate only the interrupts; everything else runs"),
          kinds=("plan", "weekly_plan"), hands=("models",),
          triggers=("weekly Monday 07:00", "daily 07:00", "an interrupt"),
          kpis=("revenue_30d", "tasks_done_7d", "waiting_on_yes"), autonomy=3, shared="rnd")

AGENTS: tuple[Role, ...] = (
    # --- AI CMO -----------------------------------------------------------------------------
    R("content_manager", "Content Manager", "cmo", "plans the content calendar from the "
      "week's goals and the brand folder", ("Turn the CMO's weekly goal into a dated plan",
                                            "Brief the Writer, Video Maker and Voiceover",
                                            "Send finished pieces to Publisher"),
      kinds=("content_generate",), hands=("models",), triggers=("weekly goal set",),
      kpis=("content_drafted_7d", "content_waiting"), autonomy=3, shared="marketing"),
    R("trend_researcher", "Trend Researcher", "cmo", "finds what the audience is talking "
      "about right now, with sources", ("Search trends and competitors (cited)",
                                         "Hand the top angles to the Content Manager"),
      kinds=("web_research", "clip_scout"), hands=("research", "youtube"),
      triggers=("daily", "on demand"), kpis=("research_runs_7d",), autonomy=3,
      shared="rnd"),
    R("writer", "Writer", "cmo", "writes posts, scripts and emails in the brand voice "
      "(claims and disclosure checked)", ("Write from the brief and the brand folder",
                                          "Run the claims check", "Send for review/publish"),
      kinds=("content_generate",), hands=("models",), triggers=("content brief",),
      kpis=("content_drafted_7d",), autonomy=3, shared="content"),
    R("video_maker", "Video Maker", "cmo", "makes short videos (UGC-style, clearly AI where "
      "it is AI)", ("Build the video from the script", "Check it", "Hand to Publisher"),
      kinds=("content_video",), hands=("video",), triggers=("script approved",),
      kpis=("videos_7d",), autonomy=3, shared="influencers"),
    R("voiceover", "Voiceover", "cmo", "narration with a licensed AI voice (never a real "
      "person's voice)", ("Generate the narration", "Attach it to the video or lesson"),
      kinds=("voice_generate",), hands=("voice",), triggers=("script approved",),
      kpis=("voiceovers_7d",), autonomy=3, shared="content"),
    R("publisher", "Publisher", "cmo", "posts approved content to the brand's own accounts",
      ("Post at the planned time", "Record the post id and link"),
      kinds=("content_publish", "community_announce", "day_post", "shopify_batch",
             "week_action"),
      hands=("social",),
      triggers=("content approved", "schedule"), kpis=("content_published_7d",),
      autonomy=3, shared="content"),
    R("growth_manager", "Growth Manager", "cmo", "grows the audience: rules-first community "
      "posts, followers, what's working", ("Read each community's rules first",
                                           "Post disclosed, useful posts inside the Launch",
                                           "Track the results"),
      kinds=("venture_step", "follower_snapshot"), hands=("reddit", "analytics"),
      triggers=("Launch approved", "daily"), kpis=("followers",), autonomy=3,
      shared="community"),
    R("ad_writer", "Ad Writer", "cmo", "writes ad copy (claims-checked, no fake results)",
      ("Write 3 variants per audience", "Hand to Ad Creative"), kinds=("ad_draft",),
      hands=("models",), triggers=("ad test planned",), kpis=("ads_drafted",), autonomy=3,
      shared="marketing"),
    R("ad_creative", "Ad Creative", "cmo", "builds the ad's image/video creative",
      ("Make the creative", "Attach it to the paused campaign"), kinds=("ad_creative",),
      hands=("video", "meta_ads", "tiktok_ads", "google_ads"), triggers=("ad copy ready",),
      kpis=("ads_drafted",), autonomy=3, shared="marketing"),
    R("media_buyer", "Media Buyer", "cmo", "switches campaigns on inside a Launch and reads "
      "real spend and results", ("Activate only inside a Launch with ads",
                                 "Pull spend/results daily", "Pause losers"),
      kinds=("ad_activate", "ad_insights", "ad_pause"), hands=("meta_ads", "tiktok_ads",
                                                               "google_ads"),
      triggers=("Launch with ads approved", "daily"), kpis=("ad_spend", "ad_results"),
      autonomy=3, shared="marketing"),
    R("budget_guard", "Budget Guard", "cmo", "stops spend at the Launch's caps and kill rules",
      ("Check every spend against caps", "Kill a Launch whose rules trip"),
      kinds=(), hands=("jackson", "meta_ads", "tiktok_ads", "google_ads"),
      triggers=("every spend",),
      kpis=("spend_30d",), autonomy=3,
      shared="finance", extra={"built_in": "launches.check_health + covers()"}),
    R("lead_capture", "Lead Capture", "cmo", "collects leads from public listings, forms "
      "and payments into the CRM (lawful basis recorded)", ("Import leads with their source",
                                                            "Dedupe", "Hand to Sales"),
      kinds=("web_research",), hands=("research",), triggers=("form/payment/import",),
      kpis=("leads_7d",), autonomy=3, shared="sales"),
    # --- AI CRO -----------------------------------------------------------------------------
    R("sales_manager", "Sales Manager", "cro", "runs the pipeline toward the week's revenue "
      "goal", ("Rank leads by stage and score", "Assign follow-ups and calls"),
      kinds=("outreach_prepare",), hands=("email",), triggers=("weekly goal set",),
      kpis=("pipeline_open", "won_30d"), escalates=("hot_lead",), autonomy=3,
      shared="sales"),
    R("speed_responder", "Speed Responder", "cro", "answers a new lead within minutes (email "
      "or SMS with consent)", ("Reply to the new lead", "Book or hand to Call Booker"),
      kinds=("outreach_send",), hands=("email", "sms"), triggers=("new lead",),
      kpis=("leads_7d", "replied_30d"), escalates=("hot_lead",), autonomy=3,
      shared="sales"),
    R("call_booker", "Call Booker", "cro", "books calls with leads who asked for one",
      ("Offer times", "Confirm the booking"), hands=("email",), triggers=("lead asks",),
      kpis=("meetings_30d",), autonomy=1, shared="sales",
      gap="needs a calendar connection (not built yet)"),
    R("voice_agent", "Voice Agent", "cro", "calls leads who consented to calls (says it's AI)",
      ("Call with the approved script", "Log the outcome"), kinds=("outreach_send",),
      hands=("sms",), triggers=("call consent + task",), kpis=("meetings_30d",), autonomy=1,
      shared="sales"),
    R("follow_up", "Follow-Up", "cro", "follows up leads who went quiet (with opt-out)",
      ("Send the next follow-up", "Stop on reply or opt-out"), kinds=("outreach_send",),
      hands=("email",), triggers=("no reply in 3 days",), kpis=("emails_sent_30d",),
      autonomy=3, shared="sales"),
    R("proposal_writer", "Proposal Writer", "cro", "writes proposals from the offer folder",
      ("Draft from the offer and the lead's notes", "Send for Steady's OK"), hands=("models",),
      triggers=("lead at meeting stage",), kpis=("proposals_open",), autonomy=1,
      shared="agency", gap="proposals are drafted in chat today; no proposal record yet"),
    R("success_manager", "Success Manager", "cro", "keeps customers getting results",
      ("Watch member status", "Plan check-ins", "Draft a thank-you for every sale"),
      kinds=("whop_sync", "sale_thanks"), hands=("whop", "email"),
      triggers=("daily", "Whop sale"), kpis=("members_active",), escalates=("angry_customer",),
      autonomy=3, shared="courses"),
    R("onboarding", "Onboarding", "cro", "welcomes new customers and gives them access",
      ("Give community access", "Draft the welcome (Steady approves)"),
      kinds=("community_sync", "sale_onboard"),
      hands=("whop", "discord", "telegram", "email"), triggers=("new member", "Whop sale"),
      kpis=("members_active",), autonomy=3, shared="community"),
    R("check_ins", "Check-Ins", "cro", "checks in on customers at set points",
      ("Send the check-in", "Flag anyone unhappy"), kinds=("outreach_send",), hands=("email",),
      triggers=("day 7 / day 30",), kpis=("emails_sent_30d",), escalates=("angry_customer",),
      autonomy=3, shared="community"),
    R("upsell_spotter", "Upsell Spotter", "cro", "spots customers ready for the next offer",
      ("Find active members past day 30", "Suggest the next offer to Sales"),
      hands=("whop",), triggers=("weekly",), kpis=("members_active",), autonomy=1,
      shared="sales", gap="reads members today; the offer ladder is set in /offer"),
    R("review_requester", "Review Requester", "cro", "asks happy customers for an honest "
      "review (never fake, never incentivised)", ("Ask once", "Never write reviews"),
      kinds=("outreach_send",), hands=("email",), triggers=("happy check-in",),
      kpis=("emails_sent_30d",), autonomy=1, shared="community"),
    R("win_back", "Win-Back", "cro", "invites cancelled customers back (with opt-out)",
      ("Find cancellations", "Draft one honest invite (offer pushes too)"),
      kinds=("outreach_send", "offer_draft"),
      hands=("email", "whop"), triggers=("cancellation",), kpis=("members_lost_30d",),
      autonomy=1, shared="sales"),
    # --- AI COO -----------------------------------------------------------------------------
    R("operations_manager", "Operations Manager", "coo", "runs delivery to the week's goal",
      ("Turn the goal into jobs", "Unblock stuck work"), kinds=("venture_step",),
      hands=("jackson",), triggers=("weekly goal set",),
      kpis=("tasks_done_7d", "tasks_failed_7d"), autonomy=3,
      shared="factory"),
    R("job_starter", "Job Starter", "coo", "starts the build for a sold job (course, site, "
      "store, app)", ("Start the build in a sandbox", "Hand to Quality Check"),
      kinds=("course_build", "site_build", "store_build", "repo_push"),
      hands=("models", "hosting", "github", "shopify"), triggers=("sale / Launch",),
      kpis=("builds_30d",), autonomy=3, shared="factory"),
    R("project_tracker", "Project Tracker", "coo", "tracks every job's steps and deadlines",
      ("Watch Launch steps and runs", "Report what's late"), kinds=("venture_step",),
      hands=("jackson",), triggers=("hourly",), kpis=("launches_active",), autonomy=3,
      shared="factory"),
    R("vendor_coordinator", "Vendor Coordinator", "coo", "deals with suppliers and "
      "contractors through Human Handoff", ("Draft the request", "Steady sends or approves"),
      hands=("email",), triggers=("vendor needed",), kpis=("waiting_on_yes",), autonomy=1,
      shared="ecommerce",
      gap="vendor contacts are a Human Handoff today"),
    R("quality_check", "Quality Check", "coo", "checks every deliverable before it ships "
      "(claims, links, accessibility)", ("Run the checks", "Block anything that fails"),
      kinds=("course_build", "site_build"), hands=("jackson",), triggers=("build done",),
      kpis=("checks_failed_30d",), autonomy=3, shared="factory"),
    R("sop_writer", "SOP Writer", "coo", "writes how-we-do-it pages into /operations",
      ("Write the SOP from what was done", "Save it to the knowledge base"),
      hands=("models",), kinds=("weekly_plan",), triggers=("new process",),
      kpis=("knowledge_docs",), autonomy=3,
      shared="factory"),
    R("support_manager", "Support Manager", "coo", "owns the support queue and response "
      "times", ("Watch open tickets", "Escalate angry customers"), hands=("email",),
      kinds=("signal_scan",), triggers=("ticket opened",), kpis=("tickets_open",),
      escalates=("angry_customer",), autonomy=3, shared="community"),
    R("chat_agent", "Chat Agent", "coo", "answers customer chat from the help center (says "
      "it's AI)", ("Answer from /offer and the help center", "Hand off what it can't answer"),
      hands=("discord", "telegram"), triggers=("message",), kpis=("tickets_open",),
      escalates=("angry_customer",), autonomy=1, shared="community",
      gap="answers drafted from the help center arrive with phase 3"),
    R("phone_support", "Phone Support", "coo", "answers calls and texts (says it's AI)",
      ("Answer or take a message", "Open a ticket"), hands=("sms",),
      triggers=("inbound call/SMS",), kpis=("tickets_open",), escalates=("angry_customer",),
      autonomy=1, shared="community",
      extra={"built_in": "Twilio inbound texts open tickets"}),
    R("ticket_router", "Ticket Router", "coo", "sorts tickets to the right agent",
      ("Tag and route", "Flag angry or urgent"), kinds=("signal_scan",),
      hands=("jackson",), triggers=("ticket opened",), kpis=("tickets_open",),
      escalates=("angry_customer",),
      autonomy=3, shared="community"),
    R("help_center", "Help Center", "coo", "keeps the help articles current in /operations",
      ("Write an article for each repeated question",), hands=("models",),
      triggers=("repeated question",), kpis=("knowledge_docs",), autonomy=3,
      gap="writes help pages from phase 3 (weekly rhythm)",
      shared="content"),
    R("escalation", "Escalation", "coo", "brings Steady exactly the interrupts, nothing else",
      ("Raise the interrupt with the facts", "Wait for Steady's yes"),
      kinds=("signal_scan",), hands=("jackson", "email"), triggers=tuple(INTERRUPTS.values()),
      kpis=("interrupts_open", "waiting_on_yes"),
      escalates=tuple(INTERRUPTS), autonomy=3,
      shared="rnd"),
    # --- AI CFO -----------------------------------------------------------------------------
    R("billing_manager", "Billing Manager", "cfo", "owns billing: every sale recorded once",
      ("Import sales as reported", "Match them to customers"), kinds=("whop_sync",),
      hands=("whop",), triggers=("payment webhook", "daily"), kpis=("revenue_30d",),
      escalates=("weird_payment",), autonomy=3, shared="finance"),
    R("invoicer", "Invoicer", "cfo", "issues invoices for services sold",
      ("Draft the invoice", "Send it after Steady's OK"), hands=("email",),
      triggers=("job sold",), kpis=("invoices_open",), escalates=("invoice_late_30",),
      autonomy=1, shared="finance",
      extra={"built_in": "invoices in the Signal server; Steady marks them sent"}),
    R("reminder", "Reminder", "cfo", "reminds customers of unpaid invoices (polite, with "
      "opt-out)", ("Remind at 7/14/30 days", "Escalate at 30 days"), hands=("email",),
      kinds=("invoice_remind",), triggers=("invoice overdue",), kpis=("invoices_overdue",),
      escalates=("invoice_late_30",), autonomy=3, shared="finance"),
    R("payment_matcher", "Payment Matcher", "cfo", "matches payments to sales and flags odd "
      "ones", ("Match each payment", "Flag duplicates/odd amounts"),
      kinds=("whop_sync", "receipt_check"), hands=("whop",), triggers=("payment",),
      kpis=("revenue_30d",),
      escalates=("weird_payment",), autonomy=3, shared="finance"),
    R("refund_desk", "Refund Desk", "cfo", "handles refund requests (over the limit goes to "
      "Steady; refunds are payments, always approved)", ("Check the request",
                                                         "Ask Steady to approve"),
      hands=("whop",), kinds=("refund_prepare",), triggers=("refund request",),
      kpis=("refunds_30d",),
      escalates=("refund_over_limit",), autonomy=1,
      shared="finance"),
    R("subscriptions", "Subscriptions", "cfo", "tracks active and cancelled subscriptions",
      ("Read memberships", "Report churn"), kinds=("whop_sync",), hands=("whop",),
      triggers=("daily",), kpis=("members_active", "members_lost_30d"), autonomy=3,
      shared="finance"),
    R("finance_manager", "Finance Manager", "cfo", "owns the P&L from real rows",
      ("Revenue minus costs, by business", "Report weekly"), kinds=("weekly_plan",),
      hands=("jackson", "whop"), triggers=("weekly",),
      kpis=("revenue_30d", "spend_30d"), autonomy=3,
      shared="finance"),
    R("bookkeeper", "Bookkeeper", "cfo", "records every money movement exactly once",
      ("Record payouts and sales as reported",), kinds=("clip_payouts_import",
                                                       "creator_earnings_import"),
      hands=("clip_payouts", "creator_earnings"), triggers=("import",),
      kpis=("payouts_30d",), autonomy=3, shared="finance"),
    R("expense_watcher", "Expense Watcher", "cfo", "watches model and tool spend",
      ("Sum model + tool spend", "Warn when credits run low"), kinds=("signal_scan",),
      hands=("jackson", "models"), triggers=("hourly",),
      kpis=("model_spend_30d", "spend_30d"), escalates=("ai_credits_low",), autonomy=3,
      shared="finance"),
    R("cash_forecaster", "Cash Forecaster", "cfo", "projects cash only from real recurring "
      "revenue (no data, no forecast)", ("Project from active subscriptions",),
      hands=("whop",), triggers=("weekly",), kpis=("members_active",), autonomy=3, shared="finance",
      gap="needs subscription prices from Whop plans before it projects"),
    R("tax_prep", "Tax Prep", "cfo", "keeps a clean export for the accountant (never files)",
      ("Export revenue and costs by month",), hands=("jackson",), triggers=("monthly",),
      kpis=("revenue_30d", "spend_30d"),
      autonomy=1, shared="finance",
      extra={"built_in": "month-by-month CSV export on the company page"}),
    R("morning_reporter", "Morning Reporter", "cfo", "sends the morning page",
      ("What came in, what went out, the numbers, what's waiting on Steady",),
      kinds=("idea_scan", "daily_report"), hands=("email",), triggers=("daily 07:00",),
      kpis=("waiting_on_yes",), autonomy=3, shared="finance"),
)
BY_KEY = {a.key: a for a in (BRAIN, *AGENTS)}
INTERNAL = {"jackson": "Jackson (internal: its own records, no outside service)"}
assert all(sum(1 for a in AGENTS if a.chief == c) == 12 for c in CHIEFS), "12 per chief"


# --- KPIs: real rows only -----------------------------------------------------------------

def _k(label, value, unit="", source="", note=""):
    return {"label": label, "value": value, "unit": unit, "source": source, "note": note}


def _real_email():
    from .realdata import real_email

    return real_email()


def kpis(db, tenant_id, business_id, keys) -> dict[str, dict]:
    from .connections import BY_ID, missing
    from .models import (
        AdCampaign,
        Contact,
        ContentItem,
        KnowledgeDoc,
        Launch,
        LedgerEntry,
        ModelUsage,
        OutreachCampaign,
        OutreachMessage,
        PayoutLine,
        RevenueEntry,
        Task,
        WhopMember,
        WorkflowRun,
    )

    now = datetime.now(UTC)
    d7, d30 = now - timedelta(days=7), now - timedelta(days=30)
    runs = select(WorkflowRun.id).where(WorkflowRun.tenant_id == tenant_id,
                                        WorkflowRun.business_id == business_id)

    def n(q):
        return int(db.scalar(q) or 0)

    def tasks(kinds, status="succeeded", since=d7):
        return n(select(func.count()).select_from(Task).where(
            Task.run_id.in_(runs), Task.status == status, Task.finished_at >= since,
            *([Task.kind.in_(kinds)] if kinds else [])))

    def content(statuses, since=d7):
        from .realdata import real_post

        q = select(func.count()).select_from(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == business_id,
            ContentItem.status.in_(statuses), ContentItem.updated_at >= since)
        return n(q.where(real_post()) if statuses == ("published",) else q)

    def contacts(**w):
        q = select(func.count()).select_from(Contact).where(
            Contact.tenant_id == tenant_id, Contact.business_id == business_id)
        if "since" in w:
            q = q.where(Contact.created_at >= w["since"])
        if "stages" in w:
            q = q.where(Contact.stage.in_(w["stages"]))
        return n(q)

    def whop(fn):
        from .connectors.whop import ACCESS

        if not n(select(func.count()).select_from(WhopMember).where(
                WhopMember.tenant_id == tenant_id, WhopMember.business_id == business_id)):
            why = "needs WHOP_API_KEY" if missing(BY_ID["whop"]) else \
                "no Whop members linked to this business yet"
            return None, why
        return fn(ACCESS), ""

    def money(kind, since=d30):
        rows = db.execute(select(RevenueEntry.currency, func.sum(RevenueEntry.amount_cents))
                          .where(RevenueEntry.tenant_id == tenant_id,
                                 RevenueEntry.business_id == business_id,
                                 RevenueEntry.kind == kind, RevenueEntry.created_at >= since)
                          .group_by(RevenueEntry.currency)).all()
        return {c: int(v) / 100 for c, v in rows}

    out: dict[str, dict] = {}
    for k in dict.fromkeys(keys):
        if k == "revenue_30d":
            m = money("actual")
            out[k] = (_k("Revenue (30 days)", m.get("USD", 0.0), "USD", "revenue_entries")
                      if m else _k("Revenue (30 days)", None, "USD", "",
                                   "no sales recorded for this business yet"))
        elif k == "refunds_30d":
            m = money("refund")
            out[k] = _k("Refunds (30 days)", m.get("USD", 0.0) if m else 0.0, "USD",
                        "revenue_entries")
        elif k == "tasks_done_7d":
            out[k] = _k("Tasks done (7 days)", tasks(None), "", "tasks")
        elif k == "tasks_failed_7d":
            out[k] = _k("Tasks failed (7 days)", tasks(None, "failed"), "", "tasks")
        elif k == "waiting_on_yes":
            out[k] = _k("Waiting on your yes", waiting_on_yes(db, tenant_id, business_id), "",
                        "approvals + launch asks")
        elif k == "content_drafted_7d":
            out[k] = _k("Content drafted (7 days)", content(
                ("draft", "in_review", "approved", "scheduled", "published")), "",
                "content_items")
        elif k == "content_waiting":
            out[k] = _k("Content waiting for review", content(
                ("in_review",), datetime(2000, 1, 1, tzinfo=UTC)), "", "content_items")
        elif k == "content_published_7d":
            out[k] = _k("Posts published (7 days)", content(("published",)), "",
                        "content_items")
        elif k == "videos_7d":
            out[k] = _k("Videos made (7 days)", tasks(("content_video",)), "", "tasks")
        elif k == "voiceovers_7d":
            out[k] = _k("Voiceovers (7 days)", tasks(("voice_generate",)), "", "tasks")
        elif k == "research_runs_7d":
            out[k] = _k("Research runs (7 days)", tasks(("web_research", "clip_scout",
                                                         "idea_scan")), "", "tasks")
        elif k == "followers":
            from .followers import growth

            g = growth(db, tenant_id)
            out[k] = (_k("Followers (all accounts)", g["followers_now"], "",
                         "follower_snapshots") if g["accounts"] else
                      _k("Followers (all accounts)", None, "", "",
                         "no follower reading yet (PLATFORM_ANALYTICS)"))
        elif k in ("ads_drafted", "ad_spend", "ad_results"):
            q = select(func.count(), func.coalesce(func.sum(AdCampaign.spend_cents_reported), 0),
                       func.coalesce(func.sum(AdCampaign.results), 0)).where(
                AdCampaign.tenant_id == tenant_id, AdCampaign.business_id == business_id)
            c, spend, res = db.execute(q).one()
            out[k] = {"ads_drafted": _k("Ad campaigns", int(c), "", "ad_campaigns"),
                      "ad_spend": _k("Ad spend (reported)", int(spend) / 100, "USD",
                                     "ad_campaigns"),
                      "ad_results": _k("Ad results (reported)", int(res), "",
                                       "ad_campaigns")}[k]
        elif k == "spend_30d":
            v = n(select(func.coalesce(func.sum(LedgerEntry.amount_cents), 0)).where(
                LedgerEntry.run_id.in_(runs), LedgerEntry.kind == "commit",
                LedgerEntry.created_at >= d30))
            out[k] = _k("Tool & ad spend (30 days)", v / 100, "USD", "ledger_entries")
        elif k == "model_spend_30d":
            v = n(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
                ModelUsage.run_id.in_(runs), ModelUsage.created_at >= d30))
            out[k] = _k("AI model spend (30 days)", round(v / 1e6, 2), "USD", "model_usage")
        elif k == "leads_7d":
            out[k] = _k("New leads (7 days)", contacts(since=d7), "", "contacts")
        elif k == "pipeline_open":
            out[k] = _k("Open pipeline", contacts(stages=("new", "contacted", "replied",
                                                         "meeting", "proposal")), "",
                        "contacts")
        elif k == "replied_30d":
            out[k] = _k("Leads who replied", contacts(stages=("replied",)), "", "contacts")
        elif k == "meetings_30d":
            out[k] = _k("Leads at meeting stage", contacts(stages=("meeting",)), "",
                        "contacts")
        elif k == "proposals_open":
            out[k] = _k("Leads at proposal stage", contacts(stages=("proposal",)), "",
                        "contacts")
        elif k == "won_30d":
            out[k] = _k("Won", contacts(stages=("won",)), "", "contacts")
        elif k == "emails_sent_30d":
            out[k] = _k("Emails sent (30 days)", n(
                select(func.count()).select_from(OutreachMessage).where(
                    OutreachMessage.tenant_id == tenant_id, OutreachMessage.status == "sent",
                    OutreachMessage.sent_at >= d30, _real_email(),
                    OutreachMessage.campaign_id.in_(select(OutreachCampaign.id).where(
                        OutreachCampaign.business_id == business_id)))), "",
                "outreach_messages")
        elif k in ("members_active", "members_lost_30d"):
            if k == "members_active":
                v, why = whop(lambda acc: n(select(func.count()).select_from(WhopMember).where(
                    WhopMember.tenant_id == tenant_id, WhopMember.business_id == business_id,
                    WhopMember.status.in_(acc))))
                out[k] = _k("Active members", v, "", "whop_members" if v is not None else "",
                            why)
            else:
                v, why = whop(lambda acc: n(select(func.count()).select_from(WhopMember).where(
                    WhopMember.tenant_id == tenant_id, WhopMember.business_id == business_id,
                    WhopMember.status.not_in(acc), WhopMember.updated_at >= d30)))
                out[k] = _k("Members lost (30 days)", v, "",
                            "whop_members" if v is not None else "", why)
        elif k == "builds_30d":
            out[k] = _k("Builds (30 days)", tasks(("course_build", "site_build", "store_build",
                                                   "repo_push"), since=d30), "", "tasks")
        elif k == "checks_failed_30d":
            out[k] = _k("Builds that failed checks (30 days)", tasks(
                ("course_build", "site_build"), "failed", d30), "", "tasks")
        elif k == "launches_active":
            out[k] = _k("Active launches", n(select(func.count()).select_from(Launch).where(
                Launch.tenant_id == tenant_id, Launch.business_id == business_id,
                Launch.status == "active")), "", "launches")
        elif k == "knowledge_docs":
            out[k] = _k("Knowledge pages", n(select(func.count()).select_from(KnowledgeDoc)
                                             .where(KnowledgeDoc.tenant_id == tenant_id,
                                                    KnowledgeDoc.business_id == business_id)),
                        "", "knowledge_docs")
        elif k == "payouts_30d":
            v = n(select(func.coalesce(func.sum(PayoutLine.amount_cents), 0)).where(
                PayoutLine.tenant_id == tenant_id, PayoutLine.business_id == business_id,
                PayoutLine.created_at >= d30))
            out[k] = _k("Payouts recorded (30 days)", v / 100, "USD", "payout_lines")
        elif k == "tickets_open":
            from .models import Ticket

            out[k] = _k("Open tickets", n(select(func.count()).select_from(Ticket).where(
                Ticket.tenant_id == tenant_id, Ticket.business_id == business_id,
                Ticket.status == "open")), "", "tickets")
        elif k in ("invoices_open", "invoices_overdue"):
            from .models import Invoice

            q = select(func.count()).select_from(Invoice).where(
                Invoice.tenant_id == tenant_id, Invoice.business_id == business_id,
                Invoice.status == "sent")
            if k == "invoices_overdue":
                q = q.where(Invoice.due_at < now)
            out[k] = _k("Overdue invoices" if k == "invoices_overdue" else "Open invoices",
                        n(q), "", "invoices")
        elif k == "interrupts_open":
            from .models import Interrupt

            out[k] = _k("Open interrupts", n(select(func.count()).select_from(Interrupt).where(
                Interrupt.tenant_id == tenant_id, Interrupt.business_id == business_id,
                Interrupt.status == "open")), "", "interrupts")
        else:
            out[k] = _k(k, None, "", "", "not measured yet")
    return out


def waiting_on_yes(db, tenant_id, business_id=None) -> int:
    """Approvals pending, venture asks, proposed launches and open interrupts."""
    from .models import Approval, Launch, LaunchStep, WorkflowRun

    qa = select(func.count()).select_from(Approval).join(
        WorkflowRun, WorkflowRun.id == Approval.run_id).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")
    qs = select(func.count()).select_from(LaunchStep).join(
        Launch, Launch.id == LaunchStep.launch_id).where(
        LaunchStep.tenant_id == tenant_id, LaunchStep.status == "waiting_human",
        Launch.status == "active")
    qp = select(func.count()).select_from(Launch).where(
        Launch.tenant_id == tenant_id, Launch.status == "proposed")
    if business_id is not None:
        qa = qa.where(WorkflowRun.business_id == business_id)
        qs = qs.where(Launch.business_id == business_id)
        qp = qp.where(Launch.business_id == business_id)
    from .models import Interrupt

    qi = select(func.count()).select_from(Interrupt).where(Interrupt.tenant_id == tenant_id,
                                                           Interrupt.status == "open")
    if business_id is not None:
        qi = qi.where(Interrupt.business_id == business_id)
    return sum(int(db.scalar(q) or 0) for q in (qa, qs, qp, qi))


# --- Agent status and autonomy -------------------------------------------------------------

def agent_state(a: Role, overrides: dict, business_level: int) -> dict:
    from .connections import BY_ID, missing
    from .worker import default_handlers

    handlers = default_handlers()
    built = bool(a.kinds) and all(k in handlers for k in a.kinds) or bool(a.extra.get(
        "built_in"))
    need = sorted({v for h in a.hands if h in BY_ID for v in missing(BY_ID[h])})
    level = overrides.get(a.key, a.autonomy)
    if not built:
        status = "not built"
    elif level == 0:
        status = "off"
    elif need and a.hands and not any(h in INTERNAL for h in a.hands) and all(
            missing(BY_ID[h]) for h in a.hands if h in BY_ID):  # internal work needs no key
        status = "needs keys"
    else:
        status = "ready"
    return {"key": a.key, "name": a.name, "chief": a.chief, "role": a.role,
            "playbook": list(a.playbook), "kinds": list(a.kinds), "hands": list(a.hands),
            "triggers": list(a.triggers), "escalates": [INTERRUPTS[e] for e in a.escalates],
            "escalation": a.escalation,
            "autonomy": level, "autonomy_label": AUTONOMY[level],
            "effective_standing": min(level, business_level), "status": status,
            "needs": need if status == "needs keys" else [],
            "gap": (a.gap or "arrives in a later phase of the operating model") if not built
            else "",
            "shared_service": a.shared}


def agent_for_kind(kind: str) -> Role | None:
    """The company agent a task kind runs as (first match in chief order)."""
    for a in (BRAIN, *AGENTS):
        if kind in a.kinds:
            return a
    return None


def autonomy_for(db, business_id, kind: str) -> int | None:
    """The owner-set autonomy of the agent this task kind runs as, or None."""
    from .models import CompanyAgent

    a = agent_for_kind(kind)
    if a is None or business_id is None:
        return None
    v = db.scalar(select(CompanyAgent.autonomy).where(CompanyAgent.business_id == business_id,
                                                      CompanyAgent.key == a.key))
    return a.autonomy if v is None else v
