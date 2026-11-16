"""The review page's registration plot: one SVG, drawn server-side from
a derivative's slices.csv, for judging whether registration was sound.

Three strips are stacked vertically, sharing one x-axis (slice number,
first to last):

1. Drift: two lines, the x and y shift applied to each slice to line it
   up with slice 1. Slow creep is normal; a sudden jump means a slice
   was registered to the wrong thing.
2. Step: one bar per slice, how far it moved relative to the previous
   slice. The same jumps as in the drift strip, but as spikes that are
   easier to spot.
3. Frames at zero shift: one line, how many of a slice's frames the
   within-slice registration left unshifted. A weak hint of blur: a
   high count is normal for a still sample but is also what a failed
   registration looks like.

A vertical cursor marks the slice the viewer is on; review.js moves it
and turns clicks on the plot into slice changes.

All coordinates are in the SVG's own viewBox units; the browser scales
the whole plot to fit the page."""

import math
from dataclasses import dataclass

from brain_browser.metadata import SliceTable

_WIDTH = 700
_LEFT = 46  # room for the y-axis labels
_RIGHT = 8
_STRIP_HEIGHT = 60
_GAP = 24  # room for each strip's title above it
_PLOT_WIDTH = _WIDTH - _LEFT - _RIGHT


def _x_step(n: int) -> float:
    """Distance between neighbouring slices. max(..., 1): a single slice
    sits at the left edge rather than dividing by zero."""
    return _PLOT_WIDTH / max(n - 1, 1)


def _x(i: int, n: int) -> float:
    """Where slice index i (0-based) of n sits along the x-axis."""
    return _LEFT + i * _x_step(n)


def _finite(values) -> list[float]:
    """values without NaN/inf - for working out a strip's value range,
    which a NaN would otherwise poison (min/max of anything with a NaN
    in it is unreliable)."""
    return [v for v in values if math.isfinite(v)]


def _segments(values) -> list[list[tuple[int, float]]]:
    """A line series split into the pieces to draw, as lists of
    (slice index, value). An SVG polyline can't skip a point, so a NaN
    (a slice the pipeline couldn't measure) ends one polyline and the
    next measured slice starts another. The gap shows where data is
    missing, rather than being drawn as 0 or joined straight across."""
    runs, run = [], []
    for i, v in enumerate(values):
        if math.isfinite(v):
            run.append((i, v))
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    return runs


@dataclass(frozen=True)
class _Strip:
    """One horizontal band of the plot: where its top edge sits, and the
    value range its height spans (lo at the bottom edge, hi at the top).
    Knows how to turn a value into a y position, and draws the parts
    every strip has in common: frame, title, axis labels, line series."""

    top: int
    lo: float
    hi: float

    def __post_init__(self):
        # A flat series (e.g. all zeros) still gets a usable range.
        if self.hi <= self.lo:
            object.__setattr__(self, "hi", self.lo + 1)

    def y(self, value: float) -> float:
        """Where value sits vertically. SVG's y grows downwards, so a
        higher value is a smaller y."""
        return self.top + _STRIP_HEIGHT - (value - self.lo) / (self.hi - self.lo) * _STRIP_HEIGHT

    def frame(self, title: str) -> str:
        """The strip's title, border and y-axis labels."""
        labels = "".join(
            f'<text class="axis-label" x="{_LEFT - 4}" y="{self.y(v) + 4:.1f}">{v:g}</text>'
            for v in (self.lo, self.hi)
        )
        return (
            f'<text class="strip-title" x="{_LEFT}" y="{self.top - 6}">{title}</text>'
            f'<rect class="strip-frame" x="{_LEFT}" y="{self.top}" '
            f'width="{_PLOT_WIDTH}" height="{_STRIP_HEIGHT}"/>'
            + labels
        )

    def line(self, values, css_class: str) -> str:
        """One line series (one value per slice), drawn as polylines -
        more than one if NaNs break it (see _segments). css_class sets
        its colour in style.css."""
        n = len(values)
        return "".join(
            f'<polyline class="{css_class}" points="'
            + " ".join(f"{_x(i, n):.1f},{self.y(v):.1f}" for i, v in run)
            + '"/>'
            for run in _segments(values)
        )


