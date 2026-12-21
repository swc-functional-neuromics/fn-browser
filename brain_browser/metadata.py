"""Reads the acquisition/registration metadata the z-stack pipeline
writes beside each stack: a JSON file per channel and one slice table
(<prefix>_data-slices.csv) per stack. Metadata only - never pixel data."""

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path

MISSING = "—"

# SliceTable field -> slice table column.
_SLICE_COLUMNS = {
    "shift_x": "shiftXPx",
    "shift_y": "shiftYPx",
    "step_x": "stepXPx",
    "step_y": "stepYPx",
    "frames_at_zero": "framesAtZeroShiftWithinSlice",
}


class MetadataError(Exception):
    pass


@dataclass(frozen=True)
class StackMetadata:
    """(label, display value) rows for the review page's two tables,
    plus the raw values the page acts on rather than just displays."""

    acquisition: list[tuple[str, str]]
    registration: list[tuple[str, str]]
    log_average_factor: float | None
    frames_per_slice: int | None


def _get(data: dict, dotted: str):
    """The value at a dotted path like "SI.hStackManager.numSlices", or
    None. The pipeline leaves a field out entirely (rather than writing
    null) when the raw ScanImage header didn't have it, and a whole
    group can be missing too, so every level is optional."""
    for key in dotted.split("."):
        if key not in data:
            return None
        data = data[key]
    return data


def _show(value, fmt: str = "{}") -> str:
    return MISSING if value is None else fmt.format(value)


def _yes_no(value) -> str:
    return MISSING if value is None else ("yes" if value else "no")


def _acquired(epoch) -> str:
    # [year, month, day, hour, minute, seconds] - seconds are fractional.
    match epoch:
        case [year, month, day, hour, minute, seconds]:
            return f"{year}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{int(seconds):02d}"
        case _:
            return MISSING


def _fov(corners) -> str:
    # Four [x, y] corners of the imaging field, in µm.
    try:
        xs, ys = zip(*corners)
        return f"{max(xs) - min(xs):g} × {max(ys) - min(ys):g} µm"
    except (TypeError, ValueError):
        return MISSING


def _pixel_size(size) -> str:
    match size:
        case [x, y]:
            return f"{x:.3f} × {y:.3f} µm"
        case _:
            return MISSING


def _bidi_correction(needed, shift) -> str:
    if needed is None:
        return MISSING
    return f"yes, {_show(shift)} px" if needed else "no"


def read_stack_metadata(path: Path) -> StackMetadata:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise MetadataError(f"cannot read {path.name}: {e}") from e

    try:
        return _stack_metadata(data)
    except (TypeError, ValueError) as e:
        # A field the pipeline wrote as [] (MATLAB's empty) or null (NaN)
        # where a number was expected - shown as a problem, not a crash.
        raise MetadataError(f"unexpected value in {path.name}: {e}") from e


def _stack_metadata(data: dict) -> StackMetadata:
    # Geometry comes from zplanes2stack.derived, which describes the
    # saved TIFF; the SI values describe the raw acquisition, which can
    # have more slices (stopped early) and a wider frame (edges cropped).
    acquisition = [
        ("Acquired", _acquired(_get(data, "epoch"))),
        (
            "Slices",
            f"{_show(_get(data, 'zplanes2stack.derived.slicesSaved'))} of "
            f"{_show(_get(data, 'SI.hStackManager.numSlices'))}",
        ),
        ("Z-step", _show(_get(data, "SI.hStackManager.actualStackZStepSize"), "{:g} µm")),
        ("Pixel size", _pixel_size(_get(data, "zplanes2stack.derived.pixelSizeUm"))),
        ("FOV", _fov(_get(data, "SI.hRoiManager.imagingFovUm"))),
        ("Zoom", _show(_get(data, "SI.hRoiManager.scanZoomFactor"), "{:g}")),
        ("Frame rate", _show(_get(data, "SI.hRoiManager.scanFrameRate"), "{:.1f} Hz")),
        ("Frames per slice", _show(_get(data, "SI.hStackManager.framesPerSlice"))),
        ("Bidirectional scan", _yes_no(_get(data, "SI.hScan2D.bidirectional"))),
    ]
    registration = [
        ("sigma", _show(_get(data, "zplanes2stack.input.sigma"), "{:g}")),
        ("refine", _yes_no(_get(data, "zplanes2stack.input.refine"))),
        ("freq_cutoff", _show(_get(data, "zplanes2stack.input.freq_cutoff"), "{:g}")),
        (
            "Bidirectional correction",
            _bidi_correction(
                _get(data, "zplanes2stack.input.needsBidiCorrection"),
                _get(data, "zplanes2stack.derived.bidiShiftPixels"),
            ),
        ),
    ]
    return StackMetadata(
        acquisition=acquisition,
        registration=registration,
        log_average_factor=_get(data, "SI.hScan2D.logAverageFactor"),
        frames_per_slice=_get(data, "SI.hStackManager.framesPerSlice"),
    )


@dataclass(frozen=True)
class SliceTable:
    """The slice table's columns, one value per slice, in slice order.
    Shifts are the pipeline's corrections in pixels (x = image columns,
    y = rows); a value it couldn't compute is NaN."""

    shift_x: tuple[float, ...]
    shift_y: tuple[float, ...]
    step_x: tuple[float, ...]
    step_y: tuple[float, ...]
    frames_at_zero: tuple[float, ...]

    @property
    def step(self) -> tuple[float, ...]:
        """How far each slice moved relative to the previous one,
        regardless of direction - what a jump in the drift looks like."""
        return tuple(math.hypot(x, y) for x, y in zip(self.step_x, self.step_y))


def read_slice_table(path: Path) -> SliceTable:
    try:
        with path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        # Also what catches a wrong header on a header-only file: with no
        # rows, no column is ever looked up to raise KeyError below.
        if not rows:
            raise MetadataError(f"{path.name} has no rows")
        # float() reads the file's "NaN" as nan directly.
        return SliceTable(
            **{
                field: tuple(float(row[column]) for row in rows)
                for field, column in _SLICE_COLUMNS.items()
            }
        )
    except KeyError as e:
        raise MetadataError(f"{path.name} has no {e.args[0]} column") from e
    except (OSError, ValueError, TypeError) as e:
        raise MetadataError(f"cannot read {path.name}: {e}") from e
