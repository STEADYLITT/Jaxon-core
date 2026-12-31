## How AI Search Works

Each engine cites from a search index (Google's for AI Overviews and Gemini, Bing-based for ChatGPT and Copilot, Brave's for Claude), so confirm priority pages are in the index behind each engine the user cares about before any content work. Traditional SEO gets you ranked; AI SEO gets you **cited**, and strong rankings still predict AI visibility, so treat structure as a layer on top of SEO. Google says AI Overviews and AI Mode need no special markup or separate AI content, while ChatGPT, Claude, Perplexity, and Copilot reward extractable structure; AI search also fans each query out into related queries, so cover the full topical cluster.

---

## AI Visibility Audit

Before optimizing, assess your current AI search presence.

### Step 1: Check AI Answers for Your Key Queries

Test 10-20 of your most important queries across platforms:

| Query | Google AI Overview | ChatGPT | Perplexity | You Cited? | Competitors Cited? |
|-------|:-----------------:|:-------:|:----------:|:----------:|:-----------------:|
| [query 1] | Yes/No | Yes/No | Yes/No | Yes/No | [who] |
| [query 2] | Yes/No | Yes/No | Yes/No | Yes/No | [who] |

**Query types to test**, spread across buyer awareness stages and written the way people actually type into a chat box:
- Problem-aware: "How do I [problem your product solves]?"
- Solution-aware: "What is [your product category]?" / "Best [category] for [use case]"
- Product-aware: "[Your brand] vs [competitor]" / "Is [your brand] good for [use case]?"
- Most aware: "[Your brand] pricing" / "Does [your brand] integrate with [tool]?"

Keep the list to prompts that would change revenue. A citation for a glossary question ("what is gross profit?") rarely sells anything. Track prompts like keywords: collapse wording variants of the same intent into one core prompt, then run each several times.

### Step 2: Analyze Citation Patterns

When your competitors get cited and you don't, examine:
- **Content structure** — Is their content more extractable?
- **Authority signals** — Do they have more citations, stats, expert quotes?
- **Freshness** — Is their content more recently updated?
- **Schema markup** — Do they have structured data you're missing?
- **Third-party presence** — Are they cited via Wikipedia, Reddit, review sites?

**Turn findings into work.** If an assistant states something wrong or vague about you, the page that should state that fact isn't saying it plainly; fix that page first. If you're absent, the sources it cites for the prompt are your target list for PR, review sites, and directories.

### Step 3: Content Extractability Check

For each priority page, verify:

| Check | Pass/Fail |
|-------|-----------|
| Clear definition in first paragraph? | |
| Self-contained answer blocks (work without surrounding context)? | |
| Statistics with sources cited? | |
| Comparison tables for "[X] vs [Y]" queries? | |
| FAQ section with natural-language questions? | |
| Supported structured data matching visible content (e.g., Article, Product, Organization)? | |
| Expert attribution (author name, credentials)? | |
| Recently updated (within 6 months)? | |
| Heading structure matches query patterns? | |
| AI crawler policy matches discovery and training goals? | |

### Step 4: AI Bot Access Check

Audit AI user agents by purpose. Search-discovery, user-triggered retrieval, model-training, and product-control tokens are not interchangeable:

- **Search discovery:** `OAI-SearchBot` (ChatGPT), `PerplexityBot`, `Claude-SearchBot`, `meta-webindexer` (Meta AI), and the conventional search crawlers (`Googlebot`, `Bingbot`) that feed an answer product
- **User-triggered retrieval:** `ChatGPT-User`, `Claude-User`, `Perplexity-User`, and `meta-externalfetcher`; vendor handling can differ from automatic crawlers, so verify the current documentation
- **Potential model training:** `GPTBot`, `ClaudeBot`, and `meta-externalagent`
- **Google product controls:** `Google-Extended` covers certain training and grounding uses; Search Console separately controls Search generative AI inclusion. Check the EEA aggregator/supplier eligibility and control scope before recommending an opt-out.

