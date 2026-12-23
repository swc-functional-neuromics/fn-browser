import json
import re

import numpy as np
import tifffile

from brain_browser.app import create_app
from brain_browser.qc import read_qc
from tests.conftest import (
    LOG,
    NEXT_REVIEW_URL,
    QC,
    REVIEW_URL,
    SLICES,
    STACK_DIR,
    STEM,
    channel_file,
    write_experiments,
)

GREEN_JSON = channel_file("green", ".json")


def _nav_hrefs(html: str) -> list[str]:
    nav = re.search(r'<div class="prev-next">(.*?)</div>', html, re.S).group(1)
    return re.findall(r'href="([^"]+)"', nav)


def test_review_page_renders(client):
    response = client.get(REVIEW_URL)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "green" in html
    assert "red" in html
    assert "Z-step: 2um" in html  # the rendered sidecar
    assert "Commit: c094e58" in html
    assert "uncommitted changes" not in html
    assert "<pre>" in html

    # 5 slices per channel -> slider max is 4 (0-indexed)
    slider = re.search(r'id="slice-slider"[^>]*max="(\d+)"', html)
    assert slider and slider.group(1) == "4"

    assert 'data-n-slices="5"' in html
    assert f'data-slice-base="{REVIEW_URL}slice/green/"' in html
    assert f'data-contrast-base="{REVIEW_URL}contrast/green/"' in html


