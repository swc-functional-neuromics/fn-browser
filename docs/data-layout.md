# How an experiment folder must be laid out

brain-browser finds z-stacks by their file names, so an experiment folder has
to follow the layout below. It is the
[NeuroBlueprint](https://neuroblueprint.neuroinformatics.dev/) layout, and the
z-stack pipeline writes its files this way when given an output folder and a
name prefix.

## An example

```
my-experiment/                                   the folder experiments.json points at
└── rawdata/
    └── sub-001_id-abc/                          one folder per subject
        └── ses-001/                             one folder per session
            └── anat/                            one folder per data type
                ├── sub-001_ses-001_software-scanimage/
                │   └── file_00001_00001.tif     original acquisition files, never opened
                ├── sub-001_ses-001_data-zstack_channel-green.tiff
                ├── sub-001_ses-001_data-zstack_channel-green.json
                ├── sub-001_ses-001_data-zstack_channel-red.tiff
                ├── sub-001_ses-001_data-zstack_channel-red.json
                ├── sub-001_ses-001_data-slices.csv
                ├── sub-001_ses-001_software-zplanes2tiff_datetime-20261116T134532.log
                ├── sub-001_ses-001_data-qc.json         written by brain-browser
                └── z-stack parameters.md                notes, shown on the review page
```

## Folders

- **`rawdata/`** sits directly in the experiment folder. brain-browser reads
  nothing outside it, including `derivatives/`.
- **Subject folders** start with `sub-`, e.g. `sub-001_id-abc`.
- **Session folders** start with `ses-`, e.g. `ses-001`.
- **Data type folders** can have any name; z-stacks go in `anat/`.
- Folders and files whose names start with `.` are ignored, such as the
  `._` files macOS leaves on network drives.

## Files

All the files for one z-stack start with the same **prefix**, normally the
subject and session, e.g. `sub-001_ses-001`. The subject folder's extra
`_id-abc` part isn't repeated in file names.

| File | What it is |
| --- | --- |
| `<prefix>_data-zstack_channel-<label>.tiff` | the stack, one file per channel |
| `<prefix>_data-zstack_channel-<label>.json` | that channel's acquisition and registration settings |
| `<prefix>_data-slices.csv` | per-slice registration results, plotted on the review page |
| `<prefix>_software-zplanes2tiff_datetime-<time>.log` | one log per pipeline run; the newest is shown |
| `<prefix>_data-qc.json` | the QC verdict and notes, written when you save a review |
| `<prefix>_software-scanimage/` | the original acquisition files |
| `<prefix>_data-hcr...` | ex-vivo HCR images, or folders of them (see below) |
| `*.md` | free-text notes about the acquisition, shown on the review page |

- **Channel labels** are the part after `channel-`, e.g. `green`, and are
  what the review page calls each channel. Use letters and digits only.
- **Anything named like a pipeline output appears as its own stack,** under
  its own prefix: a stray `old_data-slices.csv` shows up as a stack called
  `old_data-zstack`, beside the real one rather than mixed into it.
- **The acquisition folder is never opened.** brain-browser reads only the
  stack's own files and the `*.md` notes beside them.
- **A failed pipeline run still shows.** A stack is listed as soon as any of
  its files exists, so a run that stopped before writing its TIFFs appears
  with its log, marked "pipeline failed". If the stack already has TIFFs,
  "latest run failed" is shown beside its verdict instead.
- **Acquisitions without a z-stack are marked "not processed".** This is
  judged by prefix: a `<prefix>_software-scanimage/` folder with no pipeline
  output of the same prefix beside it.
- **Every other file is listed by name and size** on the overview page, but
  never opened.
- **Reviewers need write access** to the data type folder, to save the QC
  record there.
- **QC records get whatever permissions new files normally get** on that
  storage. If a reviewer's umask makes their files private (`077`), others
  may not be able to read their verdicts.

## Ex-vivo HCR images

Any file or folder whose name starts `<prefix>_data-hcr` counts as HCR
imaging, in any format. For example:

```
ses-002/anat/
├── sub-001_ses-002_data-hcr_software-niselements/   originals, names unchanged
│   ├── 4x_overview.nd2
│   └── 20x_tilestack.nd2
├── sub-001_ses-002_data-hcr_objective-4x.h5
├── sub-001_ses-002_data-hcr_objective-4x.xml
├── sub-001_ses-002_data-hcr_objective-20x_desc-stitched.h5
├── sub-001_ses-002_data-hcr_objective-20x_desc-stitched.xml
└── sub-001_ses-002_data-qc.json                     written by brain-browser
```

- **One verdict covers the whole set** of files sharing a prefix. Use the
  notes to describe a problem with one image.
- **Images aren't shown or opened,** only listed by name and size.
- **Keep HCR in its own session.** Under the same prefix in the same folder
  as a z-stack, the two would share one QC record.
- **Renaming an `.xml` and `.h5` pair** also means updating the `.h5` name
  written inside the `.xml`.

## Several z-stacks in one session: `run-`

If a session has more than one z-stack of the same kind, for example two
acquisitions of the same brain, give each its own prefix with a `run-`
number after the session, and keep them all in the same folder:

```
anat/
├── sub-001_ses-001_run-01_software-scanimage/
├── sub-001_ses-001_run-01_data-zstack_channel-red.tiff
├── sub-001_ses-001_run-01_data-slices.csv
├── sub-001_ses-001_run-02_software-scanimage/
├── sub-001_ses-001_run-02_data-zstack_channel-red.tiff
└── sub-001_ses-001_run-02_data-slices.csv
```

Each `run-` is a separate z-stack in brain-browser, with its own review page
and its own QC record (`sub-001_ses-001_run-01_data-qc.json`).

`run-` numbers a separate acquisition. Re-running the pipeline on the same
acquisition is not a new `run-`: it writes the same prefix again and adds a
newer log.

Leave `run-` out when a session has only one z-stack.
