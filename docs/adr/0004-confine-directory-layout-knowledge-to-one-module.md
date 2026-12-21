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
`ses-*`, datatype/name segments, which files count as channels, where
rawdata sidecars and pipeline logs live) is confined to a single
module, `brain_browser/layout.py`. Every other module works only
through the `Derivative` objects that module produces — none of them
re-derives a derivative's location from subject/session/datatype/name
strings itself.

This doesn't forbid a module from appending its own filename
convention onto an already-trusted `Derivative.path` (e.g.
`derivative.path / "qc.json"`) — that's not layout knowledge, just
where that module happens to keep its own sidecar file.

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
- Any lookup from untrusted subject/session/datatype/name strings
  happens only in `layout.py` (`find_derivative`, `rawdata_sidecars`),
  so path-traversal and "unknown name" safety (e.g. rejecting `..`
  segments, 404ing unknown subjects/channels) only has to be gotten
  right in one place. A module appending a fixed filename onto an
  already-validated `Derivative.path` elsewhere doesn't reopen that
  risk, since it never takes an untrusted string as input.

## Addendum — 2026-12-21

Since ADR 0014, the QC record's file name depends on its stack's prefix
(`<prefix>_data-qc.json`), so it is layout knowledge too: it's built in
`layout.py` (`Derivative.qc_path()`), not appended by callers. The
example above of a module adding its own fixed file name to
`Derivative.path` no longer applies to the QC record. `Derivative` has
since been renamed `Stack`, as a reviewable unit is now a z-stack in
`rawdata/` rather than a derivative.
