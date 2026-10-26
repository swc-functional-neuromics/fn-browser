from brain_browser.logs import find_commit_hash, read_log


def test_find_commit_hash():
    text = "run started\ncommit 3184a102002a5843043f837fac6d9f04d717cddf\ndone"
    assert find_commit_hash(text) == "3184a102002a5843043f837fac6d9f04d717cddf"


def test_find_commit_hash_none():
    assert find_commit_hash("no hash here") is None


def test_find_commit_hash_does_not_match_within_longer_hex_run():
    # A 64-char SHA-256 shouldn't give back a false-positive 40-char
    # prefix - \b requires a non-word-char boundary on both sides.
    assert find_commit_hash("a" * 64) is None


def test_read_log_truncates(tmp_path):
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"line {i}" for i in range(1, 11)))

    result = read_log(log, max_lines=3)

    lines = result.splitlines()
    assert lines[0] == "… 7 earlier lines omitted"
    assert lines[1:] == ["line 8", "line 9", "line 10"]


def test_read_log_no_truncation_when_short(tmp_path):
    log = tmp_path / "log.txt"
    log.write_text("line 1\nline 2")

    result = read_log(log, max_lines=5)

    assert result == "line 1\nline 2"


def test_read_log_decodes_with_errors_replaced(tmp_path):
    log = tmp_path / "log.txt"
    log.write_bytes(b"ok \xff byte")

    result = read_log(log)

    assert "ok" in result
    assert "byte" in result
    assert "�" in result  # the replacement character, not dropped


def test_read_log_exact_max_lines_no_truncation(tmp_path):
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"line {i}" for i in range(1, 6)))

    result = read_log(log, max_lines=5)

    assert "omitted" not in result
    assert result == "\n".join(f"line {i}" for i in range(1, 6))
