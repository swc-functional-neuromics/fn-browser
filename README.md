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

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Copy `experiments.example.json` to `experiments.json` and point it at
one or more experiment directories (absolute paths, or relative to
`experiments.json` itself):

```
cp experiments.example.json experiments.json
```

Then run it:

```
python -m brain_browser
```

and open http://127.0.0.1:5000/. `--config`, `--host`, and `--port`
override the defaults.
