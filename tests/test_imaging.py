import io
import os
import warnings

import numpy as np
import pytest
import tifffile
from PIL import Image

from brain_browser import imaging
from brain_browser.imaging import (
    StackInfo,
    UnsupportedStack,
    auto_contrast,
    contrast_range,
    manual_contrast,
    read_slice,
    slice_png,
    stack_info,
)


def test_stack_info_3d(experiment_root):
    green = experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/green.tiff"

    info = stack_info(green)

    assert info == StackInfo(n_slices=5, height=8, width=6, dtype="int16")


def test_stack_info_2d_is_one_slice(tmp_path):
    path = tmp_path / "flat.tiff"
    tifffile.imwrite(path, np.zeros((8, 6), dtype=np.int16))

    info = stack_info(path)

    assert info == StackInfo(n_slices=1, height=8, width=6, dtype="int16")


def test_stack_info_4d_unsupported(tmp_path):
    path = tmp_path / "weird.tiff"
    tifffile.imwrite(
        path, np.zeros((2, 3, 8, 6), dtype=np.int16), photometric="minisblack"
    )

    with pytest.raises(UnsupportedStack):
        stack_info(path)


def test_stack_info_garbage_unsupported(tmp_path):
    path = tmp_path / "garbage.tiff"
    path.write_bytes(b"not a tiff")

    with pytest.raises(UnsupportedStack):
        stack_info(path)


def test_stack_info_rgb_unsupported(tmp_path):
    # A single RGB image also has a 3-element shape (height, width,
    # samples) - must not be mistaken for a multi-slice grayscale
    # stack. height=1 makes n_pages (1) equal shape[0] (1), so this
    # can only be caught by checking axes, not by the (separate)
    # page-count-vs-shape truncation check.
    path = tmp_path / "rgb.tiff"
    tifffile.imwrite(
        path, np.zeros((1, 6, 3), dtype=np.uint8), photometric="rgb"
    )

    with pytest.raises(UnsupportedStack):
        stack_info(path)


def test_stack_info_truncated_header_unsupported(tmp_path):
    # Truncated so severely that tifffile can't locate all the pages
    # its own shape metadata claims - stack_info must not report the
    # stale, too-large slice count.
    path = tmp_path / "truncated.tiff"
    tifffile.imwrite(path, np.arange(5 * 8 * 6, dtype=np.int16).reshape(5, 8, 6))
    full = path.read_bytes()
    path.write_bytes(full[: int(len(full) * 0.6)])

    with pytest.raises(UnsupportedStack):
        stack_info(path)


def test_read_slice_returns_one_page(experiment_root):
    green = experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/green.tiff"
    source = np.arange(5 * 8 * 6, dtype=np.int16).reshape(5, 8, 6)

    page = read_slice(green, 2)

    assert page.shape == (8, 6)
    assert np.array_equal(page, source[2])

    with pytest.raises(IndexError):
        read_slice(green, 5)


def test_reads_share_one_open_file(tmp_path, monkeypatch):
    path = tmp_path / "stack.tiff"
    tifffile.imwrite(path, np.zeros((5, 8, 6), dtype=np.int16))
    opened = []
    real_tifffile = tifffile.TiffFile

    def counting_tifffile(*args, **kwargs):
        opened.append(args[0])
        return real_tifffile(*args, **kwargs)

    monkeypatch.setattr(imaging.tifffile, "TiffFile", counting_tifffile)

    stack_info(path)
    read_slice(path, 1)
    read_slice(path, 3)

    assert opened == [path]


def test_read_slice_sees_regenerated_file(tmp_path):
    # Same shape and dtype, so the same file size: only the
    # modification time tells the two versions apart.
    path = tmp_path / "stack.tiff"
    tifffile.imwrite(path, np.zeros((5, 8, 6), dtype=np.int16))
    read_slice(path, 0)
    mtime_ns = path.stat().st_mtime_ns

    tifffile.imwrite(path, np.ones((5, 8, 6), dtype=np.int16))
    os.utime(path, ns=(mtime_ns + 1_000_000_000, mtime_ns + 1_000_000_000))

    assert np.all(read_slice(path, 0) == 1)


