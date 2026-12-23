import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

# Channel labels are letters and digits only, which is all the pipeline
# accepts, so a hand-renamed copy such as "red copy" or "red_old" isn't
# taken for a channel.
_LABEL = "[A-Za-z0-9]+"
# What follows the prefix (e.g. sub-001_ses-001) in each file name.
STACK_SUFFIX = "_data-zstack"
_CHANNEL_KEY = "_channel-"
_SLICES = "_data-slices.csv"
_LOG_KEY = "_software-zplanes2tiff_datetime-"
_QC = "_data-qc.json"
# The folder of original ScanImage files that a z-stack is built from.
_ZSTACK_ORIGINALS = "_software-scanimage"
HCR_SUFFIX = "_data-hcr"
# Any file or folder named <prefix>_data-hcr, with or without further
# key-value pairs (e.g. _objective-20x) or an extension.
_HCR_ENTRY = re.compile(rf"(?P<prefix>.+?){HCR_SUFFIX}(?:[_.].*)?")
# Files the z-stack pipeline writes into rawdata/<subject>/<session>/<datatype>/.
# Any one of them is enough to show a stack's run happened, so a run that
# failed before writing its TIFFs still appears (with its log) rather than
# vanishing. The QC record isn't one: it's written by this app, not the pipeline.
_STACK_OUTPUT = re.compile(
    r"(?P<prefix>.+?)(?:"
    rf"{STACK_SUFFIX}{_CHANNEL_KEY}{_LABEL}\.(?:tiff|json)"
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


class ImageKey(NamedTuple):
    """What identifies one reviewable item, and the order they sort in: its
    rawdata/<subject>/<session>/<datatype>/ folder, then its name there."""

    subject: str
    session: str
    datatype: str
    name: str


@dataclass(frozen=True)
class Stack:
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
    def key(self) -> ImageKey:
        return ImageKey(self.subject, self.session, self.datatype, self.name)

    @property
    def prefix(self) -> str:
        """The start every file of this stack's run shares, e.g.
        sub-001_ses-001: the per-run files (slice table, log, QC record)
        are named from it rather than from the stack's stem."""
        return self.name.removesuffix(STACK_SUFFIX)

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

    def entries(self) -> list[Path]:
        """Everything in the folder that belongs to this stack: the
        pipeline's outputs, from every run, and the QC record if there is
        one."""
        entries = []
        for p in _files(self.path):
            # Named as the pipeline names its outputs, with this stack's own
            # prefix, e.g. sub-001_ses-001. Another stack in the same folder,
            # such as a second run-, has a different prefix.
            if (m := _STACK_OUTPUT.fullmatch(p.name)) and m["prefix"] == self.prefix:
                entries.append(p)
        if self.qc_path().is_file():
            entries.append(self.qc_path())
        return entries

    def sidecars(self) -> list[Path]:
        """*.md notes in the stack's folder, such as the acquisition
        parameters, sorted. Only these and the stack's own files are ever
        read under rawdata/: never the original acquisition files, which
        sit in their own subfolder (ADR 0014)."""
        return sorted(p for p in _files(self.path) if p.suffix == ".md")


@dataclass(frozen=True)
class HcrImages:
    """The ex-vivo HCR images sharing one prefix in a <datatype> folder,
    reviewed together with a single verdict (ADR 0015)."""

    subject: str
    session: str
    datatype: str
    name: str
    path: Path

    @property
    def key(self) -> ImageKey:
        return ImageKey(self.subject, self.session, self.datatype, self.name)

    @property
    def prefix(self) -> str:
        return self.name.removesuffix(HCR_SUFFIX)

    def entries(self) -> list[Path]:
        """Everything in the folder that belongs to these images: the files
        and folders named <prefix>_data-hcr..., sorted, and the QC record if
        there is one."""
        entries = []
        for p in sorted(self.path.iterdir()):
            if p.name.startswith("."):
                continue
            if (m := _HCR_ENTRY.fullmatch(p.name)) and m["prefix"] == self.prefix:
                entries.append(p)
        if self.qc_path().is_file():
            entries.append(self.qc_path())
        return entries

    def images(self) -> list[Path]:
        """Every image file, including those in folders of originals."""
        images = []
        for entry in self.entries():
            if entry == self.qc_path():
                continue
            if entry.is_dir():
                images += [
                    f
                    for f in sorted(entry.rglob("*"))
                    if f.is_file() and not f.name.startswith(".")
                ]
            else:
                images.append(entry)
        return images

    def qc_path(self) -> Path:
        """Where the one QC record for these images is, or will be, kept.
        A z-stack with the same prefix would use the same file, so HCR
        needs its own session or its own prefix."""
        return self.path / (self.prefix + _QC)


@dataclass(frozen=True)
class FileSummary:
    """A file, or a whole subfolder counted as one entry, that the app
    lists but never opens."""

    name: str
    n_files: int
    size: int


@dataclass(frozen=True)
class DataFolder:
    """One rawdata/<subject>/<session>/<datatype>/ folder, with the
    z-stacks and HCR images in it."""

    subject: str
    session: str
    datatype: str
    path: Path
    stacks: tuple[Stack, ...]
    hcr: tuple[HcrImages, ...]

    def unprocessed(self) -> list[str]:
        """Prefixes of acquisitions with no z-stack yet: a
        <prefix>_software-scanimage folder but no pipeline output of the
        same prefix. Compared by prefix, not by session, so one run- still
        waiting isn't hidden by another that's done."""
        processed = {s.prefix for s in self.stacks}
        acquired = {
            p.name.removesuffix(_ZSTACK_ORIGINALS)
            for p in _glob_dirs(self.path, "*" + _ZSTACK_ORIGINALS)
        }
        return sorted(acquired - processed)

    def other_files(self) -> list[FileSummary]:
        """Everything here that isn't part of a z-stack or a set of HCR
        images, sorted by name.
        Only names and sizes are read, never contents (ADR 0014). This
        looks up every file's size, including those in subfolders, which
        is fine for the tens of files expected here but would be slow over
        a network for a folder of thousands."""
        own = {p for item in (*self.stacks, *self.hcr) for p in item.entries()}
        entries = []
        for p in sorted(self.path.iterdir()):
            if p in own or p.name.startswith("."):
                continue
            if p.is_dir():
                name = p.name + "/"
                files = [
                    f for f in p.rglob("*") if f.is_file() and not f.name.startswith(".")
                ]
            else:
                name = p.name
                files = [p]
            entries.append(
                FileSummary(
                    name=name,
                    n_files=len(files),
                    size=sum(f.stat().st_size for f in files),
                )
            )
        return entries


@dataclass(frozen=True)
class Subject:
    """One rawdata/<subject>/ folder. `folders` is empty for a subject
    with no data yet."""

    name: str
    path: Path
    folders: tuple[DataFolder, ...]


def _stacks_in(folder: Path, subject: str, session: str) -> tuple[Stack, ...]:
    """The z-stacks in one <datatype> folder, found from the pipeline's
    own output names."""
    if folder.name.endswith(_ZSTACK_ORIGINALS):
        return ()  # acquisition files are never read, even if misplaced (ADR 0014)
    # A stack's files (channels, slice table, logs) all share its prefix;
    # collect each prefix once, so each stack is listed once.
    prefixes = set()
    for p in _files(folder):
        if m := _STACK_OUTPUT.fullmatch(p.name):
            prefixes.add(m["prefix"])
    return tuple(
        Stack(
            subject=subject,
            session=session,
            datatype=folder.name,
            name=prefix + STACK_SUFFIX,
            path=folder,
        )
        for prefix in sorted(prefixes)
    )


def _hcr_in(folder: Path, subject: str, session: str) -> tuple[HcrImages, ...]:
    """The sets of HCR images in one <datatype> folder, one per prefix."""
    prefixes = set()
    for p in folder.iterdir():
        if p.name.startswith("."):
            continue
        if m := _HCR_ENTRY.fullmatch(p.name):
            prefixes.add(m["prefix"])
    return tuple(
        HcrImages(
            subject=subject,
            session=session,
            datatype=folder.name,
            name=prefix + HCR_SUFFIX,
            path=folder,
        )
        for prefix in sorted(prefixes)
    )


def list_subjects(root: Path) -> list[Subject]:
    """Every rawdata/sub-*/ folder, with its ses-*/<datatype>/ folders,
    skipping dot-named directories at any level."""
    subjects = []
    # One loop per level, so each name comes from its own folder rather than
    # from counting back up a path.
    for subject in sorted(_glob_dirs(root / "rawdata", "sub-*")):
        folders = []
        for session in sorted(_glob_dirs(subject, "ses-*")):
            for folder in sorted(_glob_dirs(session, "*")):
                folders.append(
                    DataFolder(
                        subject=subject.name,
                        session=session.name,
                        datatype=folder.name,
                        path=folder,
                        stacks=_stacks_in(folder, subject.name, session.name),
                        hcr=_hcr_in(folder, subject.name, session.name),
                    )
                )
        subjects.append(Subject(name=subject.name, path=subject, folders=tuple(folders)))
    return subjects


def list_stacks(root: Path) -> list[Stack]:
    """Every z-stack under rawdata/, sorted by key."""
    stacks = [
        s for subject in list_subjects(root) for f in subject.folders for s in f.stacks
    ]
    return sorted(stacks, key=lambda s: s.key)


def list_hcr(root: Path) -> list[HcrImages]:
    """Every set of HCR images under rawdata/, sorted by key."""
    found = []
    for subject in list_subjects(root):
        for folder in subject.folders:
            found += folder.hcr
    return sorted(found, key=lambda h: h.key)


def find_stack(root: Path, key: ImageKey) -> Stack | None:
    """Look up one stack by key, rather than building
    root/"rawdata"/subject/session/datatype directly. The key's parts come
    straight from URL path segments, and a value like subject=".." could
    walk outside rawdata/ before any existence check ran. Matching against
    the already-validated listing means that can't happen - no value can
    match a key it was never discovered under. The O(n) scan this implies
    is fine at the expected scale of dozens of stacks per experiment root."""
    return next((s for s in list_stacks(root) if s.key == key), None)


def find_hcr(root: Path, key: ImageKey) -> HcrImages | None:
    """Look up one set of HCR images by key, matched against the listing
    for the same reason as find_stack."""
    return next((h for h in list_hcr(root) if h.key == key), None)
