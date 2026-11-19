import json
import re

import numpy as np
import tifffile

from brain_browser.app import create_app
from brain_browser.qc import read_qc

REVIEW_URL = "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/"
NEXT_REVIEW_URL = "/e/exp/sub-002_id-B/ses-01/funcimg/z-stack/"
Z_STACK = "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"


def _nav_hrefs(html: str) -> list[str]:
    nav = re.search(r'<nav class="prev-next">(.*?)</nav>', html, re.S).group(1)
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


def test_prev_next_links(client):
    first_hrefs = _nav_hrefs(client.get(REVIEW_URL).get_data(as_text=True))
    assert first_hrefs == [NEXT_REVIEW_URL]  # first derivative: no prev

    second_hrefs = _nav_hrefs(client.get(NEXT_REVIEW_URL).get_data(as_text=True))
    assert second_hrefs == [REVIEW_URL]  # last derivative: no next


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

    green = experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/green.tiff"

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
    z_stack = tmp_path / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    z_stack.mkdir(parents=True)
    arr = np.arange(-500, 500, dtype=np.int16)
    arr[-1] = 30000
    tifffile.imwrite(z_stack / "green.tiff", arr.reshape(1, 20, 50))

    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(tmp_path)}]})
    )
    client = create_app(config_path).test_client()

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
    assert (
        client.get("/e/exp/../ses-01/funcimg/z-stack/").status_code == 404
    )
    assert (
        client.get(
            "/e/exp/sub-001_id-A/ses-01/funcimg/nonexistent/"
        ).status_code
        == 404
    )
    # name=".." naively joined onto .../funcimg/ resolves to the real
    # ses-01/ directory - find_derivative must reject it because ".." is
    # not a <name> in its own discovered listing, not merely because
    # nothing exists there.
    assert (
        client.get(
            "/e/exp/sub-001_id-A/ses-01/funcimg/../"
        ).status_code
        == 404
    )


def test_unsupported_channel_shows_message(tmp_path):
    z_stack = tmp_path / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    z_stack.mkdir(parents=True)
    tifffile.imwrite(
        z_stack / "bad.tiff",
        np.zeros((2, 3, 8, 6), dtype=np.int16),
        photometric="minisblack",
    )

    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(tmp_path)}]})
    )
    client = create_app(config_path).test_client()

    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/"
    )
    assert response.status_code == 200
    assert "cannot display" in response.get_data(as_text=True)

    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/slice/bad/0.png"
    )
    assert response.status_code == 422
    assert response.mimetype == "text/plain"  # same shape as thumb's 422

    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/contrast/bad/0.json"
    )
    assert response.status_code == 422


def test_save_verdict(client, experiment_root):
    response = client.post(
        REVIEW_URL + "qc", data={"verdict": "bad", "notes": "blur 40-60"}
    )

    assert response.status_code == 303

    record = read_qc(
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    )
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
    record = read_qc(
        experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    )
    assert record.verdict == "bad"
    assert record.notes == "keep me"


def test_save_empty_notes_still_clears_existing_notes(client, experiment_root):
    client.post(REVIEW_URL + "qc", data={"verdict": "good", "notes": "keep me"})

    # "notes" key present but empty - a deliberate clear, not an
    # omission, so it must still take effect.
    response = client.post(REVIEW_URL + "qc", data={"verdict": "bad", "notes": ""})

    assert response.status_code == 303
    record = read_qc(
        experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    )
    assert record.notes == ""


def test_review_page_shows_formatted_timestamp(client):
    client.post(REVIEW_URL + "qc", data={"verdict": "good", "notes": ""})

    html = client.get(REVIEW_URL).get_data(as_text=True)

    # Date and time separated by a space, no seconds/microseconds -
    # distinguishes this from the raw ISO-8601 string write_qc stores
    # (e.g. "2026-10-27T13:59:01.123456+00:00").
    assert re.search(r"Last updated: \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", html)


def test_no_output_derivative_page(client):
    response = client.get(
        "/e/exp/sub-002_id-B/ses-01/funcimg/z-stack/"
    )

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "no-output" in html
    assert '<form' in html
    assert "no log found" in html


def _write_log(experiment_root, text):
    (experiment_root / Z_STACK / "zplanes2tiff_2026-11-16_134532.log").write_text(text)


