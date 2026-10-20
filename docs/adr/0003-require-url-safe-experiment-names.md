# Require experiment names to be URL-safe, validated at config-load time

## Status

Accepted

## Context

Each `Experiment` has a `name`, either given explicitly in
`experiments.json` or defaulted to the root folder's name
(`entry_path.name`) when omitted. That name later becomes a literal
segment in the app's URLs (`/e/<name>/...`, per the plan's Task 5/6
routes) and a label in the experiment switcher UI.

Neither the explicit nor the defaulted form was being checked against
what's actually safe to embed in a URL path segment. An explicit name
typed by a person, or a folder whose name happens to contain a space,
slash, or other unsafe character, would load without error in
`load_config` — the failure would only surface later, as a broken or
confusing link once the overview/review pages (Task 5/6) try to build a
URL from it. That's a long way from the point where the problem actually
originates, and from the one module (`config.py`) that already knows the
full set of names in play.

## Decision

`load_config` validates every experiment name — whether given explicitly
or defaulted from the folder name — against a restricted character set
(letters, digits, `.`, `_`, `-`) and raises `ValueError` immediately if it
doesn't match, before the `Experiment` is even constructed.

## Consequences

- An unsafe name fails loudly and immediately when the config is loaded,
  with a message naming the offending experiment — not as a mysterious
  broken link discovered later while using the overview or review pages.
- The convenience of defaulting a name to the root folder's name is kept
  for the common case (most folder names are already URL-safe), but a
  folder named with a space or other unsafe character now requires an
  explicit, valid `name` in the config instead of silently producing a
  broken one.
- The validation lives in one place (`config.py`), so Task 5/6's routing
  and URL-building code can treat every `Experiment.name` it ever sees as
  already safe to embed in a path, with no further escaping or checking
  needed there.
