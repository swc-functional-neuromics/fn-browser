# Resolve relative experiment-root paths against the config file's location

## Status

Accepted

## Context

`experiments.json` lists the experiment root directories the app can
browse. Early on, every `path` had to be absolute, on the reasoning that
experiment roots don't share a common parent (some local, some eventually
on a Ceph mount) and that a relative path's meaning depends on the
server's current working directory at launch time — which can vary (a
different shell session, a cron job, a systemd unit).

In practice, the common layout is a config file sitting at the root of a
directory that holds most of an institution's/lab's experiments, with a
handful of others living elsewhere entirely. Requiring every entry to be
absolute makes the config file itself non-portable: moving the whole
experiments directory (config included) to a new machine or mount point
means rewriting every absolute path in it by hand.

## Decision

`load_config` resolves a relative `path` against the config file's own
directory — not the process's working directory. The config file's own
path is itself resolved to an absolute location first (using the
process's CWD exactly once, as the anchor for *that* file only), so the
result is correct no matter where the server process was launched from.
Absolute paths are still accepted unchanged, for roots that live outside
the config file's directory tree.

## Consequences

- A config file can move together with the bulk of its experiment
  directories (e.g. onto a new machine, or into a different mount point)
  without editing every entry — only entries using absolute paths for
  roots living elsewhere need attention.
- `Experiment.path` is always absolute by the time the rest of the app
  sees it, regardless of whether the config entry was relative or
  absolute, or where the server was launched from — nothing downstream
  needs to care which form was used.
- A relative entry can still point outside the config file's own
  directory (e.g. `../elsewhere`) — this is intentional flexibility, not
  an oversight, matching the "majority here, a few elsewhere" layout.
