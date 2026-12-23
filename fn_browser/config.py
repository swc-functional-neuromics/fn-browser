import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

# Limit experiment names to a subset of characters that are safe to embed
# in URLs. Must start with a letter or digit so an all-punctuation name like "."
# or ".." can't pass.
_VALID_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _normalize(path: Path) -> Path:
    """Make absolute and collapse "." / ".." lexically, without following
    symlinks — so a path's default name (used in URLs) never depends on
    whether it was given as relative or absolute, or on what a symlink
    points at."""
    return Path(os.path.normpath(path.absolute()))


@dataclass(frozen=True)
class Experiment:
    """One browsable experiment root: a name (used in URLs) and a path."""

    name: str
    path: Path

    @property
    def available(self) -> bool:
        return self.path.is_dir()


def load_config(path: Path) -> list[Experiment]:
    """Load experiment roots from a JSON config file. A relative `path`
    entry resolves against the config file's own directory, not the
    process's working directory, so the result doesn't depend on where
    the server happens to be launched from."""
    path = _normalize(Path(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    config_dir = path.parent

    experiments = []
    seen_names = set()
    for entry in data["experiments"]:
        entry_path = Path(entry["path"])
        if not entry_path.is_absolute():
            entry_path = config_dir / entry_path
        entry_path = _normalize(entry_path)

        name = entry.get("name", entry_path.name)
        if not _VALID_NAME.fullmatch(name):
            raise ValueError(
                f"experiment name is not URL-safe: {name!r} "
                f"(must start with a letter or digit; allowed afterwards: "
                f"letters, digits, '.', '_', '-')"
            )
        if name in seen_names:
            raise ValueError(f"duplicate experiment name: {name!r}")
        seen_names.add(name)

        experiments.append(Experiment(name, entry_path))

    return experiments
