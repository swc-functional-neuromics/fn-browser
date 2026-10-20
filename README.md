# brain-browser

A small local-first web app for reviewing derivative imaging data (e.g.
z-stacks) produced by an imaging pipeline, scrubbing through slices with
per-slice auto-contrast, and recording a verdict and free-text notes for
each derivative — without becoming a second source of truth for the data.

QC'ing a derivative like this normally means opening it in FIJI, scrubbing
through slices, re-applying "Auto" contrast as you go, and judging
signal-to-noise, frame-to-frame jumps, and blur by eye, with no record of
that judgment beyond memory and no easy way to see at a glance which
subjects in an experiment are good, bad, or still need a look. This app
makes that review faster and records the outcome as a small JSON file
(`qc.json`) next to the data it describes. The filesystem stays
authoritative — the app only ever reads from it and writes that one kind
of file back; there's no database.

## Installation and usage

_Coming in a later task, once the app can actually run._
