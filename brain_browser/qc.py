import json
import os
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path

from brain_browser.layout import Stack


class Verdict(StrEnum):
    UNREVIEWED = "unreviewed"
    GOOD = "good"
    BAD = "bad"


VERDICTS = tuple(Verdict)


class Status(StrEnum):
    """Every value status() can return - the three Verdict values, plus
    two more reflecting the files on disk rather than a
    reviewer's own judgment. Members reuse Verdict's own values instead
    of retyping "unreviewed"/"good"/"bad" literals, so the two enums
    can't drift apart if Verdict's values ever change."""

    UNREVIEWED = Verdict.UNREVIEWED.value
    GOOD = Verdict.GOOD.value
    BAD = Verdict.BAD.value
    NO_OUTPUT = "no-output"
    QC_UNREADABLE = "qc-unreadable"


# Definition order above doubles as the canonical display order a
# caller (e.g. the overview page's status summary) can rely on.
STATUSES = tuple(Status)


class QCReadError(Exception):
    pass


class InvalidFieldError(QCReadError):
    """A known field (verdict, notes, ...) is present but has an invalid
    value or type - e.g. a hand-typed verdict outside Verdict, or a
    non-string notes. A QCReadError, so status() still treats it as
    "qc-unreadable" without extra handling, but a more specific catcher
    (e.g. a future review-page route) can single this out to show the
    actual bad value to the user instead of a generic unreadable
    message - the point of giving it its own name rather than raising
    QCReadError directly.

    pydantic would validate and coerce fields like this automatically
    (and has built-in support for the "unknown keys go into a bucket"
    pattern `extra` implements by hand below, via `extra="allow"`), and
    would be a reasonable fit for what read_qc is doing - parsing
    untrusted external JSON into a validated record. Not pulled in for
    one small record type; revisit if validation needs like this keep
    growing."""


@dataclass
class QCRecord:
    """A verdict, free-text notes, a last-updated timestamp, and a
    bucket for any extra fields a human hand-added to the file that
    this module doesn't otherwise recognize."""

    verdict: Verdict = Verdict.UNREVIEWED
    notes: str = ""
    updated: str | None = None
    extra: dict = field(default_factory=dict)


_RECORD_FIELDS = {f.name for f in fields(QCRecord)} - {"extra"}


def read_qc(path: Path) -> QCRecord:
    """The QC record stored at `path`, or the default if there's no file
    there yet. Raises QCReadError if the file can't be read (invalid
    JSON, not valid UTF-8, or a permissions/IO error) or doesn't
    contain a JSON object; raises InvalidFieldError if `verdict` isn't
    one of Verdict or `notes` isn't a string. Keeps any key it doesn't
    recognize in `.extra`, so a hand-added field survives a read/write
    round trip."""
    if not path.is_file():
        return QCRecord()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise QCReadError(f"invalid JSON in {path}: {e}") from e
    except (UnicodeDecodeError, OSError) as e:
        # A hand-edited or corrupted file isn't always invalid JSON -
        # it might not even be valid UTF-8 (UnicodeDecodeError), or be
        # unreadable for some other reason (OSError, e.g. permissions).
        # Either way it should surface as "qc-unreadable" like any other
        # unreadable QC record, not crash the caller.
        raise QCReadError(f"can't read {path}: {e}") from e
    if not isinstance(data, dict):
        raise QCReadError(f"{path} does not contain a JSON object")

    record_fields = {k: v for k, v in data.items() if k in _RECORD_FIELDS}
    extra = {k: v for k, v in data.items() if k not in _RECORD_FIELDS}

    verdict = record_fields.get("verdict", Verdict.UNREVIEWED)
    if verdict not in VERDICTS:
        raise InvalidFieldError(f"unrecognized verdict {verdict!r} in {path}")

    notes = record_fields.get("notes", "")
    if not isinstance(notes, str):
        raise InvalidFieldError(f"notes must be a string, got {notes!r} in {path}")

    return QCRecord(
        verdict=Verdict(verdict),
        notes=notes,
        updated=record_fields.get("updated"),
        extra=extra,
    )


def write_qc(path: Path, verdict: str, notes: str) -> QCRecord:
    """Write a new QC record to `path`. Preserves whatever
    `.extra` is already there (so a hand-added field isn't lost), but an
    existing file that's corrupt or has an invalid field is overwritten
    rather than left blocking saves forever - there's nothing to
    preserve from a file that can't be read. Writes to a temp file in
    the same folder, then `os.replace`, so a write interrupted partway
    through never corrupts the original. Normalizes `\\r\\n` in `notes`
    to `\\n` - a browser on Windows submits textarea content with
    `\\r\\n` line endings, and notes shouldn't end up with different
    line endings depending on who last saved them."""
    if verdict not in VERDICTS:
        raise ValueError(f"unknown verdict: {verdict!r} (must be one of {VERDICTS})")

    try:
        extra = read_qc(path).extra
    except QCReadError:
        extra = {}

    record = QCRecord(
        verdict=Verdict(verdict),
        notes=notes.replace("\r\n", "\n"),
        updated=datetime.now(timezone.utc).isoformat(),
        extra=extra,
    )
    # asdict() picks up every declared field automatically, so a new
    # field on QCRecord doesn't need a second, manually-kept-in-sync
    # dict literal here. `extra` comes back as its own nested dict
    # (from the dataclass field of that name), so pop it and merge its
    # keys in at the top level - the record should be one flat object
    # (e.g. {"verdict": ..., "notes": ..., "updated": ..., "reviewer":
    # "AB"}), not an object with the hand-added keys nested under an
    # "extra" key a human editing the file would never have written.
    data = asdict(record)
    data.update(data.pop("extra"))

    # Permissions are deliberately left to the umask or the file server,
    # as for any other new file in the folder. Reviewers may save to the
    # same shared storage through different network mounts, where setting
    # or checking permissions from here proved unreliable. We tried:
    #
    # - `tempfile.NamedTemporaryFile`, then chmod. Its files are created
    #   private (0600), so they need the chmod for others to read them.
    #   Through a macOS mount, chmod raised no error but had no apparent
    #   effect: the server gave the file its own choice of permissions.
    #   Through a Linux mount, chmod raised "Operation not supported", so
    #   every save failed.
    # - Ignoring a failed chmod, but refusing to save if stat() said others
    #   couldn't read the file. Mounts can show made-up permissions (e.g.
    #   0700 for a file that is really 0664), so this refused good saves.
    #
    # `NamedTemporaryFile` without the chmod isn't safe either: where
    # permissions are real (a local disk, or storage mounted directly),
    # each record would stay private to whoever saved it. So we open the
    # file normally, under a unique name in the same folder so that
    # os.replace can swap it in.
    #
    # The cost is that a reviewer whose umask is 077 may save records that
    # others can't read. We can't reliably detect that from here.
    tmp = path.with_name(f"{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

    return record


def status(stack: Stack) -> Status:
    if not stack.channels():
        return Status.NO_OUTPUT
    return record_status(stack.qc_path())


def record_status(path: Path) -> Status:
    """The status given by the QC record at `path` alone."""
    try:
        record = read_qc(path)
    except QCReadError:
        return Status.QC_UNREADABLE
    return Status(record.verdict)
