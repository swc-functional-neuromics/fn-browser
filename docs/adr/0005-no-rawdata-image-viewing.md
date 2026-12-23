# Never view or parse rawdata image files

## Status

Accepted — 2026-10-23

Superseded by [0014](0014-read-z-stacks-from-rawdata-never-acquisition-files.md) — 2026-12-21

## Context

brain-browser's job is to help a reviewer QC *derivative* outputs (z-stacks
today, more types later) by scrubbing through slices and recording a
verdict. `rawdata/` holds the original acquisition data those derivatives
were built from, plus small markdown sidecars describing acquisition
settings (e.g. `z-stack parameters.md`).

Rawdata is already tens of gigabytes per experiment and growing — future
raw modalities (e.g. `anat/hcr`) are expected to be larger still. Building
a second image viewer/reader path for rawdata would duplicate the lazy
slice-reading and contrast machinery the app already needs for
derivatives, against files that are typically much bigger, for a use case
(viewing raw acquisition data) that isn't what reviewers described wanting:
they review the derivative outputs, and when a derivative is bad because
its rawdata was poor, that judgment belongs in the derivative's own
free-text notes, not in a separate rawdata viewer.

## Decision

The app never opens or renders rawdata image files. Under `rawdata/`, it
only reads small `*.md` sidecar files directly under a
`<subject>/<session>/<datatype>/` folder, rendered as plain markdown
alongside the derivative review. No TIFF reading, no thumbnailing, no
slice scrubbing is implemented against anything in `rawdata/`.

## Consequences

- The app never has to handle rawdata's larger file sizes or any raw
  acquisition format other than plain markdown sidecars — no new imaging
  code path, no new performance budget to worry about.
- A reviewer who needs to inspect the raw acquisition itself (not just the
  sidecar notes) still has to go to FIJI or another tool for that — this
  app does not replace that step, only the derivative-review step.
- If poor rawdata is the reason a derivative looks bad, that reasoning is
  recorded as free text in the derivative's `qc.json`, not as a structured
  link to a specific rawdata problem. There's no cross-reference between a
  derivative's verdict and anything rawdata-specific beyond what the
  reviewer chooses to write in prose.
- If a future need arises to actually view rawdata (not just read sidecar
  text), that's a new decision and likely a new ADR — this one should be
  marked superseded rather than quietly reinterpreted.
