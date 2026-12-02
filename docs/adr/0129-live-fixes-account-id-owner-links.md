# ADR-129: fixes from the live Console (Whop account_id, research links, Apify card)

## Context
Claude looked at the live Console for Steady and found:
1. The Whop sync failing with Whop's own message: "Whop refused the product list: Use
   account_id instead of company_id."
2. The Research Scout failing on every source with "tool 'web.fetch' is not granted for
   this business". The source links also ended in a trailing comma.
3. No REALITY TEST card on the live Home.
4. An Apify approval waiting with a cap under $0.50.

## Decision
1. **Whop:** every list call sends `account_id=biz_...` (`WHOP_COMPANY_ID` or Steady's
   company). This follows Whop's own error message.
2. **Research links:**
   - Links are cleaned where people type them: trailing sentence punctuation (`.,;:!?` and
     an unbalanced `)`) is never part of a link (`urls.py`). The router, the research
     endpoint and the idea scan all use it.
   - `web.fetch` may read exactly a page the owner linked in this command: the task's
     `urls`, which come from the owner's own text. It is read-only, that host only, and
     never follows redirects. This is logged as `tool.allowed` with the reason "a link the
     owner gave".
   - Any other page still needs a `web.fetch` grant with an allowlist.
3. **Reality card:** #113 went live at 17:49 UTC on 2 Dec (`/health` commit `492b5ba`), and
   the live Console's scripts contain the card (`no-store`, so no stale cache). The live
   look was most likely taken before that deploy.
4. **Apify card:**
   - New cards say in plain words that Apify may charge at most the cap ($0.50 is Apify's
     smallest allowed cap), usually less, and that nothing else is spent or posted.
   - A card made before the fix with a smaller cap shows a note: it would be refused. If
     approved, Jackson asks once more at $0.50, so it can never charge more than a card
     Steady approved.
