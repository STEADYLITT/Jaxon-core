# ADR-110: The Second Brain

## Context
Steady asked for a Second Brain panel: Jackson's memory as a 3D graph; customer names
shown to the owner only.

## Decision
`GET /city/brain` builds the graph from real rows: Jackson at the centre, each business,
one hub per memory kind, every active memory (owner-only memories for the owner only) and
up to 40 Whop customers who have a real name or username (never invented). Non-owners get
one "N customers" node with no names. Edges: memory to its kind and business, memories
sharing a subject key, customer to business, hubs and businesses to Jackson.

The City opens it from Jarvis ("Second Brain"): a slowly turning 3D graph whose layout is
a seeded force layout (same data, same picture), a clickable list of every node, and the
picked memory's text, epistemic status, confidence, source and date. Performance mode
draws the same layout flat in SVG.
