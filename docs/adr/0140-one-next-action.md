# ADR-140: One next action for Steady

Date: 2026-12-04. Status: accepted.

## Context
The Reality Test card lists many steps across two tracks. Steady had to work out for himself
which one was his to do next, and where to do it. He asked never to be left guessing.

## Decision
- `reality.first_sale_steps` lists the road to the first real sale in order. Each step is done
  or not done, read from real rows: Global Stop, start, the Whop webhook secret, the "Send a
  test event" proof, STU's Whop plan (the checkout link), Jackson's drafts, the post channel
  (Upload-Post), Steady's "Post now", and the sale. Track B follows: Shopify draft approval,
  publish, post, sale.
- Each step says who it is for:
  - `steady`: only he can do it;
  - `jackson`: Jackson is on it;
  - `wait`: there is nothing to do but wait for a buyer.
- `reality.next_action` is the first open step only Steady can do. If no such step is open,
  it is the first open step of any kind. It comes with plain words and where to do it: a
  Console tab and the section to scroll to.
- **Where it shows** (the same answer everywhere):
  - the top of the Reality Test card, which is now the first card on Home;
  - `GET /app/next` (the action and every step);
  - `GET /app/reality`;
  - `GET /app/home`;
  - the City snapshot (`next_action`), shown as a "DO THIS NEXT" strip that links to the
    right Console section.
- Console links like `#more/cx-h` or `#home/posts44` open the tab and scroll to that section.

## Consequences
Steady always sees one instruction in plain words, with a button that takes him to the right
place. It changes as soon as the underlying row changes. Nothing here sends, posts or spends.
