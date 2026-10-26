# This is a simple log reader that currently does nothing more than
# read a file and parse it for a commit hash.

import re
from pathlib import Path

_COMMIT_HASH = re.compile(r"\b[0-9a-f]{40}\b")


def find_commit_hash(text: str) -> str | None:
    """Best-effort first match of a 40-char lowercase hex string, tuned
    to the one MATLAB pipeline's log format we've seen so far - not a
    general log parser."""
    match = _COMMIT_HASH.search(text)
    return match.group(0) if match else None


def read_log(path: Path, max_lines: int = 5000) -> str:
    """Decodes with errors replaced rather than raised, and keeps only
    the last max_lines with a count of what got dropped, since a
    pipeline log can run long and this is just for display."""
    text = path.read_bytes().decode(errors="replace")
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    omitted = len(lines) - max_lines
    kept = lines[-max_lines:]
    return f"… {omitted} earlier lines omitted\n" + "\n".join(kept)