def test_review_page_header(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "<h1>ses-001 &middot; In-vivo z-stack</h1>" in html
    # A folder that exists, unlike one named after the stack.
    assert ">rawdata/sub-001_id-A/ses-001/anat/<" in html


def test_review_page_breadcrumbs(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)
    crumbs = html.split('<nav class="breadcrumbs"')[1].split("</nav>")[0]

    links = re.findall(r'<a href="([^"]+)">([^<]+)</a>', crumbs)
    assert links == [
        ("/", "brain-browser"),
        ("/e/exp/", "exp"),
        ("/e/exp/?open=sub-001_id-A#open-subject", "sub-001_id-A"),
    ]
    assert 'id="open-subject"' in client.get(links[2][0]).get_data(as_text=True)


def test_prev_next_links(client):
    first_hrefs = _nav_hrefs(client.get(REVIEW_URL).get_data(as_text=True))
    assert first_hrefs == [NEXT_REVIEW_URL]  # first stack: no prev

    second_hrefs = _nav_hrefs(client.get(NEXT_REVIEW_URL).get_data(as_text=True))
    assert second_hrefs == [REVIEW_URL]  # last stack: no next


def test_prev_next_name_where_they_lead(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "sub-002_id-B &rsaquo;</a>" in html
    # Missing links leave a "-", so the layout is the same on every page.
    assert '<span class="none">&lsaquo; -</span>' in html
    related = html.split('<div class="related">')[1].split("</div>")[0]
    assert '<span class="none">-</span>' in related and "<a " not in related
    last = client.get(NEXT_REVIEW_URL).get_data(as_text=True)
    assert '<span class="none">- &rsaquo;</span>' in last


def test_slice_png_ok(client):
    response = client.get(REVIEW_URL + "slice/green/2.png")

    assert response.status_code == 200
    assert response.mimetype == "image/png"


def test_slice_out_of_range_404(client):
    response = client.get(REVIEW_URL + "slice/green/5.png")

    assert response.status_code == 404


def test_unknown_channel_404(client):
    response = client.get(REVIEW_URL + "slice/blue/0.png")

    assert response.status_code == 404


def test_slice_manual_contrast(client, experiment_root):
    from brain_browser.imaging import slice_png

    green = experiment_root / STACK_DIR / channel_file("green")

    # A negative low, since real data can be signed. Slice 2's values
    # (96-143) sit mid-range here, so swapped bounds would render black.
    manual = client.get(REVIEW_URL + "slice/green/2.png?low=-100&high=200").get_data()

    assert manual == slice_png(green, 2, contrast=(-100, 200))


def test_slice_manual_contrast_requires_both_bounds(client):
    response = client.get(REVIEW_URL + "slice/green/2.png?low=0")

    assert response.status_code == 400


def test_slice_manual_contrast_rejects_non_numeric_bounds(client):
    response = client.get(REVIEW_URL + "slice/green/2.png?low=a&high=b")

    assert response.status_code == 400


def test_slice_contrast_json(tmp_path):
    # One bright outlier, so auto mode's percentile range (what this
    # route must return) differs from the slice's plain min/max.
    folder = tmp_path / STACK_DIR
    folder.mkdir(parents=True)
    arr = np.arange(-500, 500, dtype=np.int16)
    arr[-1] = 30000
    tifffile.imwrite(folder / channel_file("green"), arr.reshape(1, 20, 50))

    client = create_app(write_experiments(tmp_path, tmp_path)).test_client()

    response = client.get(REVIEW_URL + "contrast/green/0.json")

    assert response.status_code == 200
    assert response.get_json() == {"low": -498, "high": 497}


def test_slice_contrast_json_unknown_channel_404(client):
    response = client.get(REVIEW_URL + "contrast/blue/0.json")

    assert response.status_code == 404


def test_slice_contrast_json_out_of_range_404(client):
    response = client.get(REVIEW_URL + "contrast/green/5.json")

    assert response.status_code == 404


def test_traversal_404(client):
    assert client.get(f"/e/exp/../ses-001/anat/{STEM}/").status_code == 404
    assert client.get("/e/exp/sub-001_id-A/ses-001/anat/nonexistent/").status_code == 404
    # name=".." naively joined onto .../anat/ resolves to the real
    # ses-001/ directory - find_stack must reject it because ".." is
    # not a <name> in its own discovered listing, not merely because
    # nothing exists there.
    assert client.get("/e/exp/sub-001_id-A/ses-001/anat/../").status_code == 404


def test_unsupported_channel_shows_message(tmp_path):
    folder = tmp_path / STACK_DIR
    folder.mkdir(parents=True)
    tifffile.imwrite(
        folder / channel_file("bad"),
        np.zeros((2, 3, 8, 6), dtype=np.int16),
        photometric="minisblack",
    )

    client = create_app(write_experiments(tmp_path, tmp_path)).test_client()

    response = client.get(REVIEW_URL)
    assert response.status_code == 200
    assert "cannot display" in response.get_data(as_text=True)

    response = client.get(REVIEW_URL + "slice/bad/0.png")
    assert response.status_code == 422
    assert response.mimetype == "text/plain"  # same shape as thumb's 422

    response = client.get(REVIEW_URL + "contrast/bad/0.json")
    assert response.status_code == 422


def test_save_verdict(client, experiment_root):
    response = client.post(
        REVIEW_URL + "qc", data={"verdict": "bad", "notes": "blur 40-60"}
    )

    assert response.status_code == 303

    record = read_qc(experiment_root / STACK_DIR / QC)
    assert record.verdict == "bad"
    assert record.notes == "blur 40-60"

    overview_html = client.get("/e/exp/").get_data(as_text=True)
    assert "bad" in overview_html


def test_save_invalid_verdict_400(client):
    response = client.post(
        REVIEW_URL + "qc", data={"verdict": "excellent", "notes": ""}
    )

    assert response.status_code == 400


def test_save_omitted_notes_preserves_existing_notes(client, experiment_root):
    client.post(REVIEW_URL + "qc", data={"verdict": "good", "notes": "keep me"})

    # No "notes" key at all in this POST, unlike every other caller in
    # this test file - simulates a future verdict-only control.
    response = client.post(REVIEW_URL + "qc", data={"verdict": "bad"})

    assert response.status_code == 303
    record = read_qc(experiment_root / STACK_DIR / QC)
    assert record.verdict == "bad"
    assert record.notes == "keep me"


def test_save_empty_notes_still_clears_existing_notes(client, experiment_root):
    client.post(REVIEW_URL + "qc", data={"verdict": "good", "notes": "keep me"})

    # "notes" key present but empty - a deliberate clear, not an
    # omission, so it must still take effect.
    response = client.post(REVIEW_URL + "qc", data={"verdict": "bad", "notes": ""})

    assert response.status_code == 303
    record = read_qc(experiment_root / STACK_DIR / QC)
    assert record.notes == ""


def test_review_page_shows_formatted_timestamp(client):
    client.post(REVIEW_URL + "qc", data={"verdict": "good", "notes": ""})

    html = client.get(REVIEW_URL).get_data(as_text=True)

    # Date and time separated by a space, no seconds/microseconds -
    # distinguishes this from the raw ISO-8601 string write_qc stores
    # (e.g. "2026-10-27T13:59:01.123456+00:00").
    assert re.search(r"Last updated: \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", html)


def test_no_output_stack_page(client):
    response = client.get(NEXT_REVIEW_URL)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "no-output" in html
    assert '<form' in html
    # Its only file is the log of a run that failed.
    assert 'class="warning run-failed"' in html


def _write_log(experiment_root, text):
    (experiment_root / STACK_DIR / LOG).write_text(text)


def test_review_page_shows_run_result(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    # The result line itself, not just the same text inside the log.
    assert re.search(r'<p class="result">\s*Result:\s*SUCCESS', html)
    assert "run-failed" not in html


def test_review_page_warns_when_run_failed(client, experiment_root):
    _write_log(experiment_root, "Toolbox commit: c094e58\nResult: ERROR out of memory\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert re.search(r'<p class="result">\s*Result:\s*<span class="warning">ERROR out of memory', html)
    banner = re.search(r'<p class="warning run-failed">(.*?)</p>', html, re.S)
    assert banner and "ERROR out of memory" in banner.group(1)
    assert "incomplete" in banner.group(1)
    # Above the viewer, so it's seen before anything it casts doubt on.
    assert html.index("run-failed") < html.index('class="viewer"')


def test_review_page_warns_when_run_never_finished(client, experiment_root):
    _write_log(experiment_root, "Toolbox commit: c094e58\nRegistering slice 3 of 5\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "no Result line" in html
    assert 'class="warning run-failed"' in html


def test_review_page_no_run_warning_without_log(client, experiment_root):
    (experiment_root / STACK_DIR / LOG).unlink()

    html = client.get(REVIEW_URL).get_data(as_text=True)

    # No log at all is already its own "no log found" message.
    assert "no log found" in html
    assert "run-failed" not in html


def test_review_page_commit_found_beyond_trim_log_truncation(client, experiment_root):
    # The commit line is near the top; trim_log keeps only the end.
    lines = ["Toolbox commit: c094e58"] + [f"line {i}" for i in range(6000)]
    _write_log(experiment_root, "\n".join(lines))

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "Commit: c094e58" in html
    assert "earlier lines omitted" in html


def test_review_page_flags_uncommitted_changes(client, experiment_root):
    log_path = experiment_root / STACK_DIR / LOG
    log_path.write_text("Toolbox commit: c094e58 (with uncommitted changes)\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "Commit: c094e58" in html
    assert "uncommitted changes" in html


def test_review_page_opens_the_subject_folder(client, experiment_root, monkeypatch):
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: calls.append(args))
    html = client.get(REVIEW_URL).get_data(as_text=True)
    action = html.split('<form method="post" action="')[1].split('"')[0]

    assert client.post(action).status_code == 204
    assert calls == [(["open", str(experiment_root / "rawdata/sub-001_id-A")],)]


def test_sidecar_html_escaped(client, experiment_root):
    sidecar = experiment_root / STACK_DIR / "z-stack parameters.md"
    sidecar.write_text("<script>x</script>")

    response = client.get(REVIEW_URL)

    assert "<script>" not in response.get_data(as_text=True)


def test_sidecar_markdown_link_injection_stripped(client, experiment_root):
    # This link has no literal `<`/`>` in the source - Markdown itself
    # generates the <a> tag from `[...](...)`  syntax, so an escaping
    # pass over the source text alone wouldn't catch it.
    sidecar = experiment_root / STACK_DIR / "z-stack parameters.md"
    sidecar.write_text("[click here](javascript:alert(1))")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "javascript:" not in html
    assert "click here" in html  # the link text itself is still shown



def test_review_page_shows_acquisition_and_registration_tables(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert re.search(r"<th[^>]*>Z-step</th>\s*<td>2 µm</td>", html)
    assert re.search(r"<th[^>]*>Slices</th>\s*<td>5 of 6</td>", html)
    assert re.search(r"<th[^>]*>sigma</th>\s*<td>2</td>", html)


def test_review_page_shows_registration_plot(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert '<svg class="registration-plot"' in html
    assert 'data-n-slices="5"' in html.split('<svg class="registration-plot"')[1]


def test_review_page_no_metadata_found(client, experiment_root):
    (experiment_root / STACK_DIR / GREEN_JSON).unlink()
    (experiment_root / STACK_DIR / channel_file("red", ".json")).unlink()
    (experiment_root / STACK_DIR / SLICES).unlink()

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "no metadata found" in html
    assert "no slice table found" in html
    assert "registration-plot" not in html


def test_no_output_stack_shows_missing_metadata(client):
    html = client.get(NEXT_REVIEW_URL).get_data(as_text=True)

    assert "no metadata found" in html
    assert "no slice table found" in html
    assert "no experimenter notes found" in html  # no .md beside it


def test_review_page_unreadable_metadata(client, experiment_root):
    (experiment_root / STACK_DIR / GREEN_JSON).write_text('{"SI": {')
    (experiment_root / STACK_DIR / SLICES).write_text("slice,zUm\n1,0\n")

    response = client.get(REVIEW_URL)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f"cannot read {GREEN_JSON}" in html
    assert f"{SLICES} has no shiftXPx column" in html


def test_review_page_warns_on_averaged_frames(client, experiment_root):
    path = experiment_root / STACK_DIR / GREEN_JSON
    metadata = json.loads(path.read_text())
    metadata["SI"]["hScan2D"]["logAverageFactor"] = 2
    path.write_text(json.dumps(metadata))

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "averaged" in html
    assert "unreliable" in html


def test_review_page_no_averaged_frames_warning_normally(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "unreliable" not in html


def test_review_page_no_averaged_frames_warning_when_field_absent(client, experiment_root):
    path = experiment_root / STACK_DIR / GREEN_JSON
    metadata = json.loads(path.read_text())
    del metadata["SI"]["hScan2D"]["logAverageFactor"]
    path.write_text(json.dumps(metadata))

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "unreliable" not in html


def test_sidecar_is_behind_a_toggle(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    details = re.search(r'<details class="sidecars">(.*?)</details>', html, re.S)
    assert details and "Z-step: 2um" in details.group(1)


def test_two_runs_in_one_session_are_reviewed_separately(tmp_path):
    folder = tmp_path / "rawdata/sub-001_id-A/ses-001/anat"
    folder.mkdir(parents=True)
    for run in ["run-01", "run-02"]:
        stem = f"sub-001_ses-001_{run}_data-zstack"
        tifffile.imwrite(folder / channel_file("red", stem=stem), np.zeros((2, 8, 6), dtype=np.int16))
    client = create_app(write_experiments(tmp_path, tmp_path)).test_client()
    url = "/e/exp/sub-001_id-A/ses-001/anat/sub-001_ses-001_{}_data-zstack/"

    overview = client.get("/e/exp/").get_data(as_text=True)
    assert url.format("run-01") in overview and url.format("run-02") in overview
    assert client.get(url.format("run-02")).status_code == 200

    response = client.post(url.format("run-01") + "qc", data={"verdict": "bad", "notes": ""})

    assert response.status_code == 303
    assert read_qc(folder / "sub-001_ses-001_run-01_data-qc.json").verdict == "bad"
    assert not (folder / "sub-001_ses-001_run-02_data-qc.json").exists()
    run_02 = client.get(url.format("run-02")).get_data(as_text=True)
    assert '<span class="badge badge-unreviewed">unreviewed</span>' in run_02
    assert "In-vivo z-stack (run-02)</h1>" in run_02
    # The subject is the same, so the link names the run instead.
    assert "&lsaquo; ses-001 (run-01)</a>" in run_02
