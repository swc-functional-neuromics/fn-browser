# Identify data files by relative path, and their versions by a run ID

## Status

Proposed — 2026-12-21

A convention for every tool in this project that records something about a
data file (the z-stack pipeline, brain-browser, an image-registration tool),
recorded here because this is the only one of those repos that keeps
decision records so far. To be agreed with the developers of the other tools
before it is accepted.

## Context

Several records refer to data files that live elsewhere and can change
under them:

- a QC record judges one z-stack;
- a registration tool stores transforms between images, fitted to copies
  of those images, with nothing recording which file each copy came from;
- brain-browser will hand items over to other tools, e.g. a button that
  opens an image in the registration tool, and the hosted viewer will show
  other people's records.

Two things are missing. **Which file:** the data sit on ceph, mounted at a
different path on each machine and OS, and at another on the server that
will host the viewer, so an absolute path means nothing on another machine.
**Which version:** a z-stack can be regenerated, e.g. after a pipeline fix.
Today a verdict silently carries over to the new stack, and a transform
fitted to the old one keeps being used, with no way to tell.

Hashing each file was considered for the version. It works for any file,
but a z-stack is about 130–160 MB per channel, so a hash means reading the
whole file over the network, and it says that a file changed, not which run
made it. Modification time and size are cheap but change when files are
copied or restored, and also say nothing about the run.

The pipeline already logs each run under a timestamped name
(`..._software-zplanes2tiff_datetime-<YYYYMMDDTHHMMSS>.log`), and writes a
JSON sidecar beside each z-stack. Recording the software version in those
sidecars is already planned.

## Decision

**A data file is identified by the experiment's name and its path relative
to the experiment's root folder,** in NeuroBlueprint form, e.g.
`rawdata/sub-001_id-abc/ses-001/anat/sub-001_ses-001_data-zstack_channel-green.tiff`.
Each machine resolves that against its own configured root. No shared
record stores an absolute path. The experiment's name is its root folder's
name, which is what brain-browser's config uses by default, so the name means
the same experiment on every machine.

**A version of a pipeline output is identified by a run ID:** the start time
of the run that wrote it, in NeuroBlueprint's `YYYYMMDDTHHMMSS` form, the
same string as in that run's log name. Every output of one run shares it.
The pipeline writes it into each output's JSON sidecar, alongside the
software name, version and commit, e.g.:

```json
"run": {
  "id": "20261116T134532",
  "software": "zplanes2tiff",
  "version": "v0.1.0",
  "commit": "<full commit hash>"
}
```

**Every record that depends on a file stores the run ID it was based on:**
The QC record stores the run ID of the z-stack it judged, and the registration
tool stores the relative path and run ID of each image a transform was
fitted to. When a
record's run ID differs from the file's current one, tools show the record
as out of date. They never update it silently or discard it.

Files that no pipeline in this project wrote, such as the original ScanImage
files or images from other instruments, have no run ID. How records refer
to their versions is left open until one is needed.

## Consequences

- A regenerated z-stack shows its old verdict as out of date instead of
  inheriting it, and the same check flags transforms fitted to an older
  image.
- Identifiers can pass between machines, people and tools (links, buttons,
  the hosted viewer) without exposing or depending on anyone's mount paths.
- Checking a version costs one small JSON read, not a pass over the file,
  and the run ID leads straight to the run's log.
- Each experiment needs the same name in everyone's config. Giving it a
  different name breaks shared identifiers, so brain-browser should warn when
  a configured name differs from the folder's name.
- Renaming or moving a file changes its identity. NeuroBlueprint names are
  meant to be stable, so this should be rare. When it happens, the records
  that refer to the file need updating with it.
- The pipeline must write the `run` block, a change to the toolbox shared
  with its collaborators. Outputs written before then have no run ID; they
  are regenerated rather than supported.
- Two runs for the same session starting in the same second would share a
  run ID. That isn't expected from a pipeline run by hand on one rig, but a
  batch runner would need a longer ID.
- Follow-on changes: the QC record gains a field for the run ID, which ADR 0006's
  record shape doesn't have; the registration tool's records follow an
  agreed shape; brain-browser's layout code reads the run ID from sidecars.
