# ADR-178: the consult kit (question sheet and follow-up email drafts)

## Context
The pilot's success line is a booked consult, then a paid deal (ADR-164). ADR-176 gave
Steady a proposal template. What was missing is the bridge between the two: what to ask
on the free 15-minute consult, and what to send after it.

## Decision
`consult_kit.py` has two parts.

The question sheet:
- It has five blocks: the job today, what done looks like, what's not in it, timing and
  people, and money.
- Each block names the proposal section it feeds.
- It says not to promise a price or a result on the call.

Three follow-up emails, after the consult:
- same day, with the proposal attached;
- day 3, offering a walk-through;
- day 8, closing the loop.

The follow-up emails:
- They wait in Preview as email drafts.
- Jackson can never send them: the existing `email_is_yours` rule refuses them.
- Amounts stay `[PRICE]`.

Routes:
- `GET /app/marketing/consult.md` downloads the sheet.
- `POST /app/marketing/consult/prepare` adds the three drafts, once.

The Home sales kit card has a button for each.

## Tests
test_consult_kit covers:
- every block feeds a real proposal section;
- no dollar amounts appear;
- three email drafts are added, once, and posting them is refused;
- a viewer can't prepare them;
- the download works;
- the kit card buttons work on desktop and phone.
