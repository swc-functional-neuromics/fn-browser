# Use stdlib dataclasses and StrEnum for QCRecord, not pydantic

## Status

Accepted — 2026-10-26

## Context

`QCRecord` needs a closed, validated `verdict` field (see ADR 0007), a
free-text `notes` field that must still be a string, and a bucket for
hand-added fields the app doesn't recognize. `read_qc` is, in effect,
parsing untrusted external JSON (a human-editable file) into a
validated record — exactly the kind of problem pydantic is built for,
and it would handle more of this natively: field validation and
coercion at construction time, and an `extra="allow"` config that's a
close match for the `.extra`-bucket pattern this module hand-rolls.

Pydantic isn't currently a dependency of this project, and its modern
versions ship a compiled (Rust) core rather than being pure Python —
a heavier addition than anything else in `pyproject.toml`
(`flask`, `tifffile`, `numpy`, `pillow`, `markdown` are all either pure
Python or have been in the Python packaging ecosystem's C-extension
mainstream for a very long time). The project has otherwise consistently
preferred the standard library over a new dependency when the standard
library can do the job (see `CLAUDE.md`'s coding style notes).

## Decision

`QCRecord` stays a plain `dataclass`. `Verdict` (the closed set from ADR
0007) is a stdlib `StrEnum`. Validation of `verdict`/`notes` is a few
explicit `isinstance`/membership checks in `read_qc`, not a validation
library.

## Consequences

- No new dependency, and no compiled component added to what's
  otherwise a pure-Python project (aside from `numpy`/`tifffile`'s own
  compiled internals, which are already required for the app's actual
  job of reading TIFFs).
- Validation logic is hand-written and has to be kept correct by hand —
  pydantic would have caught a case like a `None` verdict automatically,
  the way it's handled here only because `InvalidFieldError` was added
  deliberately for it.
- `StrEnum` members are real `str` instances, so `json.dump` serializes
  them as plain strings with no custom encoder, and membership checks
  (`verdict not in VERDICTS`) work directly against raw strings read
  back from JSON — confirmed empirically before relying on it.
- If validation needs keep growing across future record types in this
  app, that would be a reason to revisit this decision — this one is
  specific to `QCRecord` being small enough that hand-written checks are
  still less code than adopting a new dependency.
