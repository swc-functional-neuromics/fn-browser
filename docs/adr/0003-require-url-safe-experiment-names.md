# Require experiment names to be URL-safe, validated at config-load time

## Status

Accepted — 2026-10-20

## Context

Each `Experiment` has a `name`, either given explicitly in
`experiments.json` or defaulted to the root folder's name
(`entry_path.name`) when omitted. That name is meant to later become a
literal segment in the app's URLs (`/e/<name>/...`) and a label in the
experiment switcher UI.

Neither the explicit nor the defaulted form was being checked against
what's actually safe to embed in a URL path segment. An explicit name
typed by a person, or a folder whose name happens to contain a space,
slash, or other unsafe character, would load without error in
`load_config` — the failure would only surface later, as a broken or
confusing link once a page actually tries to build a URL from it. That's
a long way from the point where the problem actually originates, and
from the one module (`config.py`) that already knows the full set of
names in play.

A name of `.` or `..` is a particular case of this: both are made of
only "allowed" characters under a naive character-class check, but
neither is safe to embed in a path segment.

## Decision

`load_config` validates every experiment name — whether given explicitly
or defaulted from the folder name — against a restricted pattern: it
must start with a letter or digit, and may otherwise contain only
letters, digits, `.`, `_`, and `-`. It raises `ValueError` immediately if
a name doesn't match, before the `Experiment` is even constructed. The
leading-character requirement is what rules out `.` and `..` (and any
other all-punctuation name), not just the character set.

## Consequences

- An unsafe name fails loudly and immediately when the config is loaded,
  with a message naming the offending experiment — not as a mysterious
  broken link discovered later while using the overview or review pages.
- The convenience of defaulting a name to the root folder's name is kept
  for the common case (most folder names are already URL-safe), but a
  folder named with a space, or one that normalizes to `.`/`..` (see ADR
  0002), now requires an explicit, valid `name` in the config instead of
  silently producing a broken one.
- The validation lives in one place (`config.py`), so any later routing
  and URL-building code can treat every `Experiment.name` it ever sees as
  already safe to embed in a path, with no further escaping or checking
  needed there.
