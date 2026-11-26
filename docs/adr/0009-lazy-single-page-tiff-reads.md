# Read one TIFF page at a time, never a whole stack into memory

## Status

Accepted — 2026-10-26

## Context

A derivative's z-stack is currently ~350 slices of 512x452 16-bit
pixels per channel, around 150MB — and both slice count and frame size
are expected to grow, not shrink, as the project's data practices
evolve. The review page scrubs through slices one at a time; loading
an entire stack to serve one slice would mean holding ~150MB per
channel in memory per concurrent viewer, for data that's only ever
displayed one page at a time.

`tifffile` supports reading a single page's data without decoding the
rest of the file, via `TiffFile(path).series[0].shape`/`.dtype` for
metadata and `TiffFile(path).pages[index].asarray()` for one page's
pixels.

## Decision

`stack_info` reads only the file's shape/dtype/page-count metadata,
never pixel data — including the checks needed to catch a truncated or
misidentified file before any pixel read is attempted (see
Consequences). `read_slice` reads exactly one page via
`pages[index].asarray()`, and turns any failure other than a
genuine out-of-range index into `UnsupportedStack`. Nothing in
`brain_browser/imaging.py` loads a whole stack into memory at once.

## Consequences

- Memory use per request is one frame's worth (currently on the order
  of a few MB, mostly `auto_contrast`'s float64 working copy of the
  frame) — this scales with frame size, not with how many slices a
  stack has, so it doesn't grow as stacks gain more slices, only if
  frames themselves get larger.
- Both functions share one `TiffFile` per file, kept open across
  requests (up to 16 files, reopened when a file's modification time
  or size changes). Opening a ScanImage stack walks every page's
  header, hundreds of small reads that are slow on network storage;
  an open file remembers where the pages are, so a slice then costs
  three reads. The open files
  hold page headers, not pixel data, so memory use stays as above.
- Both functions raise `UnsupportedStack` for more than just a shape
  mismatch: `stack_info` also catches a file whose page count doesn't
  match what its own shape metadata claims (a truncated file) and a
  file whose last axis is color samples rather than row/column (a
  single RGB image, not a multi-slice stack) — both still metadata-only
  checks, no pixel data read. `read_slice` separately catches a page
  whose header is intact but whose pixel data itself is corrupt or
  truncated, which only surfaces once that page is actually read. A
  genuine out-of-range index stays a plain `IndexError`, matching
  `tifffile`'s own behavior, since that's a caller asking for a slice
  that was never claimed to exist, not a broken file.
- Scrubbing through slices means one small read per step rather than
  one large read up front — matches how the review page is actually
  used (one slice visible at a time), at the cost of not being able to
  precompute anything across the whole stack (e.g. a stack-wide
  contrast window) without deliberately reading it slice by slice.
