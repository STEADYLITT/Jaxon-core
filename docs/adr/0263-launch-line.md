# ADR-263: the launch line: read back, then an okay

Status: proposed (Dec 31 2026). Waits on the owner's word to merge.

## Context
The owner wants one screen per company with a box for each thing going out today, joined by a
line, and to set it all off by saying okay. Speech is easy to mishear, the room is being
filmed, and some boxes spend money.

## Decision
- **What a box may hold** is unchanged from before: posts approved word for word in Preview,
  ads drafted inside an active Launch, and email campaigns lined up on purpose (ADR-264). One
  post per channel per okay.
- **An okay answers a reading.** Jarvis reads out the counts and the money. That reading is a
  row with a fingerprint of every item. An okay counts only for that reading, from the same
  person, for about 40 seconds after the voice stops, once. If anything changed, nothing goes
  and it is read again. "Okay" with no open reading only starts one.
- **A plain okay only.** Any other words with it mean no.
- **Money needs three things:** a private phrase, a daily limit and a total limit. With any of
  them missing nothing that spends can start. The phrase is kept as a salted scrypt hash and is
  never written to a chat, a log or an audit row. Three wrong tries lock spending for 15
  minutes; replacing the phrase without the old one locks it for 24 hours. Raising a limit needs
  the phrase, lowering one doesn't.
- **The most it could cost** is what limits are checked against: every day left in the Launch at
  the platform's worst case (Google may spend twice a daily budget on a busy day).
- **Holding** a box keeps it back until it is let go, and pauses what is already running there.
  A stop never needs an okay.
- Everything still goes through policy, Safeguards and the Launch caps in the worker. The okay
  adds a check, it removes none. Global Stop wins.
- "Going out now" means the job started. "Out" is only said when the platform said yes.

## Consequences
- A recording of the owner saying the phrase could be played back while a reading is open on the
  signed-in screen. The limits cap what that could cost. Cut the phrase out of published clips.
