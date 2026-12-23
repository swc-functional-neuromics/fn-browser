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

## Usage

Write an `experiments.json` that points at one or more experiment
directories, each laid out as described in
[docs/data-layout.md](docs/data-layout.md):

```json
{"experiments": [{"path": "example-experiment"}]}
```

Paths can be absolute, or relative to `experiments.json` itself. With
relative paths, one file kept beside the data on shared storage works for
everyone, wherever they have it mounted.

Then, with [uv](https://docs.astral.sh/uv/) installed, run the app without
installing it:

```
uvx --exclude-newer "1 week" --from git+https://github.com/swc-functional-neuromics/fn-browser fn-browser --config /path/to/experiments.json
```

and open http://127.0.0.1:5000/. Add `--refresh` straight after `uvx` to
get the latest version, and `--port` at the end if port 5000 is taken.
`--exclude-newer "1 week"` skips dependency releases less than a week old,
so that a bad or compromised one has time to be noticed first.
`--config` defaults to `experiments.json` in the current directory.

### From a clone

```
git clone https://github.com/swc-functional-neuromics/fn-browser
cd fn-browser
cp experiments.example.json experiments.json  # then edit it
uv run fn-browser
```

Run the tests with `uv run pytest`.

### Network access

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
