# ADR-261: Marketing playbooks for the workers, and motion videos with HyperFrames

Status: proposed (Dec 24 2026).

## Context

Steady shared a video listing AI marketing tools and asked to "hook everything to Jackson".
Two of them are free and open source, and fill real gaps:

- **Marketing Skills** (github.com/coreyhaines31/marketingskills, MIT, commit 52e78c7):
  written know-how for copy, offers, ads, email and research. Jackson's 245 org-chart agents
  (ADR-259) each had a one-line job and one shared instruction, so their drafts were generic.
- **HyperFrames** (github.com/heygen-com/hyperframes, by HeyGen, Apache 2.0): turns an HTML
  page into an MP4. Jackson could only make video by paying per second (fal, Veo).

## Decision

**Playbooks.** `playbooks.py` gives a worker one playbook by its own job, then its department
(17 departments, 14 playbooks). The text goes after the worker's own rules, which always win.
- The playbooks are shortened copies in `jackson_api/playbooks/`, not fetched at run time, so
  a change in the outside repo can't change what a worker is told. Dropped: tool and partner
  lists, "ask the user" steps, file paths, links and code. None of the repo's scripts are in.
  `infra/playbooks/refresh.py` rebuilds them; read the diff before committing.
- Workers outside the Offer and Audience departments also see what those found about the buyer
  (only pieces Claude wrote, marked as drafts).
- Checkers and the Compliance gate don't change: fixed rules, no playbook.
- `PLAYBOOKS=off` switches them off. Cost: about 2,000 extra input tokens a run.

**Motion video.** `motion_video.py`: each offer gets one vertical video (1080x1920, about 15
seconds, silent), made by a worker job when an offer is added or run again.
- Claude writes six short lines (or a template does, and the draft says so). A made-up number
  or a hype word sends it back to the template.
- The page is one fixed design with those words escaped into it. The model never writes the
  page, so nothing it says can run code or load an address.
- HyperFrames is pinned (`infra/motion/package-lock.json`, no install scripts) and runs on the
  Chromium already in the image. It gets no keys, a throwaway home folder, its usage reporting
  off, one worker and a 10-minute limit.
- The MP4 is a private file behind sign-in. Preview shows it with a Download button. The draft
  is **held**: it can't be approved or posted from Jackson. Steady posts it himself.

## Measured

A 17-second video took about 30 seconds and at most about 814 MB of memory on a 4-core
machine. CI renders one inside the real production image on every pull request.

## Not done

- No sound: the platform's own sound is added when posting.
- One design. More looks are more templates here, not model-written pages.
- HyperFrames Studio, cloud render and HeyGen avatars (paid or need an account) aren't used.
