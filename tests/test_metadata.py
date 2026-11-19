import json
import math

import pytest

from brain_browser.metadata import (
    MetadataError,
    read_slice_table,
    read_stack_metadata,
)
from tests.conftest import SLICES_CSV, ZSTACK_METADATA


def _write_metadata(tmp_path, metadata):
    path = tmp_path / "green.json"
    path.write_text(json.dumps(metadata))
    return path


def _copy_metadata():
    return json.loads(json.dumps(ZSTACK_METADATA))


def test_acquisition_rows(tmp_path):
    meta = read_stack_metadata(_write_metadata(tmp_path, ZSTACK_METADATA))

    assert meta.acquisition == [
        ("Acquired", "2026-07-02 17:42:54"),
        ("Slices", "5 of 6"),
        ("Z-step", "2 µm"),
        ("Pixel size", "0.396 × 0.396 µm"),
        ("FOV", "202.5 × 202.5 µm"),
        ("Zoom", "1"),
        ("Frame rate", "30.0 Hz"),
        ("Frames per slice", "100"),
        ("Bidirectional scan", "yes"),
    ]


def test_registration_rows(tmp_path):
    meta = read_stack_metadata(_write_metadata(tmp_path, ZSTACK_METADATA))

    assert meta.registration == [
        ("sigma", "2"),
        ("refine", "yes"),
        ("freq_cutoff", "0"),
        ("Bidirectional correction", "yes, 1 px"),
    ]


def test_bidi_correction_not_needed(tmp_path):
    metadata = _copy_metadata()
    metadata["zplanes2stack"]["input"]["needsBidiCorrection"] = False
    metadata["zplanes2stack"]["derived"]["bidiShiftPixels"] = 0

    meta = read_stack_metadata(_write_metadata(tmp_path, metadata))

    assert ("Bidirectional correction", "no") in meta.registration


def test_absent_field_shows_dash(tmp_path):
    # The pipeline leaves a field out (not null) when the raw header
    # didn't have it, e.g. from another ScanImage version.
    metadata = _copy_metadata()
    del metadata["SI"]["hStackManager"]["actualStackZStepSize"]
    del metadata["SI"]["hRoiManager"]["imagingFovUm"]
    del metadata["epoch"]

    meta = read_stack_metadata(_write_metadata(tmp_path, metadata))

    rows = dict(meta.acquisition)
    assert rows["Z-step"] == "—"
    assert rows["FOV"] == "—"
    assert rows["Acquired"] == "—"


def test_absent_group_shows_dash(tmp_path):
    metadata = _copy_metadata()
    del metadata["zplanes2stack"]

    meta = read_stack_metadata(_write_metadata(tmp_path, metadata))

    assert dict(meta.registration)["sigma"] == "—"
    assert dict(meta.acquisition)["Slices"] == "— of 6"


def test_log_average_factor_and_frames_per_slice(tmp_path):
    metadata = _copy_metadata()
    metadata["SI"]["hScan2D"]["logAverageFactor"] = 2

    meta = read_stack_metadata(_write_metadata(tmp_path, metadata))

    assert meta.log_average_factor == 2
    assert meta.frames_per_slice == 100


def test_log_average_factor_absent(tmp_path):
    metadata = _copy_metadata()
    del metadata["SI"]["hScan2D"]["logAverageFactor"]

    assert read_stack_metadata(_write_metadata(tmp_path, metadata)).log_average_factor is None


def test_invalid_json_raises(tmp_path):
    path = tmp_path / "green.json"
    path.write_text('{"SI": {')  # e.g. a half-copied file

    with pytest.raises(MetadataError):
        read_stack_metadata(path)


@pytest.mark.parametrize(
    "group, field, value",
    [
        # The pipeline writes MATLAB's empty value as [] and NaN as null.
        ("SI.hStackManager", "actualStackZStepSize", []),
        ("zplanes2stack.derived", "pixelSizeUm", [None, None]),
    ],
)
def test_unexpected_value_type_raises(tmp_path, group, field, value):
    metadata = _copy_metadata()
    target = metadata
    for key in group.split("."):
        target = target[key]
    target[field] = value

    with pytest.raises(MetadataError, match="unexpected value"):
        read_stack_metadata(_write_metadata(tmp_path, metadata))


def test_slice_table(tmp_path):
    path = tmp_path / "slices.csv"
    path.write_text(SLICES_CSV)

    table = read_slice_table(path)

    assert table.shift_x[:3] == (0, -0.5, -0.5)
    assert table.shift_y == (0, -0.25, -3.25, -3.5, -4)
    assert table.step_y[2] == -3
    assert table.frames_at_zero == (88, 89, 94, 84, 90)
    assert math.isnan(table.shift_x[3])  # "NaN" in the file


def test_slice_table_step_magnitude(tmp_path):
    path = tmp_path / "slices.csv"
    path.write_text(SLICES_CSV)

    table = read_slice_table(path)

    # hypot of (stepXPx, stepYPx): row 2 is (-0.5, -0.25), row 3 (0, -3)
    assert table.step[1] == pytest.approx(math.hypot(0.5, 0.25))
    assert table.step[2] == 3


def test_slice_table_missing_column_raises(tmp_path):
    path = tmp_path / "slices.csv"
    path.write_text("slice,zUm\n1,0\n")

    with pytest.raises(MetadataError, match="shiftXPx"):
        read_slice_table(path)


def test_slice_table_header_only_raises(tmp_path):
    # e.g. a run interrupted after writing the header.
    path = tmp_path / "slices.csv"
    path.write_text(SLICES_CSV.splitlines()[0] + "\n")

    with pytest.raises(MetadataError, match="no rows"):
        read_slice_table(path)


def test_slice_table_non_numeric_raises(tmp_path):
    path = tmp_path / "slices.csv"
    path.write_text(SLICES_CSV.replace("88", "oops"))

    with pytest.raises(MetadataError):
        read_slice_table(path)
