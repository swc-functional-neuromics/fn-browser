# Read z-stacks from rawdata, never the original acquisition files

## Status

Accepted — 2026-12-21

Supersedes [0005](0005-no-rawdata-image-viewing.md).

## Context

ADR 0005 kept the app out of `rawdata/` image files: it reviewed z-stacks in
`derivatives/` and read only `*.md` notes under `rawdata/`.

The z-stack pipeline now follows NeuroBlueprint naming and writes its
outputs into `rawdata/<subject>/<session>/anat/`, beside a
`<prefix>_software-scanimage/` folder holding the original ScanImage files
it was built from. A z-stack is assembled from slices much as raw data is
reconstructed from source data, and later analyses will depend on the
stacks rather than treating them as freely regenerable, so they belong with
the raw data rather than with derivatives. The files written for one
acquisition share a prefix such as `sub-001_ses-001`:

```
rawdata/sub-001_id-abc/ses-001/anat/
├── sub-001_ses-001_software-scanimage/       original acquisition files
├── sub-001_ses-001_data-zstack_channel-green.tiff
├── sub-001_ses-001_data-zstack_channel-green.json
├── sub-001_ses-001_data-slices.csv
├── sub-001_ses-001_software-zplanes2tiff_datetime-20261116T134532.log
└── sub-001_ses-001_data-qc.json              written by this app
```

The reasons behind 0005 still hold for the acquisition files: they are tens
of gigabytes per subject, in a format the app has no reason to read, and
reviewers judge the stacks rather than the slices they came from.

## Decision

The app reviews z-stacks where the pipeline writes them, in
`rawdata/<subject>/<session>/<datatype>/`. It finds a stack from the
pipeline's own file names, and reads only that stack's files and the
`*.md` notes in the same folder. It never opens anything in a
`*_software-scanimage` folder, and reads nothing under `derivatives/`.

A stack is identified by the stem `<prefix>_data-zstack`, e.g.
`sub-001_ses-001_data-zstack`, where the prefix comes from any of its
files. The stem also names the stack in URLs. A stem rather
than a folder name lets one folder hold several stacks, e.g. repeated
acquisitions marked `run-01` and `run-02`. Channels are named by their
labels (`green`, `red`), not by whole file names.

The previous layout isn't read at all: the existing data are being
regenerated in the new one.

## Consequences

- The app still never handles acquisition files or their sizes.
- Any one of the pipeline's outputs shows that the stack exists, so a
  pipeline run that failed before writing its TIFFs is listed, with its
  log, instead of vanishing.
- The QC record moves with the stack, as `<prefix>_data-qc.json` (see the
  addendum to ADR 0006), so reviewers need write access to `rawdata/`
  folders and those folders can't be read-only. Keeping records under
  `derivatives/` instead would allow that, but would separate each verdict
  from the files it judges; keeping them together was preferred.
- An acquisition counts as unprocessed when there is a
  `<prefix>_software-scanimage` folder but no stack with the same prefix,
  rather than when a session has any `rawdata/` folder at all.
- URLs are longer, and every existing link and QC record from the previous
  layout stops working. There are none worth keeping yet.

## Addendum (2026-12-22)

The overview page now lists every file in a subject's folders by name and
size, including the acquisition files, so reviewers can see what else has
been acquired. This replaces "never handles acquisition files or their
sizes" above. Their contents are still never opened.