def test_review_page_shows_run_result(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    # The result line itself, not just the same text inside the log.
    assert re.search(r'<p class="result">\s*Result:\s*SUCCESS', html)
    assert "dubious" not in html


def test_review_page_warns_when_run_failed(client, experiment_root):
    _write_log(experiment_root, "Toolbox commit: c094e58\nResult: ERROR out of memory\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert re.search(r'<p class="result">\s*Result:\s*<span class="warning">ERROR out of memory', html)
    banner = re.search(r'<p class="warning run-failed">(.*?)</p>', html, re.S)
    assert banner and "dubious" in banner.group(1)
    # Above the viewer, so it's seen before anything it casts doubt on.
    assert html.index("run-failed") < html.index('class="viewer"')


def test_review_page_warns_when_run_never_finished(client, experiment_root):
    _write_log(experiment_root, "Toolbox commit: c094e58\nRegistering slice 3 of 5\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "no Result line" in html
    assert 'class="warning run-failed"' in html


def test_review_page_no_run_warning_without_log(client):
    # No log at all is already its own "no log found" message.
    html = client.get(NEXT_REVIEW_URL).get_data(as_text=True)

    assert "run-failed" not in html


def test_review_page_commit_found_beyond_trim_log_truncation(client, experiment_root):
    # The commit line is near the top; trim_log keeps only the end.
    lines = ["Toolbox commit: c094e58"] + [f"line {i}" for i in range(6000)]
    _write_log(experiment_root, "\n".join(lines))

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "Commit: c094e58" in html
    assert "earlier lines omitted" in html


def test_review_page_flags_uncommitted_changes(client, experiment_root):
    log_path = (
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
        / "zplanes2tiff_2026-11-16_134532.log"
    )
    log_path.write_text("Toolbox commit: c094e58 (with uncommitted changes)\n")

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "Commit: c094e58" in html
    assert "uncommitted changes" in html


def test_open_folder_runs_open_on_derivative_path(client, experiment_root, monkeypatch):
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: calls.append(args))

    response = client.post(REVIEW_URL + "open-folder")

    assert response.status_code == 204
    derivative_path = str(
        experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    )
    assert calls == [(["open", derivative_path],)]


def test_review_page_has_open_folder_button(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert f'action="{REVIEW_URL}open-folder"' in html


def test_sidecar_html_escaped(client, experiment_root):
    sidecar = (
        experiment_root
        / "rawdata/sub-001_id-A/ses-01/funcimg/z-stack parameters.md"
    )
    sidecar.write_text("<script>x</script>")

    response = client.get(REVIEW_URL)

    assert "<script>" not in response.get_data(as_text=True)


def test_sidecar_markdown_link_injection_stripped(client, experiment_root):
    # This link has no literal `<`/`>` in the source - Markdown itself
    # generates the <a> tag from `[...](...)`  syntax, so an escaping
    # pass over the source text alone wouldn't catch it.
    sidecar = (
        experiment_root
        / "rawdata/sub-001_id-A/ses-01/funcimg/z-stack parameters.md"
    )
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
    (experiment_root / Z_STACK / "green.json").unlink()
    (experiment_root / Z_STACK / "red.json").unlink()
    (experiment_root / Z_STACK / "slices.csv").unlink()

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "no metadata found" in html
    assert "no slices.csv found" in html
    assert "registration-plot" not in html


def test_no_output_derivative_shows_missing_metadata(client):
    html = client.get(NEXT_REVIEW_URL).get_data(as_text=True)

    assert "no metadata found" in html
    assert "no slices.csv found" in html
    assert "no experimenter notes found" in html  # no rawdata folder at all


def test_review_page_unreadable_metadata(client, experiment_root):
    (experiment_root / Z_STACK / "green.json").write_text('{"SI": {')
    (experiment_root / Z_STACK / "slices.csv").write_text("slice,zUm\n1,0\n")

    response = client.get(REVIEW_URL)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "cannot read green.json" in html
    assert "slices.csv has no shiftXPx column" in html


def test_review_page_warns_on_averaged_frames(client, experiment_root):
    path = experiment_root / Z_STACK / "green.json"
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
    path = experiment_root / Z_STACK / "green.json"
    metadata = json.loads(path.read_text())
    del metadata["SI"]["hScan2D"]["logAverageFactor"]
    path.write_text(json.dumps(metadata))

    html = client.get(REVIEW_URL).get_data(as_text=True)

    assert "unreliable" not in html


def test_sidecar_is_behind_a_toggle(client):
    html = client.get(REVIEW_URL).get_data(as_text=True)

    details = re.search(r'<details class="sidecars">(.*?)</details>', html, re.S)
    assert details and "Z-step: 2um" in details.group(1)
