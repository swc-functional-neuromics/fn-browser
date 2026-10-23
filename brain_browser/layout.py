from dataclasses import dataclass
from pathlib import Path

_TIFF_SUFFIXES = (".tif", ".tiff")


@dataclass(frozen=True)
class Derivative:
    """One reviewable unit: a <datatype>/<name> folder for one subject and
    session, e.g. derivatives/sub-001/ses-01/funcimg/z-stack/."""

    subject: str
    session: str
    datatype: str
    name: str
    path: Path

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.subject, self.session, self.datatype, self.name)

    def channels(self) -> dict[str, Path]:
        """Stem -> path for each *.tif/*.tiff directly in this folder (not
        recursive), sorted by stem. "Channel" = whatever TIFFs are here;
        there's no fixed set of channel names."""
        files = [
            p
            for p in self.path.iterdir()
            if p.is_file() and p.suffix in _TIFF_SUFFIXES
        ]
        return {p.stem: p for p in sorted(files, key=lambda p: p.stem)}

    def log_path(self) -> Path | None:
        candidate = self.path / "log.txt"
        return candidate if candidate.is_file() else None


def list_derivatives(root: Path) -> list[Derivative]:
    """Every derivatives/sub-*/ses-*/<datatype>/<name>/ folder, skipping
    dot-named directories at the <datatype> and <name> levels (sub-*/ses-*
    already rules out a dot-prefix there). `Path.glob` doesn't skip
    dotfiles itself - unlike a shell glob, it has no such special case -
    and a missing `derivatives/` just yields no matches, so this needs no
    separate existence check."""
    derivatives = [
        Derivative(
            subject=p.parts[-4],
            session=p.parts[-3],
            datatype=p.parts[-2],
            name=p.name,
            path=p,
        )
        for p in (root / "derivatives").glob("sub-*/ses-*/*/*")
        if p.is_dir()
        and not p.parts[-2].startswith(".")
        and not p.name.startswith(".")
    ]
    derivatives.sort(key=lambda d: d.key)
    return derivatives


def find_derivative(
    root: Path, subject: str, session: str, datatype: str, name: str
) -> Derivative | None:
    """Look up one derivative by key, rather than building
    root/"derivatives"/subject/session/datatype/name directly. These
    arguments will eventually come straight from URL path segments
    (Task 6), and a value like subject=".." could walk outside
    derivatives/ before any existence check ran. Matching against the
    already-validated listing means that can't happen - no value can
    match a key it was never discovered under. The O(n) scan this implies
    is irrelevant at this app's scale (see the design doc)."""
    target = (subject, session, datatype, name)
    for derivative in list_derivatives(root):
        if derivative.key == target:
            return derivative
    return None


def unprocessed_sessions(root: Path) -> list[tuple[str, str]]:
    """(subject, session) pairs with rawdata but no derivative folder at all."""
    processed = {(d.subject, d.session) for d in list_derivatives(root)}
    sessions = [
        (p.parts[-2], p.name)
        for p in (root / "rawdata").glob("sub-*/ses-*")
        if p.is_dir()
    ]
    return sorted(s for s in sessions if s not in processed)


def rawdata_sidecars(
    root: Path, subject: str, session: str, datatype: str
) -> list[Path]:
    folder = root / "rawdata" / subject / session / datatype
    if not folder.is_dir():
        return []
    return sorted(folder.glob("*.md"))