---

## Optimization Strategy

### The Three Pillars

### Pillar 1: Structure — Make Content Extractable

AI systems extract passages, not pages. Every key claim should work as a standalone statement.

**Content block patterns:**
- **Definition blocks** for "What is X?" queries
- **Step-by-step blocks** for "How to X" queries
- **Comparison tables** for "X vs Y" queries
- **Pros/cons blocks** for evaluation queries
- **FAQ blocks** for common questions
- **Statistic blocks** with cited sources

**Structural rules:**
- Lead every section with a direct answer (don't bury it)
- Keep key answer passages short (40-60 words is a common heuristic; no study has measured an optimum)
- Use H2/H3 headings that match how people phrase queries
- Tables beat prose for comparison content
- Numbered lists beat paragraphs for process content
- Each paragraph should convey one clear idea

### Pillar 2: Authority — Make Content Citable

AI systems prefer sources they can trust. Build citation-worthiness.

**The Princeton GEO research** (KDD 2024; GEO-bench; percentages derived from Table 1's position-adjusted word count scores against the unoptimized baseline) ranked 9 optimization methods:

| Method | Visibility Boost | How to Apply |
|--------|:---------------:|--------------|
| **Add quotations** | +41% | Expert quotes with name and title |
| **Add statistics** | +31% | Include specific numbers with sources |
| **Fluency optimization** | +28% | Improve readability and flow |
| **Cite sources** | +27% | Add authoritative references with links |
| **Technical terms** | +18% | Use domain-specific terminology |
| **Easy-to-understand** | +14% | Simplify complex concepts |
| **Authoritative tone** | +10% | Write with demonstrated expertise |
| **Unique vocabulary** | +6% | Increase word diversity |
| ~~Keyword stuffing~~ | **-8%** | **Actively hurts AI visibility** |

**Best combination:** Fluency + Statistics = maximum boost. Rank matters: citing sources lifted a 5th-ranked site's visibility 115% but cut top-ranked sites' visibility 30%.

**Statistics and data** (+31% in the study)
- Include specific numbers with sources
- Cite original research, not summaries of research
- Add dates to all statistics
- Original data beats aggregated data

**Expert attribution** (quotations: +41% in the study)
- Named authors with credentials
- Expert quotes with titles and organizations
- "According to [Source]" framing for claims
- Author bios with relevant expertise

**Freshness signals**
- Review time-sensitive facts, examples, pricing, and sources when they change, and record what materially changed. A review schedule alone does not make a page newly updated.
- Change the visible "Last updated" date and `dateModified` only after substantive content edits. A date/year swap, typo fix, template rebuild, or redeploy alone does not qualify. See Google's people-first content guidance.
- Preserve the original `datePublished`. Keep equivalent visible and structured publication/update dates consistent, including timezone when supplied; see Google's byline-date guidance.

**E-E-A-T alignment**
- First-hand experience demonstrated
- Specific, detailed information (not generic)
- Transparent sourcing and methodology
- Clear author expertise for the topic

### Pillar 3: Presence — Be Where AI Looks

**Third-party surfaces to cover:**
- Wikipedia (7.8% of ChatGPT citations in Profound's Aug 2024–Jun 2025 data)
- Industry publications and guest posts
- Review sites (G2, Capterra, TrustRadius for B2B SaaS)
- YouTube (frequently cited by Google AI Overviews)
- Podcasts (episodes get transcribed, show notes published — both get crawled and cited)
- Quora answers

**Actions:**
- Ensure your Wikipedia page is accurate and current
- Participate authentically in Reddit communities — but as one surface in a portfolio, never the whole strategy (citation mixes shift overnight with retrieval updates)
- Get featured in industry roundups and comparison articles
- Guest on podcasts in your category (prep with the public-relations skill's podcast guest prep)
- Answer relevant Quora questions with depth
