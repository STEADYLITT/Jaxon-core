# ADR-137: Agency-agents proposals and Firecrawl research

Date: 2026-12-03. Status: accepted.

## Context
Steady asked for 10 to 15 proposed agents from The Agency (msitarzewski/agency-agents,
MIT licence) to appear in the Agent Factory as proposals. He also asked for a Firecrawl
research tool, capped, and labelled MOCK when there is no key.

## Decision
- **15 proposals** fit his businesses:
  - growth hacker;
  - content creator;
  - TikTok strategist;
  - Instagram curator;
  - Reddit community builder;
  - email strategist;
  - YouTube optimizer;
  - SEO specialist;
  - paid social strategist;
  - ad creative strategist;
  - offer strategist;
  - support responder;
  - finance tracker;
  - trend researcher;
  - experiment tracker.
- **Seeding:** they are seeded as draft AgentSpecs (`created_by` import, `source_ref` = the
  source file on GitHub), and on every deploy for the owner. Seeding is idempotent per name,
  and a name Steady already uses is never touched. Owners can also add them with
  `POST /agents/import-agency`.
- **Instructions:** written for Jackson's rules, not copied from the source:
  - real data with sources;
  - drafts only;
  - nothing posted, sent or paid without approval;
  - stay in the cap;
  - stop and ask when unsure.
- **Approval:** nothing runs until Steady evaluates and approves an agent. Activation still
  needs a passing sandbox evaluation, granted tools and the active-agent cap.
- **Firecrawl:** `connectors/firecrawl.py` reads one page (scrape) or one search (the top
  5 results) as clean text, read-only.
  - **Tool:** `web.firecrawl` goes through the tool gateway: grant, scope, policy, budget
    reservation, idempotency and logging. Grant config `allowed_domains` can limit pages.
  - **Caps:**
    - a reservation per call of `FIRECRAWL_CENTS_PER_CALL` (default 2 cents, ESTIMATE),
      taken from the run's budget;
    - `FIRECRAWL_DAILY_CALLS` calls a day (default 100);
    - 5 search results;
    - 20,000 characters per page.
  - **Without `FIRECRAWL_API_KEY`:** every call answers MOCK with no content and costs 0.
  - **When the key is set:** the owner's workspace gets the `web.firecrawl` grant on
    deploy, recorded in the audit log.
  - **Connections:** a "Page research (Firecrawl)" row with a read-only Test (credits
    left) and plain-words errors for 401/403, 402 (out of credits) and 429.

## Consequences
- The Agent Factory shows the 15 proposals (see `docs/city-shots/72-agency/`).
- Firecrawl couldn't be reached from the build machine (its host is blocked here), so the
  live call is unverified. The request and response shapes follow Firecrawl's v1 API and are
  tested against a mock.
