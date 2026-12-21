import re
from dataclasses import dataclass
from pathlib import Path

# Channel labels are letters and digits only, which is all the pipeline
# accepts, so a hand-renamed copy such as "red copy" or "red_old" isn't
# taken for a channel.
_LABEL = "[A-Za-z0-9]+"
# What follows the prefix (e.g. sub-001_ses-001) in each file name.
_STACK_SUFFIX = "_data-zstack"
_CHANNEL_KEY = "_channel-"
_SLICES = "_data-slices.csv"
_LOG_KEY = "_software-zplanes2tiff_datetime-"
_QC = "_data-qc.json"
# Files the z-stack pipeline writes into rawdata/<subject>/<session>/<datatype>/.
# Any one of them is enough to show a stack's run happened, so a run that
# failed before writing its TIFFs still appears (with its log) rather than
# vanishing. The QC record isn't one: it's written by this app, not the pipeline.
_STACK_OUTPUT = re.compile(
    r"(?P<prefix>.+?)(?:"
    rf"{_STACK_SUFFIX}{_CHANNEL_KEY}{_LABEL}\.(?:tiff|json)"
    rf"|{re.escape(_SLICES)}"
    rf"|{_LOG_KEY}[^_]+\.log"
    r")"
)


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


def _files(folder: Path) -> list[Path]:
    """Files directly in `folder` (not recursive), skipping dot-named ones
    such as the `._*` files macOS writes onto non-Apple filesystems."""
    return [p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")]


@dataclass(frozen=True)
class Derivative:
    """One reviewable unit: the z-stack files sharing one name stem in
    rawdata/<subject>/<session>/<datatype>/, e.g. the stem
    sub-001_ses-001_data-zstack for sub-001_ses-001_data-zstack_channel-red.tiff
    and its siblings. `path` is the folder that holds them."""

    subject: str
    session: str
    datatype: str
    name: str
    path: Path

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.subject, self.session, self.datatype, self.name)

    @property
    def prefix(self) -> str:
        """The start every file of this stack's run shares, e.g.
        sub-001_ses-001: the per-run files (slice table, log, QC record)
        are named from it rather than from the stack's stem."""
        return self.name.removesuffix(_STACK_SUFFIX)

    def channels(self) -> dict[str, Path]:
        """Label -> path for each <name>_channel-<label>.tiff here, sorted
        by label. There's no fixed set of labels: the pipeline is given
        them per run (e.g. red, green)."""
        # Escaped because the name comes from file names, whose "." or "+"
        # would otherwise act as regex syntax.
        pattern = re.compile(
            re.escape(self.name + _CHANNEL_KEY) + rf"(?P<label>{_LABEL})\.tiff"
        )
        found = {}
        for p in _files(self.path):
            if m := pattern.fullmatch(p.name):
                found[m["label"]] = p
        return dict(sorted(found.items()))  # by label

    def metadata_path(self) -> Path | None:
        """The pipeline's JSON beside the first channel that has one.
        Every channel's JSON holds the same acquisition and registration
        metadata (only its own channel number differs), so one is enough
        for the whole stack."""
        candidates = (p.with_suffix(".json") for p in self.channels().values())
        return next((p for p in candidates if p.is_file()), None)

    def slice_table_path(self) -> Path | None:
        """The pipeline's per-slice table, one per stack (shared by its
        channels)."""
        candidate = self.path / (self.prefix + _SLICES)
        return candidate if candidate.is_file() else None

    def log_path(self) -> Path | None:
        """The newest <prefix>_software-zplanes2tiff_datetime-<time>.log
        here, or None. A folder holds one log per pipeline run; the
        timestamp in the name sorts chronologically, so the last name is
        the latest run (file mtimes aren't trusted, since copying data can
        reset them)."""
        start = self.prefix + _LOG_KEY
        logs = sorted(
            p for p in _files(self.path) if p.name.startswith(start) and p.suffix == ".log"
        )
        return logs[-1] if logs else None

    def qc_path(self) -> Path:
        """Where this stack's QC record is, or will be, kept."""
        return self.path / (self.prefix + _QC)

    def sidecars(self) -> list[Path]:
        """*.md notes in the stack's folder, such as the acquisition
        parameters, sorted. Only these and the stack's own files are ever
        read under rawdata/: never the original acquisition files, which
        sit in their own subfolder (ADR 0014)."""
        return sorted(p for p in _files(self.path) if p.suffix == ".md")


def list_derivatives(root: Path) -> list[Derivative]:
    """Every z-stack under rawdata/sub-*/ses-*/<datatype>/, found from the
    pipeline's own output names, skipping dot-named directories at any
    level."""
    derivatives = []
    for folder in _glob_dirs(root / "rawdata", "sub-*/ses-*/*"):
        if folder.name.endswith("_software-scanimage"):
            continue  # acquisition files are never read, even if misplaced (ADR 0014)
        # A stack's files (channels, slice table, logs) all share its prefix;
        # collect each prefix once, for one Derivative per stack.
        prefixes = set()
        for p in _files(folder):
            if m := _STACK_OUTPUT.fullmatch(p.name):
                prefixes.add(m["prefix"])
        for prefix in prefixes:
            derivatives.append(
                Derivative(
                    subject=folder.parts[-3],
                    session=folder.parts[-2],
                    datatype=folder.name,
                    name=prefix + _STACK_SUFFIX,
                    path=folder,
                )
            )
    derivatives.sort(key=lambda d: d.key)
    return derivatives


def find_derivative(
    root: Path, subject: str, session: str, datatype: str, name: str
) -> Derivative | None:
    """Look up one stack by key, rather than building
    root/"rawdata"/subject/session/datatype directly. These arguments come
    straight from URL path segments, and a value like subject=".." could
    walk outside rawdata/ before any existence check ran. Matching against
    the already-validated listing means that can't happen - no value can
    match a key it was never discovered under. The O(n) scan this implies
    is fine at the expected scale of dozens of stacks per experiment root."""
    target = (subject, session, datatype, name)
    for derivative in list_derivatives(root):
        if derivative.key == target:
            return derivative
    return None


def unprocessed_sessions(root: Path) -> list[tuple[str, str]]:
    """(subject, session) pairs with original acquisition files (a
    *_software-scanimage folder) but no z-stack yet. Compares whole
    sessions, so it assumes one acquisition per session: once one run-
    of a session has a stack, another run- still waiting is missed.
    Revisit when run- names are in use."""
    processed = {(d.subject, d.session) for d in list_derivatives(root)}
    acquired = {
        (p.parts[-4], p.parts[-3])
        for p in _glob_dirs(root / "rawdata", "sub-*/ses-*/*/*_software-scanimage")
    }
    return sorted(acquired - processed)
