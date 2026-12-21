# Store QC verdicts and notes as JSON files next to the data, not in a database

## Status

Accepted — 2026-10-23

## Context

brain-browser reviews derivative data (currently z-stacks, more derivative
types expected later) and needs to record a human reviewer's verdict
(good/bad, see ADR 0007) and free-text notes for each derivative folder.

The data itself lives on a POSIX filesystem that is sometimes local and
sometimes a mounted network share (Ceph), and is considered the single
source of truth for the experiment. Collaborators and tools other than
this app already read and write files there directly — a FIJI session, a
pipeline log, a markdown sidecar of acquisition parameters. Any review
record that only exists inside an app-owned database would be invisible to
those other workflows, and would become stranded or need a migration step
whenever the data moves (e.g. from local disk to Ceph).

The app is also explicitly meant to stay lightweight: no ORM, no schema
migrations, no background sync process to keep a database consistent with
a filesystem that can change outside the app's control.

## Decision

Each derivative folder gets its own `qc.json` file (e.g.
`derivatives/<sub>/<ses>/funcimg/z-stack/qc.json`) holding the current
verdict, free-text notes, and a last-updated timestamp. The app reads this
file directly from disk on every request and writes back to it on save —
there is no cache, no separate datastore, and no app-owned schema beyond
this one JSON shape.

## Consequences

- The data stays fully interpretable without the app ever running again —
  `qc.json` is plain, greppable JSON sitting next to the files it
  describes.
- Review history survives a data move (e.g. to Ceph) with zero migration
  work, since the record travels with the folder.
- There is no multi-user conflict handling and no history of past
  verdicts — only the latest verdict is kept, and two reviewers editing the
  same folder at once can race. Acceptable for now at the expected scale
  (dozens of subjects, a handful of reviewers), but would need revisiting
  if usage grows into concurrent multi-reviewer territory.
- Every read and write must handle a missing, corrupt, or hand-edited
  `qc.json` gracefully (default record if missing, a distinct
  "qc-unreadable" status if corrupt, and preserving unknown hand-added
  keys on write) — this pushes a small amount of extra robustness code into
  `brain_browser/qc.py` that a real database would have handled for free.
- Writes must guard against partial/interrupted writes on shared storage
  (temp file + `os.replace`), since there's no transaction log to recover
  from a half-written file.

## Addendum — 2026-12-21

With z-stacks now read from `rawdata/` (ADR 0014), the record sits beside
its stack's files and is named from their prefix, e.g.
`rawdata/<sub>/<ses>/anat/sub-001_ses-001_data-qc.json`, rather than
`qc.json` in a folder of its own. The decision is unchanged: one JSON file
per stack, next to the data, no database.
