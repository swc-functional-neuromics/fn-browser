import json
import re

import numpy as np
import tifffile

from brain_browser.app import _file_size, create_app
from tests.conftest import (
    LOG,
    QC,
    REVIEW_URL,
    STACK_DIR,
    STEM,
    channel_file,
    write_experiments,
)


def test_home_page_groups_subjects_by_experiment(tmp_path, experiment_root):
    second = tmp_path / "second-root"
    (second / "rawdata/sub-009").mkdir(parents=True)
    config_path = tmp_path / "experiments.json"
    paths = {"exp": experiment_root, "gone": tmp_path / "missing", "second": second}
    config_path.write_text(
        json.dumps({"experiments": [{"name": n, "path": str(p)} for n, p in paths.items()]})
    )
    client = create_app(config_path).test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert "<h1>brain-browser</h1>" in response.get_data(as_text=True)
    exp, gone, second = response.get_data(as_text=True).split('<h2 class="experiment">')[1:]
    assert '<a href="/e/exp/">exp</a> (4 subjects)' in exp
    assert "sub-001_id-A" in exp and "sub-009" not in exp
    assert "gone (unavailable)" in gone and "<a " not in gone
    assert '<a href="/e/second/">second</a> (1 subject)' in second
    assert "sub-009" in second


def test_experiment_page_shows_only_that_experiment(client):
    html = client.get("/e/exp/").get_data(as_text=True)

    assert "<h1>exp</h1>" in html
    assert "gone" not in html
    assert '<a href="/">brain-browser</a>' in html


def test_experiment_page_can_open_one_subject(client):
    assert 'id="open-subject"' not in client.get("/e/exp/").get_data(as_text=True)

    html = client.get("/e/exp/?open=sub-002_id-B").get_data(as_text=True)

    row = html.split('<details class="subject" id="open-subject" open>')
    assert len(row) == 2
    assert '<span class="subject-name">sub-002_id-B</span>' in row[1].split("</summary>")[0]


def test_unavailable_experiment_404(client):
    response = client.get("/e/gone/")

    assert response.status_code == 404


def test_unknown_experiment_404(client):
    response = client.get("/e/nope/")

    assert response.status_code == 404


def _subject(html: str, name: str) -> str:
    """One subject's whole <details> block, so a test can check that a
    value belongs to that subject, not just that it's on the page."""
    blocks = html.split('<details class="subject">')[1:]
    return next(b for b in blocks if f'<span class="subject-name">{name}</span>' in b)


def _headings(html: str) -> list[str]:
    return [" ".join(h.split()) for h in re.findall(r"<h2>(.*?)</h2>", html, re.S)]


def _summary(html: str, name: str) -> str:
    """The part of a subject's block that shows while it's closed."""
    return _subject(html, name).split("</summary>")[0]


def test_overview_status_per_subject(client):
    html = client.get("/e/exp/").get_data(as_text=True)

    assert "4 subjects" in html
    sub_001 = _summary(html, "sub-001_id-A")
    assert "unreviewed" in sub_001
    assert f'href="{REVIEW_URL}"' in sub_001
    # Its originals have a stack, so they aren't waiting to be processed.
    assert "not processed" not in sub_001
    assert "pipeline failed" in _summary(html, "sub-002_id-B")
    assert "not processed" in _summary(html, "sub-003_id-C")
    assert ">none<" in _summary(html, "sub-004_id-D")
    assert "No data yet" in _subject(html, "sub-004_id-D")


def test_overview_says_which_session_holds_the_z_stack(client, experiment_root):
    (experiment_root / "rawdata/sub-001_id-A/ses-005/behav").mkdir(parents=True)
    html = client.get("/e/exp/").get_data(as_text=True)

    summary = _summary(html, "sub-001_id-A")
    assert "ses-001" in summary and "ses-005" not in summary
    headings = _headings(_subject(html, "sub-001_id-A"))
    assert "ses-001 &middot; In-vivo z-stack" in headings
    assert "ses-005" in headings
    # Acquired but not processed yet still counts.
    assert _headings(_subject(html, "sub-003_id-C")) == ["ses-001 &middot; In-vivo z-stack"]


def test_overview_shows_a_failed_run_beside_the_verdict(client, experiment_root):
    # E.g. a rerun that stopped because the outputs already exist, leaving
    # the images and their verdict valid.
    folder = experiment_root / STACK_DIR
    (folder / QC).write_text(json.dumps({"verdict": "good"}))
    html = client.get("/e/exp/").get_data(as_text=True)
    assert "failed" not in _summary(html, "sub-001_id-A")

    (folder / LOG.replace("20261116", "20261117")).write_text("Result: FAILED - nothing saved\n")

    html = client.get("/e/exp/").get_data(as_text=True)
    summary = _summary(html, "sub-001_id-A")
    assert ">good<" in summary and ">latest run failed<" in summary
    # Without images there's no verdict to show, so one badge says it all.
    assert "latest run failed" not in _summary(html, "sub-002_id-B")


def test_overview_lists_every_stack_of_a_subject(tmp_path):
    folder = tmp_path / STACK_DIR
    folder.mkdir(parents=True)
    for run in ("run-01", "run-02"):
        stem = f"sub-001_ses-001_{run}_data-zstack"
        tifffile.imwrite(folder / channel_file("red", stem=stem), np.zeros((2, 2), dtype="int16"))
    (folder / "sub-001_ses-001_run-02_data-qc.json").write_text(json.dumps({"verdict": "bad"}))
    client = create_app(write_experiments(tmp_path, tmp_path)).test_client()

    summary = _summary(client.get("/e/exp/").get_data(as_text=True), "sub-001_id-A")

    assert "run-01_data-zstack/" in summary and "run-02_data-zstack/" in summary
    assert summary.index(">unreviewed<") < summary.index(">bad<")


