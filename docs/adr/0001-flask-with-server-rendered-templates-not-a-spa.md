# Use Flask with server-rendered Jinja templates, not a SPA or an ORM

## Status

Accepted

## Context

As the README describes, brain-browser's whole job is reviewing derivative
imaging data and recording a verdict — essentially rendering a folder's
worth of files as pages (an experiment overview, a per-derivative review
page), plus one dynamic endpoint that serves a single auto-contrasted
slice image. There's no complex client-side state to manage, no routing
beyond a handful of pages, and only one genuinely interactive control (the
slice slider).

No database, ORM, or migrations are in play — the app has no persistent
state of its own beyond small records written back to the filesystem
alongside the data it's reviewing. A framework built around an ORM and
schema migrations (e.g. Django) would bring machinery this app has no use
for.

Python was the natural language choice: it's the author's language of
choice, and it's also where the imaging stack already in use
(`tifffile`, `numpy`, `Pillow`) lives natively. Between Python web
frameworks, the design doc explicitly left "Flask vs FastAPI (or similar)"
open, since the only hard requirement was no app-owned database — either
would satisfy that.

## Decision

Use Flask, serving server-rendered HTML via its built-in Jinja templating
engine, with a small amount of hand-written vanilla JavaScript for the one
piece of real interactivity (the slice slider and per-slice contrast
refresh). No ORM, no migrations, no SPA framework (React, Vue, etc.) on
the frontend.

## Consequences

- Jinja templates (`brain_browser/templates/*.html`) render entirely on
  the server; the browser receives a complete, ready-to-display page on
  every load — no client-side framework builds or owns the DOM.
- The only place the browser actively manipulates the page is the slice
  scrubber, implemented directly against DOM APIs in one small JS file,
  rather than through a component framework — proportionate to there
  being exactly one non-trivial interactive element.
- Choosing Flask over FastAPI forgoes FastAPI's built-in request
  validation (Pydantic) and native async support. Neither is missed here:
  there's no JSON API surface to validate, and no I/O-bound concurrency
  pattern the app depends on.
- If a future need arises for richer client-side behavior (e.g.
  multi-viewer live sync, complex client state), that's a new decision
  that should get its own ADR marking this one superseded, rather than
  quietly growing a SPA on top of what's here.
