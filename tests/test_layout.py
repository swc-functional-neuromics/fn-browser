from pathlib import Path

from brain_browser.layout import (
    Derivative,
    find_derivative,
    list_derivatives,
    rawdata_sidecars,
    unprocessed_sessions,
)


def test_lists_derivative_folders(experiment_root):
    derivatives = list_derivatives(experiment_root)

    assert [d.key for d in derivatives] == [
        ("sub-001_id-A", "ses-01", "funcimg", "z-stack"),
        ("sub-002_id-B", "ses-01", "funcimg", "z-stack"),
    ]


def test_channels_are_tiff_stems(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}

    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    assert set(sub_001.channels()) == {"green", "red"}

    sub_002 = derivatives[("sub-002_id-B", "ses-01", "funcimg", "z-stack")]
    assert sub_002.channels() == {}


def test_channels_sorted_by_stem(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]

    assert list(sub_001.channels()) == ["green", "red"]


def test_log_path(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}

    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    assert sub_001.log_path() == sub_001.path / "zplanes2tiff_2026-11-16_134532.log"

    sub_002 = derivatives[("sub-002_id-B", "ses-01", "funcimg", "z-stack")]
    assert sub_002.log_path() is None


def test_log_path_picks_newest_run(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    # Written last but timestamped earliest - the run's own timestamp in
    # the name decides, not which file happens to be newest on disk.
    (sub_001.path / "zplanes2tiff_2026-11-17_090000.log").write_text("newer run")
    (sub_001.path / "zplanes2tiff_2026-11-15_090000.log").write_text("older run")

    assert sub_001.log_path() == sub_001.path / "zplanes2tiff_2026-11-17_090000.log"


def test_find_derivative_rejects_traversal(experiment_root):
    assert (
        find_derivative(experiment_root, "..", "ses-01", "funcimg", "z-stack")
        is None
    )
    assert (
        find_derivative(
            experiment_root, "sub-001_id-A", "ses-01", "funcimg", "unknown"
        )
        is None
    )


def test_find_derivative_rejects_traversal_into_rawdata(experiment_root):
    # A naive implementation that builds
    # root/"derivatives"/subject/session/datatype/name directly would
    # resolve this to root/rawdata/sub-001_id-A/ses-01, which is a real
    # directory (just not a derivative) — proving the lookup only
    # matches a real entry from list_derivatives, not any directory
    # reachable via "..".
    assert (
        find_derivative(
            experiment_root, "..", "rawdata", "sub-001_id-A", "ses-01"
        )
        is None
    )


def test_find_derivative_finds_a_real_one(experiment_root):
    found = find_derivative(
        experiment_root, "sub-001_id-A", "ses-01", "funcimg", "z-stack"
    )

    assert found is not None
    assert found.key == ("sub-001_id-A", "ses-01", "funcimg", "z-stack")


def test_dot_named_folder_excluded(experiment_root):
    keys = [d.key for d in list_derivatives(experiment_root)]

    assert (
        "sub-001_id-A",
        "ses-01",
        "funcimg",
        ".ipynb_checkpoints",
    ) not in keys


def test_unprocessed_sessions(experiment_root):
    assert unprocessed_sessions(experiment_root) == [("sub-003_id-C", "ses-01")]


def test_rawdata_sidecars(experiment_root):
    sidecars = rawdata_sidecars(
        experiment_root, "sub-001_id-A", "ses-01", "funcimg"
    )

    assert [p.name for p in sidecars] == ["z-stack parameters.md"]


def test_rawdata_sidecars_missing_folder_returns_empty(experiment_root):
    sidecars = rawdata_sidecars(
        experiment_root, "sub-999_id-Z", "ses-01", "funcimg"
    )

    assert sidecars == []


def test_rawdata_sidecars_rejects_traversal(experiment_root):
    # A naive implementation building root/"rawdata"/subject/session/
    # datatype directly would resolve this to root itself, and could
    # return files from well outside rawdata/.
    (experiment_root / "secret.md").write_text("leak")

    sidecars = rawdata_sidecars(experiment_root, "..", ".", ".")

    assert sidecars == []


def test_missing_derivatives_dir(tmp_path):
    (tmp_path / "rawdata").mkdir()

    assert list_derivatives(tmp_path) == []


def test_metadata_path_is_first_channels_json(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]

    # green sorts before red; the two files differ only in "channel".
    assert sub_001.metadata_path() == sub_001.path / "green.json"


def test_metadata_path_falls_back_to_next_channel(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    (sub_001.path / "green.json").unlink()

    assert sub_001.metadata_path() == sub_001.path / "red.json"


def test_metadata_path_none_without_json(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    (sub_001.path / "green.json").unlink()
    (sub_001.path / "red.json").unlink()

    assert sub_001.metadata_path() is None


def test_metadata_path_none_without_channels(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_002 = derivatives[("sub-002_id-B", "ses-01", "funcimg", "z-stack")]

    assert sub_002.metadata_path() is None


def test_slice_table_path(experiment_root):
    derivatives = {d.key: d for d in list_derivatives(experiment_root)}
    sub_001 = derivatives[("sub-001_id-A", "ses-01", "funcimg", "z-stack")]
    assert sub_001.slice_table_path() == sub_001.path / "slices.csv"

    sub_002 = derivatives[("sub-002_id-B", "ses-01", "funcimg", "z-stack")]
    assert sub_002.slice_table_path() is None
