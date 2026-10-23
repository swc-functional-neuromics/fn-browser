# Confine all directory-layout knowledge to one bespoke module

## Status

Accepted — 2026-10-23

## Context

Experiment directories loosely follow the NeuroBlueprint convention
(`rawdata`/`derivatives`, `sub-<label>_id-<label>/ses-XX/<datatype>/...`),
but the exact shape is not settled: today's one real example has
`funcimg/z-stack` with two channels, 350 slices, 512x452 frames, but new
derivative types, variable channel counts, and departures from
NeuroBlueprint are all expected as the project's data practices evolve.

A general-purpose NeuroBlueprint navigation API was considered — a
reusable library any tool could use to walk this kind of directory
structure. It was rejected for this iteration: building a general API
means designing for structural variation that hasn't been observed yet,
and brain-browser only needs enough navigation to support its own two
pages (overview and review). Contributing this navigation logic upstream
to datashuttle (the tool that helps data providers follow the NeuroBlueprint
structure) was also considered and parked as a separate, future project —
conflating "build a QC viewer" with "build/contribute a general spec
library" would slow down both.

## Decision

All knowledge of folder names and nesting (`derivatives/`, `sub-*`,
`ses-*`, datatype/name segments, which files count as channels,
where sidecars and logs live) is confined to a single module,
`brain_browser/layout.py`. Every other module in the app works only
through the `Derivative` objects that module produces, and never
constructs or parses a data path itself.

## Consequences

- When the directory structure changes (new derivative types, a path
  layout that strays further from NeuroBlueprint, variable channel/slice
  counts), the fix is scoped to `layout.py` — the imaging, QC, and web
  layers are unaffected because they only ever see `Derivative` objects.
- The app does not get a general, reusable NeuroBlueprint navigation
  library as a side effect. If that need arises later (e.g. other tools
  want the same navigation, or there's appetite to contribute it to
  datashuttle), it will require deliberately extracting `layout.py`'s
  logic into its own project — this decision defers that cost rather than
  avoiding it.
- Because nothing outside `layout.py` builds paths itself, path-traversal
  and "unknown name" safety (e.g. rejecting `..` segments, 404ing unknown
  subjects/channels) only has to be gotten right in one place.
