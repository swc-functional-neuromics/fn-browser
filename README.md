# fn-browser

The functional neuromics browser: installed as
`functional-neuromics-browser`, imported as `fn_browser`, and run as
`fn-browser`.

A small local-first web app for reviewing imaging data (e.g.
z-stacks) produced by an imaging pipeline, scrubbing through slices with
per-slice auto-contrast, and recording a verdict and free-text notes for
each stack — without becoming a second source of truth for the data.

QC'ing a stack like this normally means opening it in FIJI, scrubbing
through slices, re-applying "Auto" contrast as you go, and judging
signal-to-noise, frame-to-frame jumps, and blur by eye, with no record of
that judgment beyond memory and no easy way to see at a glance which
subjects in an experiment are good, bad, or still need a look. This app
makes that review faster and records the outcome as a small JSON file
next to the data it describes. The filesystem stays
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
`experiments.json` itself). Each must be laid out as described in
[docs/data-layout.md](docs/data-layout.md):

```
cp experiments.example.json experiments.json
```

Then run it:

```
fn-browser
```

and open http://127.0.0.1:5000/. `--config`, `--host`, and `--port`
override the defaults.

The app has no authentication and makes no attempt to verify where a
request came from, so saving a verdict is protected only by whether a
request reaches this process at all — not by who's asking. Staying on
the `127.0.0.1` default doesn't fully solve that either: a malicious
page loaded in the same browser you use to run the app could still
submit a hidden form to it (a CSRF attack), regardless of binding.
Passing `--host 0.0.0.0` (or anything else reachable beyond localhost)
makes it meaningfully worse, since it also allows a direct request
from any other machine that can route to that address — no browser or
user action required at all — which is a real risk on a shared or
public network (office WiFi, a conference, a cafe) where you don't
know or trust everyone else on it.
