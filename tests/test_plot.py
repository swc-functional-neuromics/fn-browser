import math
import re

from brain_browser.metadata import SliceTable
from brain_browser.plot import registration_plot


def _table(n=5, **overrides):
    columns = {
        "shift_x": tuple(float(i) for i in range(n)),
        "shift_y": tuple(-float(i) for i in range(n)),
        "step_x": (0.0,) + (1.0,) * (n - 1),
        "step_y": (0.0,) * n,
        "frames_at_zero": (50.0,) * n,
    }
    columns.update(overrides)
    return SliceTable(**columns)


def _strip(svg: str, title: str) -> str:
    """The markup of one strip, from its title to the next strip's
    title (or the end), so a test can check what's inside it."""
    return svg.split(title, 1)[1].split('class="strip-title"', 1)[0]


def test_has_one_strip_per_measure():
    svg = registration_plot(_table(), frames_per_slice=100)

    assert svg.startswith("<svg")
    assert svg.count('class="strip-title"') == 3
    assert "drift from slice 1" in svg
    assert "step from previous slice" in svg
    assert "frames at zero shift" in svg


def test_drift_strip_draws_x_and_y():
    svg = registration_plot(_table(), frames_per_slice=100)

    drift = _strip(svg, "drift from slice 1")
    assert 'class="series-x"' in drift
    assert 'class="series-y"' in drift


def test_nan_breaks_the_line():
    # A NaN at slice 3 must leave a gap, not be drawn as 0 or joined
    # across - so the x series becomes two separate polylines.
    table = _table(shift_x=(0.0, 1.0, math.nan, 3.0, 4.0))

    svg = registration_plot(table, frames_per_slice=100)

    drift = _strip(svg, "drift from slice 1")
    assert drift.count('class="series-x"') == 2
    assert drift.count('class="series-y"') == 1


def test_frames_strip_scaled_to_frames_per_slice():
    svg = registration_plot(_table(), frames_per_slice=100)

    frames = _strip(svg, "frames at zero shift")
    assert ">100<" in frames  # the strip's top axis label


def test_frames_strip_without_frames_per_slice_uses_data_max():
    table = _table(frames_at_zero=(10.0, 20.0, 80.0, 30.0, 40.0))

    svg = registration_plot(table, frames_per_slice=None)

    frames = _strip(svg, "frames at zero shift")
    assert ">80<" in frames


def test_cursor_and_slice_geometry_for_review_js():
    # review.js maps slice index -> x as left + index * width / (n - 1),
    # and the reverse for clicks, from these attributes.
    svg = registration_plot(_table(n=5), frames_per_slice=100)

    assert 'class="slice-cursor"' in svg
    attrs = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', svg.split(">", 1)[0]))
    assert attrs["n-slices"] == "5"
    assert float(attrs["plot-width"]) > 0
    assert float(attrs["plot-left"]) > 0


def test_last_slice_sits_at_right_edge():
    # The x mapping review.js assumes: left + index * width / (n - 1).
    svg = registration_plot(_table(n=5), frames_per_slice=100)

    attrs = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', svg.split(">", 1)[0]))
    right_edge = float(attrs["plot-left"]) + float(attrs["plot-width"])
    drift = _strip(svg, "drift from slice 1")
    points = re.search(r'class="series-x" points="([^"]*)"', drift).group(1).split()
    assert float(points[-1].split(",")[0]) == right_edge


def test_drift_strip_has_zero_line():
    svg = registration_plot(_table(), frames_per_slice=100)

    assert 'class="zero-line"' in _strip(svg, "drift from slice 1")


def test_single_slice_does_not_crash():
    table = _table(n=1, step_x=(0.0,))

    svg = registration_plot(table, frames_per_slice=100)

    assert 'data-n-slices="1"' in svg


def test_all_nan_column_does_not_crash():
    table = _table(shift_x=(math.nan,) * 5, shift_y=(math.nan,) * 5)

    svg = registration_plot(table, frames_per_slice=100)

    drift = _strip(svg, "drift from slice 1")
    assert "series-x" not in drift
