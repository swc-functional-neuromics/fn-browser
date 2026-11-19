import json

import numpy as np
import tifffile

from brain_browser.app import create_app


def test_root_redirects_to_first_available(tmp_path):
    # "gone" listed first but unavailable, "exp" second but available -
    # distinguishes "first available" from just "first listed".
    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps(
            {
                "experiments": [
                    {"name": "gone", "path": str(tmp_path / "missing")},
                    {"name": "exp", "path": str(tmp_path / "exp-root")},
                ]
            }
        )
    )
    (tmp_path / "exp-root").mkdir()
    client = create_app(config_path).test_client()

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/e/exp/")


def test_root_with_no_available_experiments_renders_switcher_only(tmp_path):
    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps(
            {"experiments": [{"name": "gone", "path": str(tmp_path / "missing")}]}
        )
    )
    client = create_app(config_path).test_client()

    response = client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "gone" in html
    assert "unavailable" in html


def test_switcher_marks_unavailable(client):
    response = client.get("/e/exp/")

    html = response.get_data(as_text=True)
    assert "gone" in html
    assert "unavailable" in html


def test_unavailable_experiment_404(client):
    response = client.get("/e/gone/")

    assert response.status_code == 404


def test_unknown_experiment_404(client):
    response = client.get("/e/nope/")

    assert response.status_code == 404


def _rows(html: str) -> list[str]:
    """Split overview/grid HTML into its <tr>/<div class="card"> chunks,
    so a test can check a value sits in the *same* row/card as another,
    not just anywhere on the page."""
    return html.split("<tr>")[1:]


def _cards(html: str) -> list[str]:
    """Grid-view HTML split into one chunk per card - each chunk runs up
    to the next card's opening tag (or end of document for the last
    one), so it's the whole card's content, not just whatever precedes
    the first nested </div> inside it."""
    return html.split('<div class="card">')[1:]


def test_overview_table_rows(client):
    response = client.get("/e/exp/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    rows = _rows(html)

    sub_001_row = next(r for r in rows if "sub-001_id-A" in r)
    assert "unreviewed" in sub_001_row
    assert "c094e58" in sub_001_row
    assert "uncommitted" not in sub_001_row

    sub_002_row = next(r for r in rows if "sub-002_id-B" in r)
    assert "no-output" in sub_002_row


def test_overview_notes_truncated_and_escaped(client, experiment_root):
    # 26 + 54 = 80 chars of script tag + filler exactly fill the cut;
    # the marker starts at character 86, safely past it, and (unlike a
    # run of repeated characters) can't accidentally appear as a
    # substring of anything within the first 80 characters.
    long_notes = "<script>alert(1)</script>" + "x" * 60 + "SHOULD-NOT-APPEAR"
    qc_path = (
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/qc.json"
    )
    qc_path.write_text(json.dumps({"verdict": "good", "notes": long_notes}))

    response = client.get("/e/exp/")

    html = response.get_data(as_text=True)
    assert "<script>" not in html
    assert "SHOULD-NOT-APPEAR" not in html
    sub_001_row = next(r for r in _rows(html) if "sub-001_id-A" in r)
    # The cut happens on the original 80 characters, before escaping -
    # not 80 characters of the escaped (longer) HTML.
    assert long_notes[:80] in sub_001_row.replace("&lt;", "<").replace(
        "&gt;", ">"
    )


def test_overview_commit_found_beyond_trim_log_truncation(
    client, experiment_root
):
    # Regression test: find_commit must search the full log, not
    # trim_log's display text - the hash sits on line 1 here, followed
    # by far more than trim_log's default max_lines, which would
    # otherwise cut it away.
    log_path = (
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
        / "zplanes2tiff_2026-11-16_134532.log"
    )
    lines = ["Toolbox commit: 3184a102002a5843043f837fac6d9f04d717cddf"]
    lines += [f"line {i}" for i in range(6000)]
    log_path.write_text("\n".join(lines))

    response = client.get("/e/exp/")

    html = response.get_data(as_text=True)
    sub_001_row = next(r for r in _rows(html) if "sub-001_id-A" in r)
    assert "3184a10" in sub_001_row


def test_overview_flags_uncommitted_changes(client, experiment_root):
    log_path = (
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
        / "zplanes2tiff_2026-11-16_134532.log"
    )
    log_path.write_text("Toolbox commit: c094e58 (with uncommitted changes)\n")

    html = client.get("/e/exp/").get_data(as_text=True)

    sub_001_row = next(r for r in _rows(html) if "sub-001_id-A" in r)
    assert "c094e58 + uncommitted" in sub_001_row


def test_overview_grid_thumbnail_url_matches_derivative_url(client):
    from brain_browser.app import derivative_url
    from brain_browser.layout import list_derivatives

    response = client.get("/e/exp/?view=grid")
    html = response.get_data(as_text=True)

    src = html.split('<img src="')[1].split('"')[0]

    # Recompute independently via list_derivatives + derivative_url,
    # rather than hand-writing the expected URL, so this can't drift
    # from derivative_url's actual behavior the way a literal string
    # comparison could.
    derivatives = {d.subject: d for d in list_derivatives(_exp_root(client))}
    expected = derivative_url("exp", derivatives["sub-001_id-A"]) + "thumb/green.png"
    assert src == expected

    assert client.get(src).status_code == 200


def test_overview_grid_thumbnail_links_to_review_page(client):
    from brain_browser.app import derivative_url
    from brain_browser.layout import list_derivatives

    html = client.get("/e/exp/?view=grid").get_data(as_text=True)

    card = html.split('<div class="card">')[1].split("</div>")[0]
    href = card.split('<a href="')[1].split('"')[0]

    derivatives = {d.subject: d for d in list_derivatives(_exp_root(client))}
    assert href == derivative_url("exp", derivatives["sub-001_id-A"])


def _exp_root(client):
    return client.application.config["EXPERIMENTS"]["exp"].path


def test_overview_grid_thumbnail_url_escapes_channel_name(tmp_path):
    # "green"/"red" in the shared fixture are already URL-safe, so they
    # can't catch a missing quote() - a channel name with a space can.
    z_stack = tmp_path / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    z_stack.mkdir(parents=True)
    tifffile.imwrite(z_stack / "my channel.tiff", np.zeros((2, 2), dtype="int16"))

    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(tmp_path)}]})
    )
    client = create_app(config_path).test_client()

    html = client.get("/e/exp/?view=grid").get_data(as_text=True)
    src = html.split('<img src="')[1].split('"')[0]

    assert "my channel" not in src  # the raw, unescaped space
    assert client.get(src).status_code == 200


