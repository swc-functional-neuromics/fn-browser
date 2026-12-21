import tifffile
import numpy as np

from brain_browser.layout import (
    find_derivative,
    list_derivatives,
    unprocessed_sessions,
)
from tests.conftest import LOG, PREFIX, QC, SLICES, STACK_DIR, STEM, channel_file

SUB_001 = ("sub-001_id-A", "ses-001", "anat", STEM)
SUB_002 = ("sub-002_id-B", "ses-001", "anat", "sub-002_ses-001_data-zstack")


def _by_key(root):
    return {d.key: d for d in list_derivatives(root)}


def test_lists_stacks_by_stem(experiment_root):
    # sub-002 has only a failed run's log; the old derivatives/ layout,
    # the acquisition-only sub-003 and the dot-named folder don't count.
    assert [d.key for d in list_derivatives(experiment_root)] == [SUB_001, SUB_002]


def test_stack_found_from_any_of_its_outputs(tmp_path):
    for i, name in enumerate(
        [
            channel_file("green", stem="sub-001_ses-001_data-zstack"),
            "sub-001_ses-001_data-zstack_channel-green.json",
            "sub-001_ses-001_data-slices.csv",
            "sub-001_ses-001_software-zplanes2tiff_datetime-20261116T134532.log",
        ]
    ):
        root = tmp_path / str(i)
        folder = root / "rawdata/sub-001/ses-001/anat"
        folder.mkdir(parents=True)
        (folder / name).write_bytes(b"")

        assert [d.name for d in list_derivatives(root)] == [STEM], name


def test_unrelated_files_are_not_stacks(tmp_path):
    folder = tmp_path / "rawdata/sub-001/ses-001/anat"
    folder.mkdir(parents=True)
    for name in [
        "z-stack parameters.md",
        "sub-001_ses-001_data-qc.json",  # a QC record alone isn't a stack
        "sub-001_ses-001_data-other.tiff",
        "green.tiff",
        # backup and editor copies of real outputs
        "sub-001_ses-001_data-slices.csv.bak",
        "sub-001_ses-001_data-slices.csv~",
    ]:
        (folder / name).write_bytes(b"")

    assert list_derivatives(tmp_path) == []


def test_two_runs_in_one_folder_are_two_stacks(tmp_path):
    folder = tmp_path / "rawdata/sub-001/ses-001/anat"
    folder.mkdir(parents=True)
    for prefix in ["sub-001_ses-001_run-01", "sub-001_ses-001_run-02"]:
        (folder / f"{prefix}_data-slices.csv").write_bytes(b"")

    assert [d.name for d in list_derivatives(tmp_path)] == [
        "sub-001_ses-001_run-01_data-zstack",
        "sub-001_ses-001_run-02_data-zstack",
    ]


def test_misplaced_acquisition_folder_is_never_read(tmp_path):
    # Put directly in the session folder, where a datatype folder would be.
    misplaced = tmp_path / "rawdata/sub-001/ses-001/sub-001_ses-001_software-scanimage"
    misplaced.mkdir(parents=True)
    (misplaced / channel_file("red")).write_bytes(b"")

    assert list_derivatives(tmp_path) == []


def test_prefix(experiment_root):
    assert _by_key(experiment_root)[SUB_001].prefix == PREFIX


def test_channels_are_labels(experiment_root):
    stacks = _by_key(experiment_root)

    # Not the dot-file copy, the folder named like a TIFF, or anything in
    # the acquisition subfolder.
    assert list(stacks[SUB_001].channels()) == ["green", "red"]
    assert stacks[SUB_001].channels()["green"] == experiment_root / STACK_DIR / channel_file("green")
    assert stacks[SUB_002].channels() == {}


def test_channels_only_from_this_stem(experiment_root):
    folder = experiment_root / STACK_DIR
    tifffile.imwrite(
        folder / channel_file("blue", stem="sub-001_ses-001_run-02_data-zstack"),
        np.zeros((2, 2), dtype=np.int16),
    )

    assert list(_by_key(experiment_root)[SUB_001].channels()) == ["green", "red"]


def test_channels_ignore_hand_renamed_copies(experiment_root):
    folder = experiment_root / STACK_DIR
    for label in ["red copy", "red_old", "red-1"]:
        tifffile.imwrite(folder / channel_file(label), np.zeros((2, 2), dtype=np.int16))

    assert list(_by_key(experiment_root)[SUB_001].channels()) == ["green", "red"]


def test_copy_alone_is_not_a_stack(tmp_path):
    folder = tmp_path / "rawdata/sub-001/ses-001/anat"
    folder.mkdir(parents=True)
    (folder / channel_file("red copy")).write_bytes(b"")

    assert list_derivatives(tmp_path) == []


def test_channels_of_a_prefix_with_regex_characters(tmp_path):
    # Any prefix is listed as its own stack, so its name may hold characters
    # such as "(" that mean something in a regex.
    folder = tmp_path / "rawdata/sub-001/ses-001/anat"
    folder.mkdir(parents=True)
    (folder / "old(1)_data-zstack_channel-red.tiff").write_bytes(b"")

    assert [list(d.channels()) for d in list_derivatives(tmp_path)] == [["red"]]


