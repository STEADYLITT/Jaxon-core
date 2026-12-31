# ADR-264: email from Instantly and ads on Google

Status: proposed (Dec 31 2026). Waits on the owner's word to merge.

## Decision
- **Instantly** (API v2): Jarvis lists campaigns that were not started, lines one up for a
  company, starts it on an okay and pauses it. It never writes the emails or the list. The
  words, senders, daily limit and number of people are fingerprinted when it is lined up, looked
  at again when it is read out, and once more right before it starts. A changed one is refused.
- **Google Ads** (API v26, REST): Search campaigns with one responsive search ad and phrase-match
  keywords. Budget, campaign, countries and ad group are made in one all-or-nothing call, paused.
  Turning on is one call too, after setting the end time to the Launch's end.
- Google asks advertisers to declare whether a campaign holds EU political ads. That is the
  owner's statement to make, so Jackson makes none: each campaign names countries outside the EU
  in the same call, which is the case where v26 doesn't ask.
- **Meta** stays built and not connected. Its box says so.

## Not proven yet
No real Instantly, Google or TikTok call has been made. Tests use the documented shapes.
