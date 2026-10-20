import json
import re
from dataclasses import dataclass
from pathlib import Path

_VALID_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class Experiment:
    name: str
    path: Path

    @property
    def available(self) -> bool:
        return self.path.is_dir()


def load_config(path: Path) -> list[Experiment]:
    path = Path(path).resolve()
    data = json.loads(path.read_text())
    config_dir = path.parent

    experiments = []
    seen_names = set()
    for entry in data["experiments"]:
        entry_path = Path(entry["path"])
        if not entry_path.is_absolute():
            entry_path = (config_dir / entry_path).resolve()

        name = entry.get("name", entry_path.name)
        if not _VALID_NAME.fullmatch(name):
            raise ValueError(
                f"experiment name is not URL-safe: {name!r} "
                f"(allowed: letters, digits, '.', '_', '-')"
            )
        if name in seen_names:
            raise ValueError(f"duplicate experiment name: {name}")
        seen_names.add(name)

        experiments.append(Experiment(name, entry_path))

    return experiments