def test_overview_table_row_has_open_folder_button(client):
    html = client.get("/e/exp/").get_data(as_text=True)
    row = next(r for r in _rows(html) if "sub-001_id-A" in r)

    assert "open-folder" in row


def test_overview_grid_card_has_open_folder_button(client):
    html = client.get("/e/exp/?view=grid").get_data(as_text=True)
    card = next(c for c in _cards(html) if "sub-001_id-A" in c)

    assert "open-folder" in card


def test_overview_shows_qc_unreadable(client, experiment_root):
    qc_path = (
        experiment_root
        / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/qc.json"
    )
    qc_path.write_text("{not json")

    response = client.get("/e/exp/")

    assert response.status_code == 200
    assert "qc-unreadable" in response.get_data(as_text=True)


def test_overview_status_summary_has_a_fixed_order(tmp_path):
    # Named/walked so statuses are *encountered* no-output, bad,
    # unreviewed (sub-001, sub-002, sub-003 in that order) - the
    # opposite of the fixed display order (unreviewed, ..., bad,
    # no-output), so a plain encounter-order Counter would get this
    # wrong.
    root = tmp_path
    (root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack").mkdir(parents=True)

    bad = root / "derivatives/sub-002_id-B/ses-01/funcimg/z-stack"
    bad.mkdir(parents=True)
    tifffile.imwrite(bad / "ch.tiff", np.zeros((2, 2), dtype="int16"))
    (bad / "qc.json").write_text(json.dumps({"verdict": "bad"}))

    unreviewed = root / "derivatives/sub-003_id-C/ses-01/funcimg/z-stack"
    unreviewed.mkdir(parents=True)
    tifffile.imwrite(unreviewed / "ch.tiff", np.zeros((2, 2), dtype="int16"))

    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(root)}]})
    )
    client = create_app(config_path).test_client()

    html = client.get("/e/exp/").get_data(as_text=True)
    summary = html.split('class="summary"')[1].split("</p>")[0]

    assert (
        summary.find("unreviewed")
        < summary.find("bad")
        < summary.find("no-output")
    )


def test_overview_grid_has_thumbnails(client):
    response = client.get("/e/exp/?view=grid")

    assert response.status_code == 200
    assert "/thumb/green.png" in response.get_data(as_text=True)


def test_thumb_png(client):
    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/thumb/green.png"
    )

    assert response.status_code == 200
    assert response.mimetype == "image/png"


def test_thumb_unknown_channel_404(client):
    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/thumb/blue.png"
    )

    assert response.status_code == 404


def test_thumb_unknown_derivative_404(client):
    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/unknown/thumb/green.png"
    )

    assert response.status_code == 404


def test_thumb_traversal_404(client):
    # find_derivative never builds a path from these segments, so a ".."
    # value simply can't match any real derivative's key - verified this
    # isn't normalized away before reaching the route, for both a plain
    # ".." and its percent-encoded form.
    for path in [
        "/e/exp/../ses-01/funcimg/z-stack/thumb/green.png",
        "/e/exp/%2e%2e/ses-01/funcimg/z-stack/thumb/green.png",
    ]:
        assert client.get(path).status_code == 404


def test_thumb_unsupported_stack_422(tmp_path):
    z_stack = tmp_path / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    z_stack.mkdir(parents=True)
    (z_stack / "broken.tiff").write_bytes(b"not a tiff")

    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(tmp_path)}]})
    )
    client = create_app(config_path).test_client()

    response = client.get(
        "/e/exp/sub-001_id-A/ses-01/funcimg/z-stack/thumb/broken.png"
    )

    assert response.status_code == 422
    assert response.mimetype == "text/plain"  # same shape as slice_image's 422
