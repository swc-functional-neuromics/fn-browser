# Make verdict a closed set, validated on read as well as write

## Status

Accepted — 2026-10-26

## Context

The original plan had `read_qc` "accept any verdict string when
reading" deliberately — the idea being that a hand-edited or
not-yet-recognized verdict shouldn't block reading the file, only
`write_qc` validated against `VERDICTS`.

In practice, this app is the primary way verdicts will ever get written
— reviewers are expected to use its own form, not hand-edit `qc.json`
directly, which limits the realistic chance of a genuinely novel verdict
turning up on disk. Letting `verdict` be an open string on read means
`status()` (and anything downstream, like a future overview page) has
to handle an unbounded set of possible values, for a case that mostly
only arises from a typo.

Four verdicts were in the original plan (`unreviewed`, `good`, `bad`,
`needs-review`); `needs-review` was dropped at the same time as this
decision — `unreviewed` already covers "hasn't been judged yet," and
there's no current need for a separate "started, not finished" state.

## Decision

`Verdict` is a closed set (`unreviewed`, `good`, `bad`). `read_qc` now
raises `InvalidFieldError` (a `QCReadError`) if a file's `verdict` isn't
one of these, or if `notes` isn't a string — the same treatment as
invalid JSON or a non-object file already got. `write_qc` continues to
validate against the same set before writing.

## Consequences

- `status()` needs no new handling — `InvalidFieldError` is a
  `QCReadError`, so it's already caught by `status()`'s existing
  `except QCReadError: return "qc-unreadable"`. A derivative with a
  fat-fingered verdict shows the same way a derivative with corrupt JSON
  does, on the overview page.
- `InvalidFieldError` is its own exception (not just `QCReadError`
  directly) so that a more specific catcher — e.g. a future review-page
  route — can single this case out and show the actual bad value to the
  reviewer (e.g. `unrecognized verdict: "godo"`) instead of a generic
  unreadable message, without needing to parse an exception's text to
  tell the cases apart.
- A `qc.json` written by some future version of this app with a verdict
  vocabulary this version doesn't recognize would now read as
  `qc-unreadable` rather than passing through — forward compatibility
  across schema changes is traded for a smaller, auditable set of
  possible states today. Revisit if verdict vocabularies need to grow
  and old files need to stay readable across that change.
