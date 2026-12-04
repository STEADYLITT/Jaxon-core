# ADR-150: Phone polish of the Console and the City

## Context
Steady asked for mobile polish of the Console and the City. We crawled every Console tab
and the City (main view and list) at phone width (390px and an iPhone 15) and measured:
anything past the right edge, text squeezed one word per line, and small tap targets.

## Found and fixed
- **Home: "No work yet." and "No posts or drafts yet." wrapped one word per line.** They sat
  in a 12px grid column meant for the status dot. Now they span the full row.
- **Filter chips (Ideas, Ops, Spend) hid past the right edge** with no hint there was more.
  On phones they now wrap onto a second line.
- **Label/value lists on More (metrics) were wider than the screen.** Now two even columns
  that wrap; the full portfolio table scrolls inside its own box.
- **Small tap targets:** the "Go: …" links, Approve on proposal cards, chips and buttons now
  have at least 32-36px of height on phones.
- **City list on a phone: the Jarvis orb, its state chips and the ring road ticker were drawn
  on top of the rows, and the LIVE badge covered the filter chips.** In the list, Jarvis is
  now a small corner button (tap it to talk, as before), and the LIVE drawer and ticker step
  aside (the list has its own feed). Back in the City, Jarvis is the big orb again.

## Tests
`tests/test_mobile_polish.py`: every Console tab fits a 390px screen (no page overflow, no
chip or card past the edge, the empty line reads on one line); the City list on an iPhone 15
keeps Jarvis in the corner with the drawer and ticker hidden, and the orb returns in the City.
Screenshots: `docs/console-shots/150-mobile/`.
