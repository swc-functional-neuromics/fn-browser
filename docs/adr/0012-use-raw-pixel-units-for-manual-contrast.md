# Manual contrast mode's min/max are raw pixel intensities, not 0-255 display values

## Status

Accepted — 2026-10-28

## Context

Auto-contrast rescales each slice's raw pixel values to the 0-255 display
range independently, recomputing its own percentile-based (low, high) for
every frame. This means two slices with genuinely different brightness can
look equally "full" once each is stretched on its own — which defeats a
reviewer's ability to tell which slices in a stack are actually brighter or
dimmer than others, the specific problem manual contrast mode exists to
solve: fixing one (low, high) range across every slice in a channel instead
of recomputing it per frame.

That left one real question: should the two numbers a reviewer types into
the min/max fields be in the camera's own raw sensor units, or in the
already-squashed 0-255 display scale auto mode outputs? Raw units aren't
uniformly 0-65535 either — this lab's data includes signed 16-bit TIFFs,
confirmed via this app's own data to contain genuinely negative pixel
values (e.g. a camera's dark-current offset), not just 0 upward.

## Decision

Manual mode's `low`/`high` are raw pixel-intensity values, in whatever
range the source TIFF's own dtype provides (including negative, for signed
data) — never the 0-255 display scale. Switching a channel to manual mode
seeds its fields with auto mode's own currently-computed range for the
slice being viewed, also in raw units, so the starting point is always a
real, meaningful value rather than an arbitrary default.

## Consequences

- The numbers a reviewer types or sees mean the same thing from slice to
  slice: "raw intensity 1000" is the same real brightness threshold on
  slice 10 and slice 300. Typing numbers on the 0-255 scale would just be
  redoing auto mode's own squashing by hand, and wouldn't have this
  property.
- The min/max `<input type="number">` fields must not assume a
  non-negative range — no `min="0"` HTML attribute — since some of this
  lab's real data is signed and genuinely has negative values near a
  camera's dark-current offset.
- The `/contrast/<channel>/<index>.json` endpoint and the `?low=&high=`
  query params on the slice-image route both speak in these same raw
  units. Any future client code touching this API needs to know that, not
  assume a 0-255 convention.
