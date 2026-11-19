from dataclasses import dataclass
from pathlib import Path

_TIFF_SUFFIXES = (".tif", ".tiff")


def _glob_dirs(base: Path, pattern: str) -> list[Path]:
    """Directories matching `pattern` under `base`, skipping any dot-named
    path segment within the match — `Path.glob` doesn't do this itself,
    unlike a shell glob. A missing `base` just yields no matches."""
    depth = len(pattern.split("/"))
    return [
        p
        for p in base.glob(pattern)
        if p.is_dir() and all(not part.startswith(".") for part in p.parts[-depth:])
    ]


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
            if p.is_file()
            and p.suffix in _TIFF_SUFFIXES
            and not p.name.startswith(".")
        ]
        return {p.stem: p for p in sorted(files, key=lambda p: p.stem)}

    def metadata_path(self) -> Path | None:
        """The pipeline's <channel>.json next to the first channel that
        has one. Every channel's JSON holds the same acquisition and
        registration metadata (only its own channel number differs), so
        one is enough for the whole derivative."""
        candidates = (p.with_suffix(".json") for p in self.channels().values())
        return next((p for p in candidates if p.is_file()), None)

    def slice_table_path(self) -> Path | None:
        """The pipeline's per-slice table, one per stack (shared by its
        channels)."""
        candidate = self.path / "slices.csv"
        return candidate if candidate.is_file() else None

    def log_path(self) -> Path | None:
        """The newest zplanes2tiff_<date>_<time>.log here, or None. A
        folder holds one log per pipeline run; the timestamp in the name
        sorts chronologically, so the last name is the latest run (file
        mtimes aren't trusted, since copying data can reset them)."""
        logs = sorted(p for p in self.path.glob("zplanes2tiff_*.log") if p.is_file())
        return logs[-1] if logs else None


def list_derivatives(root: Path) -> list[Derivative]:
    """Every derivatives/sub-*/ses-*/<datatype>/<name>/ folder, skipping
    dot-named directories at any level."""
    derivatives = [
        Derivative(
            subject=p.parts[-4],
            session=p.parts[-3],
            datatype=p.parts[-2],
            name=p.name,
            path=p,
        )
        for p in _glob_dirs(root / "derivatives", "sub-*/ses-*/*/*")
    ]
    derivatives.sort(key=lambda d: d.key)
    return derivatives


def find_derivative(
    root: Path, subject: str, session: str, datatype: str, name: str
) -> Derivative | None:
    """Look up one derivative by key, rather than building
    root/"derivatives"/subject/session/datatype/name directly. These
    arguments will eventually come straight from URL path segments, and a
    value like subject=".." could walk outside derivatives/ before any
    existence check ran. Matching against the already-validated listing
    means that can't happen - no value can match a key it was never
    discovered under. The O(n) scan this implies is fine at the expected
    scale of dozens of derivatives per experiment root."""
    target = (subject, session, datatype, name)
    for derivative in list_derivatives(root):
        if derivative.key == target:
            return derivative
    return None


def unprocessed_sessions(root: Path) -> list[tuple[str, str]]:
    """(subject, session) pairs with rawdata but no derivative folder at all."""
    processed = {(d.subject, d.session) for d in list_derivatives(root)}
    sessions = [
        (p.parts[-2], p.name) for p in _glob_dirs(root / "rawdata", "sub-*/ses-*")
    ]
    return sorted(s for s in sessions if s not in processed)


def rawdata_sidecars(
    root: Path, subject: str, session: str, datatype: str
) -> list[Path]:
    """*.md files directly in rawdata/<subject>/<session>/<datatype>/,
    sorted, skipping dot-named files. Matches subject/session/datatype
    against a real rawdata/ listing first rather than building a path
    straight from them, for the same reason find_derivative does."""
    valid = {
        (p.parts[-3], p.parts[-2], p.name)
        for p in _glob_dirs(root / "rawdata", "sub-*/ses-*/*")
    }
    if (subject, session, datatype) not in valid:
        return []
    folder = root / "rawdata" / subject / session / datatype
    return sorted(p for p in folder.glob("*.md") if not p.name.startswith("."))