def test_channels_ignore_metadata_without_its_tiff(experiment_root):
    # Each channel's JSON shares its TIFF's stem; it isn't a channel itself.
    sub_001 = _by_key(experiment_root)[SUB_001]
    (sub_001.path / channel_file("red")).unlink()

    assert list(sub_001.channels()) == ["green"]


def test_log_path(experiment_root):
    stacks = _by_key(experiment_root)

    assert stacks[SUB_001].log_path() == experiment_root / STACK_DIR / LOG
    assert stacks[SUB_002].log_path().name.startswith("sub-002_ses-001_software-zplanes2tiff")


def test_log_path_picks_newest_run(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]
    # Written last but timestamped earliest - the run's own timestamp in
    # the name decides, not which file happens to be newest on disk.
    newer = f"{PREFIX}_software-zplanes2tiff_datetime-20261117T090000.log"
    (sub_001.path / newer).write_text("newer run")
    (sub_001.path / f"{PREFIX}_software-zplanes2tiff_datetime-20261115T090000.log").write_text(
        "older run"
    )

    assert sub_001.log_path() == sub_001.path / newer


def test_log_path_only_this_stacks_logs(tmp_path):
    # Two acquisitions in one folder: each stack shows its own log, even
    # though run-02's sorts after run-01's.
    folder = tmp_path / "rawdata/sub-001/ses-001/anat"
    folder.mkdir(parents=True)
    run_01 = "sub-001_ses-001_run-01_software-zplanes2tiff_datetime-20261116T134532.log"
    run_02 = "sub-001_ses-001_run-02_software-zplanes2tiff_datetime-20261117T090000.log"
    (folder / run_01).write_text("")
    (folder / run_02).write_text("")

    assert [d.log_path().name for d in list_derivatives(tmp_path)] == [run_01, run_02]


def test_log_path_ignores_other_suffixes(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]
    (sub_001.path / f"{PREFIX}_software-zplanes2tiff_datetime-20261117T090000.txt").write_text("")

    assert sub_001.log_path() == sub_001.path / LOG


def test_log_path_none_without_log(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]
    (sub_001.path / LOG).unlink()

    assert sub_001.log_path() is None


def test_qc_path(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]

    assert sub_001.qc_path() == experiment_root / STACK_DIR / QC


def test_find_derivative_finds_a_real_one(experiment_root):
    found = find_derivative(experiment_root, *SUB_001)

    assert found is not None
    assert found.key == SUB_001


def test_find_derivative_rejects_unknown_and_traversal(experiment_root):
    assert find_derivative(experiment_root, "sub-001_id-A", "ses-001", "anat", "unknown") is None
    assert find_derivative(experiment_root, "..", "ses-001", "anat", STEM) is None
    # A naive implementation building root/"rawdata"/subject/session/datatype
    # would resolve these to real directories.
    assert find_derivative(experiment_root, "sub-001_id-A", "ses-001", "..", STEM) is None
    assert (
        find_derivative(experiment_root, "sub-001_id-A", "ses-001", "anat", f"{PREFIX}_software-scanimage")
        is None
    )


def test_unprocessed_sessions(experiment_root):
    assert unprocessed_sessions(experiment_root) == [("sub-003_id-C", "ses-001")]


def test_unprocessed_needs_acquisition_files(experiment_root):
    # A session holding only notes, or some other subfolder, has nothing to
    # process.
    notes_only = experiment_root / "rawdata/sub-006_id-F/ses-001/anat"
    notes_only.mkdir(parents=True)
    (notes_only / "z-stack parameters.md").write_text("")
    (notes_only / "figures").mkdir()

    assert unprocessed_sessions(experiment_root) == [("sub-003_id-C", "ses-001")]


def test_sidecars(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]

    assert [p.name for p in sub_001.sidecars()] == ["z-stack parameters.md"]


def test_sidecars_empty(experiment_root):
    assert _by_key(experiment_root)[SUB_002].sidecars() == []


def test_missing_rawdata_dir(tmp_path):
    (tmp_path / "derivatives").mkdir()

    assert list_derivatives(tmp_path) == []


def test_metadata_path_is_first_channels_json(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]

    # green sorts before red; the two files differ only in "channel".
    assert sub_001.metadata_path() == sub_001.path / channel_file("green", ".json")


def test_metadata_path_falls_back_to_next_channel(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]
    (sub_001.path / channel_file("green", ".json")).unlink()

    assert sub_001.metadata_path() == sub_001.path / channel_file("red", ".json")


def test_metadata_path_none_without_json(experiment_root):
    sub_001 = _by_key(experiment_root)[SUB_001]
    (sub_001.path / channel_file("green", ".json")).unlink()
    (sub_001.path / channel_file("red", ".json")).unlink()

    assert sub_001.metadata_path() is None


def test_metadata_path_none_without_channels(experiment_root):
    assert _by_key(experiment_root)[SUB_002].metadata_path() is None


def test_slice_table_path(experiment_root):
    stacks = _by_key(experiment_root)

    assert stacks[SUB_001].slice_table_path() == experiment_root / STACK_DIR / SLICES
    assert stacks[SUB_002].slice_table_path() is None
