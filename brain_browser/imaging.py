import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image


class UnsupportedStack(Exception):
    pass


@dataclass(frozen=True)
class StackInfo:
    n_slices: int
    height: int
    width: int
    dtype: str


def stack_info(path: Path) -> StackInfo:
    """A stack's slice count and frame shape, read from its first
    series without loading any pixel data. A 2-D series is one slice; a
    3-D series is shape[0] slices - but only if that many pages are
    actually there (`len(series.pages)`); a stack metadata claims more
    slices than tifffile could locate is a truncated file, not a real
    stack. `series.axes` must end in "YX" - a trailing "S" (color
    samples per pixel, e.g. RGB) means the file is one multi-sample
    image, not a multi-slice stack, even though its shape also happens
    to have 3 elements. Anything else - 4-D, not really a TIFF -
    raises UnsupportedStack, so a caller can show "can't display" for
    one channel without the whole page failing."""
    try:
        with tifffile.TiffFile(path) as tf:
            series = tf.series[0]
            shape = series.shape
            dtype = str(series.dtype)
            axes = series.axes
            n_pages = len(series.pages)
    except Exception as e:
        raise UnsupportedStack(f"cannot read {path}: {e}") from e

    # A 2-D RGB image also has a 3-element shape (height, width,
    # samples-per-pixel) and would otherwise be misread as a 3-slice
    # stack below - axes ending in anything but "YX" means the last
    # element is color samples, not a slice count.
    if not axes.endswith("YX"):
        raise UnsupportedStack(f"unsupported axes {axes!r} for {path}")

    match shape:
        case (height, width):
            return StackInfo(n_slices=1, height=height, width=width, dtype=dtype)
        case (n_slices, height, width):
            if n_pages != n_slices:
                raise UnsupportedStack(
                    f"{path} claims {n_slices} slices but only {n_pages} "
                    f"are readable (truncated?)"
                )
            return StackInfo(
                n_slices=n_slices, height=height, width=width, dtype=dtype
            )
        case _:
            raise UnsupportedStack(f"unsupported shape {shape} for {path}")


def read_slice(path: Path, index: int) -> np.ndarray:
    """One page of the stack, read lazily - tifffile doesn't load the
    other pages. Raises IndexError for an out-of-range index (tifffile's
    own behavior, not caught/rewrapped here). A page whose header is
    intact but whose pixel data is truncated or otherwise corrupt
    raises some other tifffile error - stack_info's own page-count
    check doesn't catch this case, since the headers it looks at are
    still there - so that's turned into UnsupportedStack here instead."""
    try:
        return tifffile.imread(path, key=index)
    except IndexError:
        raise
    except Exception as e:
        raise UnsupportedStack(f"cannot read slice {index} of {path}: {e}") from e


def auto_contrast(arr: np.ndarray, saturated: float = 0.35) -> np.ndarray:
    """Approximates FIJI's "Auto" contrast: clip at the saturated/2 and
    100-saturated/2 percentiles (splitting the saturation across both
    tails), then scale linearly to 0-255. If the percentiles coincide
    (e.g. a few bright pixels too rare to survive the saturation cut
    against an otherwise flat background), fall back to the image's
    actual min/max rather than silently discarding those pixels. Only
    a genuinely flat image (min == max too) returns all zeros, which
    would otherwise divide by zero."""
    low, high = np.percentile(arr, [saturated / 2, 100 - saturated / 2])
    if high <= low:
        low, high = arr.min(), arr.max()
    if high <= low:
        return np.zeros(arr.shape, dtype=np.uint8)
    scaled = (arr.astype(np.float64) - low) * (255.0 / (high - low))
    return np.clip(scaled, 0, 255).astype(np.uint8)


def slice_png(path: Path, index: int) -> bytes:
    """read_slice, then auto_contrast, then PNG-encode via Pillow.
    Returns the encoded PNG bytes directly (not the pixel array), so a
    Flask route can send this straight back as a response body with no
    further encoding step."""
    contrasted = auto_contrast(read_slice(path, index))
    buf = io.BytesIO()
    Image.fromarray(contrasted, mode="L").save(buf, format="PNG")
    return buf.getvalue()