def test_overview_notes_escaped(client, experiment_root):
    (experiment_root / STACK_DIR / QC).write_text(
        json.dumps({"verdict": "good", "notes": "<script>alert(1)</script>"})
    )

    html = client.get("/e/exp/").get_data(as_text=True)

    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)" in _subject(html, "sub-001_id-A")


def test_overview_commit_found_beyond_trim_log_truncation(client, experiment_root):
    # Regression test: find_commit must search the full log, not
    # trim_log's display text - the hash sits on line 1 here, followed
    # by far more than trim_log's default max_lines, which would
    # otherwise cut it away.
    lines = ["Toolbox commit: 3184a102002a5843043f837fac6d9f04d717cddf"]
    lines += [f"line {i}" for i in range(6000)]
    (experiment_root / STACK_DIR / LOG).write_text("\n".join(lines))

    html = client.get("/e/exp/").get_data(as_text=True)

    assert "3184a10" in _subject(html, "sub-001_id-A")


def test_overview_flags_uncommitted_changes(client, experiment_root):
    html = client.get("/e/exp/").get_data(as_text=True)
    assert "uncommitted" not in _subject(html, "sub-001_id-A")

    (experiment_root / STACK_DIR / LOG).write_text(
        "Toolbox commit: c094e58 (with uncommitted changes)\n"
    )

    html = client.get("/e/exp/").get_data(as_text=True)
    assert "c094e58 + uncommitted" in _subject(html, "sub-001_id-A")


def test_overview_thumbnail_is_lazy_and_loads(client):
    html = client.get("/e/exp/").get_data(as_text=True)

    img = _subject(html, "sub-001_id-A").split("<img ")[1].split(">")[0]
    src = img.split('src="')[1].split('"')[0]
    assert src == REVIEW_URL + "thumb/green.png"
    assert 'loading="lazy"' in img
    assert client.get(src).status_code == 200


def test_overview_summarises_other_files(client, experiment_root):
    (experiment_root / STACK_DIR / "overview.nd2").write_bytes(b"x" * 2_000_000)

    html = client.get("/e/exp/").get_data(as_text=True)

    sub_001 = _subject(html, "sub-001_id-A")
    assert "overview.nd2" in sub_001
    assert "2.0 MB" in sub_001
    assert "z-stack parameters.md" in sub_001
    # Originals are counted as one entry, not listed file by file.
    assert "file_00001.tif" not in sub_001
    assert "2 files" in sub_001


def test_file_size():
    assert _file_size(4_740_402_082) == "4.7 GB"
    assert _file_size(162_414_008) == "162.4 MB"
    assert _file_size(1_275) == "1.3 kB"
    assert _file_size(497) == "497 bytes"


def test_open_subject_folder(client, experiment_root, monkeypatch):
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: calls.append(args))
    html = client.get("/e/exp/").get_data(as_text=True)
    # In the summary, so it works without opening the row.
    action = _summary(html, "sub-001_id-A").split('action="')[1].split('"')[0]

    assert client.post(action).status_code == 204
    assert calls == [(["open", str(experiment_root / "rawdata/sub-001_id-A")],)]


def test_open_subject_folder_only_opens_listed_subjects(client, monkeypatch):
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: calls.append(args))

    for subject in ("..", "%2e%2e", "misc", "sub-999"):
        assert client.post(f"/e/exp/{subject}/open-folder").status_code == 404
    assert calls == []


def test_overview_shows_qc_unreadable(client, experiment_root):
    (experiment_root / STACK_DIR / QC).write_text("{not json")

    response = client.get("/e/exp/")

    assert response.status_code == 200
    assert "qc-unreadable" in _summary(response.get_data(as_text=True), "sub-001_id-A")


def test_thumb_png(client):
    response = client.get(REVIEW_URL + "thumb/green.png")

    assert response.status_code == 200
    assert response.mimetype == "image/png"


def test_thumb_unknown_channel_404(client):
    response = client.get(REVIEW_URL + "thumb/blue.png")

    assert response.status_code == 404


def test_thumb_unknown_stack_404(client):
    response = client.get("/e/exp/sub-001_id-A/ses-001/anat/unknown/thumb/green.png")

    assert response.status_code == 404


def test_thumb_traversal_404(client):
    # find_stack never builds a path from these segments, so a ".."
    # value simply can't match any real stack's key - verified this
    # isn't normalized away before reaching the route, for both a plain
    # ".." and its percent-encoded form.
    for path in [
        f"/e/exp/../ses-001/anat/{STEM}/thumb/green.png",
        f"/e/exp/%2e%2e/ses-001/anat/{STEM}/thumb/green.png",
    ]:
        assert client.get(path).status_code == 404


def test_thumb_unsupported_stack_422(tmp_path):
    folder = tmp_path / STACK_DIR
    folder.mkdir(parents=True)
    (folder / channel_file("broken")).write_bytes(b"not a tiff")

    client = create_app(write_experiments(tmp_path, tmp_path)).test_client()

    response = client.get(REVIEW_URL + "thumb/broken.png")

    assert response.status_code == 422
    assert response.mimetype == "text/plain"  # same shape as slice_image's 422
