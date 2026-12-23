from brain_browser.logs import (
    Commit,
    find_commit,
    find_result,
    read_log,
    run_failed,
    trim_log,
)


def test_find_commit():
    text = "run started\nToolbox commit: c094e58\nResult: SUCCESS"
    assert find_commit(text) == Commit(hash="c094e58", uncommitted_changes=False)


def test_find_commit_with_uncommitted_changes():
    text = "Toolbox commit: c094e58 (with uncommitted changes)\n"
    assert find_commit(text) == Commit(hash="c094e58", uncommitted_changes=True)


def test_find_commit_full_length_hash():
    text = "Toolbox commit: 3184a102002a5843043f837fac6d9f04d717cddf\n"
    assert find_commit(text).hash == "3184a102002a5843043f837fac6d9f04d717cddf"


def test_find_commit_none():
    assert find_commit("no commit line here") is None


def test_find_commit_ignores_hex_outside_the_commit_line():
    # A hex-looking word elsewhere in the log (e.g. a file name or a
    # MATLAB build number) must not be mistaken for the commit.
    text = "Input: deadbeef1234.tif\nToolbox commit: c094e58\n"
    assert find_commit(text).hash == "c094e58"


def test_find_commit_uncommitted_changes_only_from_commit_line():
    # "uncommitted changes" appearing on some other line of the log
    # must not mark a clean commit as having them.
    text = "Toolbox commit: c094e58\nnote: with uncommitted changes later\n"
    assert find_commit(text).uncommitted_changes is False


def test_find_result_success():
    text = "Saving...\nResult: SUCCESS - saved red.tiff, green.tiff (00:05:30)\n"
    assert find_result(text) == "SUCCESS - saved red.tiff, green.tiff (00:05:30)"


def test_find_result_error():
    assert find_result("Toolbox commit: c094e58\nResult: ERROR out of memory\n") == "ERROR out of memory"


def test_find_result_none_when_run_never_finished():
    assert find_result("Registering slice 12 of 350\n") is None


def test_run_failed():
    assert not run_failed("SUCCESS - saved 2 channels (00:05:30)")
    assert run_failed("FAILED - nothing saved, see messages above (00:00:01)")
    assert run_failed("ERROR - out of memory (00:01:00)")
    assert run_failed(None)


def test_trim_log_truncates():
    text = "\n".join(f"line {i}" for i in range(1, 11))

    result = trim_log(text, max_lines=3)

    lines = result.splitlines()
    assert lines[0] == "… 7 earlier lines omitted"
    assert lines[1:] == ["line 8", "line 9", "line 10"]


def test_trim_log_no_truncation_when_short():
    assert trim_log("line 1\nline 2", max_lines=5) == "line 1\nline 2"


def test_trim_log_exact_max_lines_no_truncation():
    text = "\n".join(f"line {i}" for i in range(1, 6))

    result = trim_log(text, max_lines=5)

    assert "omitted" not in result
    assert result == text


def test_read_log_decodes_with_errors_replaced(tmp_path):
    log = tmp_path / "log.txt"
    log.write_bytes(b"ok \xff byte")

    result = read_log(log)

    assert "ok" in result
    assert "byte" in result
    assert "�" in result  # the replacement character, not dropped
