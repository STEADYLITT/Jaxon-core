# ADR-262: Jarvis: groups, saved talk, and asks filed where they belong

Status: proposed (Dec 31 2026). Waits on the owner's word to merge.

## Context
The owner wants to run everything by voice: say what is needed, have it land in the right
group, and open a group to see its own chat and its builds sorted by finished, being built and
not started. Typing should never be needed.
Until now a talk with Jackson lived in the browser tab and was gone on reload, and there were
no groups. Also, every Jackson page sends `Permissions-Policy: microphone=()`, which switches
the microphone off for the page, so speech could not work on them.

## Decision
- **One door:** `POST /jarvis/say` for speech and typing. The sentence is saved, then read by
  plain rules (`jarvis_words.py`): open a group, go back, rundown, remember, something to do,
  or a question. Only questions reach the thinking model.
- **Groups:** four kinds of work plus one per active business, made on first use. An ask is
  filed by its words under a kind and a company; if the words don't say, Jarvis asks once.
- **Saved is not started.** Only drafts (a post, a report) start from the sentence. Anything
  else starts on "start it", as a PLAN command that goes through routing, policy and Approvals.
- **State comes from rows.** An ask's state is read from its real run. A piece of work shows
  steps only if they were recorded, and the rundown says how old the work list is.
- **Memory:** answers get the saved conversation of that group and `recall()`. Private
  (`owner_only`) memories are never used here, because this screen is filmed.
- **Filming view:** names, emails and phone numbers are replaced on the server, before the
  screen, the voice or the model sees them. The list of names lives in the database only.
- **Secrets** said by mistake are neither saved nor sent to a model.
- **Owner only**, tenant-isolated (RLS). The worker role has no rights on these tables.
- **The screen** is `/jarvis`, served by Jackson with the console's sign-in and CSP. It is the
  only page allowed to use the microphone.

## Consequences
- The work list is a copy that something has to send in (`POST /jarvis/work`).
- Each question costs one `fast` model call, inside the existing daily and monthly limits.
- Speech recognition is the browser's own (Chrome sends the sound to Google to turn it into
  text). Clip audio playing in the room can be heard as a command, so nothing here can spend,
  send or post.