def _drift_strip(table: SliceTable, top: int) -> str:
    """Two lines, x shift and y shift (px) against slice. The range is
    rounded out to whole pixels; a dashed line marks zero when the drift
    crosses it, since the sign matters (the shift is the correction, so
    it's opposite in sign to the sample's movement)."""
    drift = _finite(table.shift_x + table.shift_y) or [0.0]
    strip = _Strip(top=top, lo=math.floor(min(drift)), hi=math.ceil(max(drift)))
    zero_line = ""
    if min(drift) < 0 < max(drift):
        zero_line = (
            f'<line class="zero-line" x1="{_LEFT}" x2="{_LEFT + _PLOT_WIDTH}" '
            f'y1="{strip.y(0):.1f}" y2="{strip.y(0):.1f}"/>'
        )
    return (
        strip.frame(
            'drift from slice 1 (px): <tspan class="legend-x">x</tspan>, '
            '<tspan class="legend-y">y</tspan>'
        )
        + zero_line
        + strip.line(table.shift_x, "series-x")
        + strip.line(table.shift_y, "series-y")
    )


def _step_strip(table: SliceTable, top: int) -> str:
    """One bar per slice: how far it moved relative to the previous one
    (px), ignoring direction. Bars rather than a line, because each
    step is a separate event, not a continuation of the one before;
    a zero step (slice 1, or no movement) draws no bar at all."""
    steps = table.step
    n = len(steps)
    strip = _Strip(top=top, lo=0, hi=math.ceil(max(_finite(steps) or [1.0])))
    bar_width = max(_x_step(n) * 0.8, 1)
    bars = "".join(
        f'<rect class="series-step" x="{_x(i, n) - bar_width / 2:.1f}" y="{strip.y(v):.1f}" '
        f'width="{bar_width:.1f}" height="{strip.y(0) - strip.y(v):.1f}"/>'
        for i, v in enumerate(steps)
        if math.isfinite(v) and v > 0
    )
    return strip.frame("step from previous slice (px)") + bars


def _frames_strip(table: SliceTable, top: int, frames_per_slice: int | None) -> str:
    """One line: how many of each slice's frames the within-slice
    registration left unshifted. Only meaningful compared with
    neighbouring slices - see the module docstring."""
    # Scaled to the frames saved per slice, so the strip's top means
    # "every frame left unshifted"; the data's own max if that's unknown.
    hi = frames_per_slice or max(_finite(table.frames_at_zero) or [1.0])
    strip = _Strip(top=top, lo=0, hi=hi)
    return strip.frame("frames at zero shift within slice") + strip.line(
        table.frames_at_zero, "series-frames"
    )


def registration_plot(table: SliceTable, frames_per_slice: int | None) -> str:
    """The whole plot as one <svg> element, ready to drop into the page.
    frames_per_slice comes from the derivative's JSON, if it has one."""
    n = len(table.shift_x)
    drift_top, step_top, frames_top = (_GAP + i * (_STRIP_HEIGHT + _GAP) for i in range(3))
    bottom = frames_top + _STRIP_HEIGHT

    # Moved by review.js to follow the slider; starts at slice 1.
    cursor = f'<line class="slice-cursor" x1="{_LEFT}" x2="{_LEFT}" y1="{_GAP}" y2="{bottom}"/>'
    x_labels = (
        f'<text class="axis-label first-slice" x="{_LEFT}" y="{bottom + 14}">1</text>'
        f'<text class="axis-label" x="{_LEFT + _PLOT_WIDTH}" y="{bottom + 14}">{n}</text>'
    )

    # data-* attributes give review.js the slice <-> x mapping, in the
    # SVG's own viewBox units, for moving the cursor and handling clicks.
    return (
        f'<svg class="registration-plot" viewBox="0 0 {_WIDTH} {bottom + 20}" '
        f'data-n-slices="{n}" data-plot-left="{_LEFT}" data-plot-width="{_PLOT_WIDTH}">'
        + _drift_strip(table, drift_top)
        + _step_strip(table, step_top)
        + _frames_strip(table, frames_top, frames_per_slice)
        + cursor
        + x_labels
        + "</svg>"
    )
