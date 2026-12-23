import json
import os

import pytest

from brain_browser.layout import list_stacks
from tests.conftest import STEM
from brain_browser.qc import (
    VERDICTS,
    InvalidFieldError,
    QCReadError,
    QCRecord,
    Verdict,
    read_qc,
    status,
    write_qc,
)


def _qc_file(folder):
    return folder / "qc.json"


def test_missing_qc_is_unreviewed(tmp_path):
    record = read_qc(_qc_file(tmp_path))

    assert record == QCRecord()
    assert record.verdict == "unreviewed"


def test_write_then_read_roundtrip(tmp_path):
    write_qc(_qc_file(tmp_path), "good", "looks clean")

    record = read_qc(_qc_file(tmp_path))

    assert record.verdict == "good"
    assert record.notes == "looks clean"
    assert record.updated is not None


def test_write_rejects_unknown_verdict(tmp_path):
    with pytest.raises(ValueError):
        write_qc(_qc_file(tmp_path), "excellent", "")


def test_write_normalizes_crlf_notes(tmp_path):
    write_qc(_qc_file(tmp_path), "good", "line one\r\nline two\r\n")

    record = read_qc(_qc_file(tmp_path))
    assert record.notes == "line one\nline two\n"


def test_corrupt_qc_raises_read_error(tmp_path):
    _qc_file(tmp_path).write_text("{not json")

    with pytest.raises(QCReadError):
        read_qc(_qc_file(tmp_path))


def test_non_utf8_qc_raises_read_error(tmp_path):
    _qc_file(tmp_path).write_bytes(b"\xff\xfe\x00bad latin1 bytes")

    with pytest.raises(QCReadError):
        read_qc(_qc_file(tmp_path))


def test_unreadable_qc_raises_read_error(tmp_path):
    path = _qc_file(tmp_path)
    path.write_text('{"verdict": "good"}')
    os.chmod(path, 0o000)

    try:
        with pytest.raises(QCReadError):
            read_qc(_qc_file(tmp_path))
    finally:
        os.chmod(path, 0o644)  # tmp_path cleanup needs to be able to remove it


def test_write_preserves_hand_added_keys(tmp_path):
    _qc_file(tmp_path).write_text(
        json.dumps({"verdict": "good", "reviewer": "AB"})
    )

    write_qc(_qc_file(tmp_path), "bad", "actually not great")

    data = json.loads(_qc_file(tmp_path).read_text())
    assert data["reviewer"] == "AB"
    assert data["verdict"] == "bad"


def test_interrupted_write_leaves_original_intact(tmp_path, monkeypatch):
    original = json.dumps({"verdict": "good", "notes": "fine", "updated": None})
    _qc_file(tmp_path).write_text(original)

    def boom(*args, **kwargs):
        raise OSError("disk went away")

    monkeypatch.setattr("os.replace", boom)

    with pytest.raises(OSError):
        write_qc(_qc_file(tmp_path), "bad", "oh no")

    assert _qc_file(tmp_path).read_text() == original
    assert list(tmp_path.glob("*.tmp")) == []


def test_write_over_corrupt_file_succeeds_with_empty_extra(tmp_path):
    _qc_file(tmp_path).write_text("{not json")

    record = write_qc(_qc_file(tmp_path), "good", "overwriting junk")

    assert record.extra == {}
    assert read_qc(_qc_file(tmp_path)).verdict == "good"


def test_non_object_json_raises_read_error(tmp_path):
    _qc_file(tmp_path).write_text(json.dumps([1, 2, 3]))

    with pytest.raises(QCReadError):
        read_qc(_qc_file(tmp_path))


def test_unrecognized_verdict_raises_invalid_field_error(tmp_path):
    _qc_file(tmp_path).write_text(json.dumps({"verdict": "godo"}))

    with pytest.raises(InvalidFieldError):
        read_qc(_qc_file(tmp_path))


def test_non_string_notes_raises_invalid_field_error(tmp_path):
    _qc_file(tmp_path).write_text(json.dumps({"notes": 123}))

    with pytest.raises(InvalidFieldError):
        read_qc(_qc_file(tmp_path))


def test_invalid_field_error_is_a_qc_read_error(tmp_path):
    # status() only ever catches QCReadError, so an unrecognized verdict
    # must still be caught there without special-casing - this is what
    # makes that true.
    assert issubclass(InvalidFieldError, QCReadError)


def test_write_qc_timestamp_is_utc(tmp_path):
    record = write_qc(_qc_file(tmp_path), "good", "")

    assert record.updated.endswith("+00:00")


def test_write_qc_output_format(tmp_path):
    write_qc(_qc_file(tmp_path), "good", "notes here")

    text = _qc_file(tmp_path).read_text()
    data = json.loads(text)

    assert "\n  " in text  # indented, not a single line
    assert list(data.keys())[:3] == ["verdict", "notes", "updated"]


@pytest.mark.parametrize("umask, mode", [(0o022, 0o644), (0o002, 0o664)])
def test_write_leaves_permissions_to_the_umask(tmp_path, monkeypatch, umask, mode):
    def refuse(*args, **kwargs):
        raise OSError("Operation not supported")

    # As on network mounts that don't support it.
    monkeypatch.setattr("os.chmod", refuse)
    old_umask = os.umask(umask)
    try:
        write_qc(_qc_file(tmp_path), "good", "first")
        write_qc(_qc_file(tmp_path), "bad", "second")
    finally:
        os.umask(old_umask)

    assert read_qc(_qc_file(tmp_path)).verdict == "bad"
    assert _qc_file(tmp_path).stat().st_mode & 0o777 == mode


def test_status(experiment_root):
    stacks = {d.key: d for d in list_stacks(experiment_root)}
    sub_001 = stacks[("sub-001_id-A", "ses-001", "anat", STEM)]
    sub_002 = stacks[("sub-002_id-B", "ses-001", "anat", "sub-002_ses-001_data-zstack")]

    assert status(sub_002) == "no-output"
    assert status(sub_001) == "unreviewed"

    write_qc(sub_001.qc_path(), "good", "")
    assert status(sub_001) == "good"

    sub_001.qc_path().write_text("{not json")
    assert status(sub_001) == "qc-unreadable"


def test_status_no_output_takes_priority_over_qc_unreadable(experiment_root):
    stacks = {d.key: d for d in list_stacks(experiment_root)}
    sub_002 = stacks[("sub-002_id-B", "ses-001", "anat", "sub-002_ses-001_data-zstack")]

    sub_002.qc_path().write_text("{not json")

    assert status(sub_002) == "no-output"


def test_status_qc_unreadable_for_unrecognized_verdict(experiment_root):
    stacks = {d.key: d for d in list_stacks(experiment_root)}
    sub_001 = stacks[("sub-001_id-A", "ses-001", "anat", STEM)]

    sub_001.qc_path().write_text(json.dumps({"verdict": "godo"}))

    assert status(sub_001) == "qc-unreadable"


def test_verdicts_tuple():
    assert VERDICTS == (Verdict.UNREVIEWED, Verdict.GOOD, Verdict.BAD)
    assert VERDICTS == ("unreviewed", "good", "bad")
