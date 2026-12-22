# Review HCR images as one set, found by name, without opening them

## Status

Accepted — 2026-12-22

## Context

A subject may have ex-vivo HCR images as well as in-vivo z-stacks, and
reviewers need to see which subjects have them and record whether they are
usable. Both kinds of image live in `anat/` folders, so the folder doesn't
tell them apart, and microscope software names its files without the
subject or what was imaged (e.g. `20x_tilestack.nd2`).

One HCR session produces several images: an overview, a tile stack at higher
magnification, stitched versions, and conversions to other formats. They run
to tens of gigabytes each. Which of them matter to later steps isn't settled.

## Decision

Anything in a data type folder named `<prefix>_data-hcr`, followed by any
further key-value pairs or an extension, is an HCR image or a folder of
them, whatever its format. Those sharing a prefix are reviewed as one set,
with one verdict and notes in `<prefix>_data-qc.json`, the same record that
z-stacks use (ADR 0006).

The review page lists the files and records the verdict. It doesn't open or
show the images.

## Consequences

- Images that keep their software's names must go in a folder that is itself
  named `<prefix>_data-hcr_software-<name>/`, or the app won't see them as HCR.
- A problem with a single image can only be described in the notes. Several
  rounds of HCR can have a verdict each if every round has its own prefix.
- A z-stack and HCR images with the same prefix in the same folder would
  share a QC record. In-vivo and ex-vivo imaging are separate sessions, so
  their prefixes differ.
- Reviewers look at the images in other software.
- Magnification and stitching are in the names but aren't interpreted yet.
