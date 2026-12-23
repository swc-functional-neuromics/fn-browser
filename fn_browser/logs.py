# This is a simple log reader that currently does nothing more than
# read a file and parse it for the commit it was produced from and the
# run's result.

import re
from dataclasses import dataclass
from pathlib import Path

# Anchored to the pipeline's own "Toolbox commit:" line.
# The hash may be abbreviated.
_COMMIT_LINE = re.compile(r"^Toolbox commit: ([0-9a-f]{7,40})\b(.*)$", re.M)
_RESULT_LINE = re.compile(r"^Result: (.*)$", re.M)


@dataclass(frozen=True)
class Commit:
    hash: str
    # True when the pipeline ran from a working tree with uncommitted
    # changes, so `hash` alone doesn't pin down the code that produced
    # the output.
    uncommitted_changes: bool


def find_commit(text: str) -> Commit | None:
    """The commit from the pipeline log's "Toolbox commit:" line, tuned
    to the one MATLAB pipeline's log format - not a general log parser."""
    match = _COMMIT_LINE.search(text)
    if match is None:
        return None
    return Commit(
        hash=match.group(1),
        uncommitted_changes="uncommitted changes" in match.group(2),
    )


def find_result(text: str) -> str | None:
    """What follows "Result: " on the log's closing line (it starts with
    SUCCESS, FAILED or ERROR), or None if the run never got that far,
    e.g. it was killed partway through."""
    match = _RESULT_LINE.search(text)
    return match.group(1).strip() if match else None


def run_failed(result: str | None) -> bool:
    """Whether find_result's answer means the run didn't succeed,
    including one that never got as far as a result."""
    return result is None or not result.startswith("SUCCESS")


def read_log(path: Path) -> str:
    """The whole log, decoded with errors replaced rather than raised -
    it's only searched and displayed, so a stray bad byte shouldn't stop
    either."""
    return path.read_bytes().decode(errors="replace")


def trim_log(text: str, max_lines: int = 5000) -> str:
    """The last max_lines of a log, with a count of what got dropped,
    since a pipeline log can run long and this is just for display.
    Search the untrimmed text: the commit line is near the top."""
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    omitted = len(lines) - max_lines
    kept = lines[-max_lines:]
    return f"… {omitted} earlier lines omitted\n" + "\n".join(kept)