def test_read_slice_truncated_pixel_data_unsupported(tmp_path):
    # Headers/IFDs intact (so stack_info's page-count check wouldn't
    # catch this), but the pixel data for the last page is cut off.
    path = tmp_path / "truncated.tiff"
    tifffile.imwrite(path, np.arange(5 * 8 * 6, dtype=np.int16).reshape(5, 8, 6))
    full = path.read_bytes()
    path.write_bytes(full[:-100])

    with pytest.raises(UnsupportedStack):
        read_slice(path, 4)


def test_auto_contrast_full_range():
    arr = np.arange(256, dtype=np.int16).reshape(16, 16)

    result = auto_contrast(arr, saturated=0)

    assert result.dtype == np.uint8
    assert result.min() == 0
    assert result.max() == 255


def test_auto_contrast_flat_image():
    arr = np.zeros((8, 8), dtype=np.int16)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = auto_contrast(arr)

    assert np.all(result == 0)


def test_auto_contrast_near_flat_falls_back_to_min_max():
    # A handful of bright pixels too rare to survive the default
    # saturation cut (0.35%) against an otherwise constant background
    # - the percentiles alone would coincide and discard them, as a
    # QC tool must not do with a real (if faint) signal.
    arr = np.full((512, 452), 100, dtype=np.int16)
    arr[0, :50] = 200  # 50 / 231424 pixels, well under 0.35%

    result = auto_contrast(arr)

    assert result[0, 0] > 250  # the bright pixels, clearly distinguished
    assert result[1, 0] == 0  # the constant background, unaffected


def test_auto_contrast_negative_int16():
    arr = np.linspace(-500, 500, 256, dtype=np.int16).reshape(16, 16)

    result = auto_contrast(arr, saturated=0)

    assert result.dtype == np.uint8
    assert result.min() == 0
    assert result.max() == 255


def test_slice_png_decodes(experiment_root):
    green = experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/green.tiff"

    data = slice_png(green, 0)

    img = Image.open(io.BytesIO(data))
    assert img.mode == "L"
    assert img.size == (6, 8)


def test_contrast_range_matches_auto_contrast():
    # auto_contrast's own output is the ground truth: scaling the array
    # by contrast_range's (low, high) must reproduce it exactly, since
    # that's the range auto_contrast is documented to use internally.
    # Default saturation, so the range is a percentile cut rather than
    # the array's plain min/max.
    arr = np.linspace(-500, 500, 256, dtype=np.int16).reshape(16, 16)

    low, high = contrast_range(arr)

    assert np.array_equal(manual_contrast(arr, low, high), auto_contrast(arr))


def test_manual_contrast_ignores_the_array_own_distribution():
    # auto_contrast on this array stretches it to fill 0-255 (its min
    # and max become the range); a (low, high) far wider than the
    # array's actual values must produce a visibly different,
    # non-stretched result if manual_contrast is really using the given
    # range rather than recomputing one from the array.
    arr = np.array([[0, 128, 255]], dtype=np.int16)

    result = manual_contrast(arr, low=0, high=2000)

    assert list(result[0]) == [0, 16, 32]


def test_manual_contrast_degenerate_range_is_black():
    arr = np.array([[0, 50, 100]], dtype=np.int16)

    result = manual_contrast(arr, low=50, high=50)

    assert np.all(result == 0)


def test_slice_png_uses_manual_contrast(experiment_root):
    green = experiment_root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack/green.tiff"

    data = slice_png(green, 0, contrast=(0, 10))

    decoded = np.array(Image.open(io.BytesIO(data)))
    assert np.array_equal(decoded, manual_contrast(read_slice(green, 0), 0, 10))
