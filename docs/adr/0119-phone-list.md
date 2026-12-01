# ADR-119: The phone list (City V3, part 8)

## Context
City V3 part 8: on a phone the List view should be the quickest way to see who is doing
what, and get to it in the City.

## Decision
The List view (phones, no WebGL, or by choice) now:
- groups departments by neighborhood (ADR-112), each with "show in City";
- folds each department into one line with real counts ("8 agents · 2 working · 1 waiting
  on you"); departments with something working, waiting or failed open by themselves;
- has filter chips (All, Working, Waiting on you, Failed) and a search over agent names and
  their current tasks; filtering opens every matching department;
- lists meetings happening now (ADR-118) at the top, each tracing its run;
- has "Show in City →" on each department: it switches to the City and flies to that
  building, with the breadcrumb.
Same snapshot as the City: nothing is added that the City doesn't show.
