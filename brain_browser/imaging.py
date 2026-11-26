import functools
import io
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image

# Enough for every channel of a handful of recently viewed derivatives.
_OPEN_TIFF_LIMIT = 16


class UnsupportedStack(Exception):
    pass


@functools.lru_cache(maxsize=_OPEN_TIFF_LIMIT)
def _open_cached(
    path: Path, mtime_ns: int, size: int
) -> tuple[tifffile.TiffFile, threading.Lock]:
    # mtime_ns and size are only part of the cache key, so a regenerated
    # file is reopened instead of read using the old file's page
    # positions. A file dropped from the cache isn't closed explicitly;
    # it's closed when garbage-collected.
    return tifffile.TiffFile(path), threading.Lock()


def _open(path: Path) -> tuple[tifffile.TiffFile, threading.Lock]:
    """The TiffFile for `path`, held open by _open_cached's cache across
    requests, plus a lock to hold while using it. Keeping it open is
    what makes reads fast: each page's header only says where the next
    one is, so the first read of a stack walks every header (hundreds
    of small reads, slow on network storage), and an open TiffFile
    remembers where they all are. After that, one slice costs three
    reads. The lock is because Flask serves requests on several
    threads, and two requests for the same file can overlap (e.g. the
    next slice requested before the last one is read, or a contrast
    request alongside a slice request); a shared file handle's
    seek-then-read isn't thread-safe."""
    st = path.stat()
    return _open_cached(path, st.st_mtime_ns, st.st_size)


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
        tf, lock = _open(path)
        with lock:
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
        tf, lock = _open(path)
        with lock:
            return tf.pages[index].asarray()
    except IndexError:
        raise
    except Exception as e:
        raise UnsupportedStack(f"cannot read slice {index} of {path}: {e}") from e


def contrast_range(arr: np.ndarray, saturated: float = 0.35) -> tuple[float, float]:
    """The (low, high) raw-value range auto_contrast stretches to
    0-255: the saturated/2 and 100-saturated/2 percentiles (splitting
    the saturation across both tails), falling back to the image's
    actual min/max if the percentiles coincide (e.g. a few bright
    pixels too rare to survive the saturation cut against an otherwise
    flat background) rather than silently discarding those pixels.
    Factored out of auto_contrast so a caller can read what auto mode
    picked for one slice - e.g. to seed manual mode's starting values -
    without duplicating this logic."""
    low, high = np.percentile(arr, [saturated / 2, 100 - saturated / 2])
    if high <= low:
        low, high = arr.min(), arr.max()
    return float(low), float(high)


def _scale_to_uint8(arr: np.ndarray, low: float, high: float) -> np.ndarray:
    """Linearly maps low/high to 0/255 and clips anything outside that
    range - the step auto and manual contrast share once each has
    picked its own (low, high). A degenerate range (including a
    genuinely flat image, where low == high) returns all zeros rather
    than dividing by zero."""
    if high <= low:
        return np.zeros(arr.shape, dtype=np.uint8)
    scaled = (arr.astype(np.float64) - low) * (255.0 / (high - low))
    return np.clip(scaled, 0, 255).astype(np.uint8)


def auto_contrast(arr: np.ndarray, saturated: float = 0.35) -> np.ndarray:
    """Approximates FIJI's "Auto" contrast: recomputes contrast_range
    for this one array, then scales to 0-255."""
    low, high = contrast_range(arr, saturated)
    return _scale_to_uint8(arr, low, high)


def manual_contrast(arr: np.ndarray, low: float, high: float) -> np.ndarray:
    """Like auto_contrast, but with a caller-chosen (low, high) instead
    of one recomputed per call - the point being that every slice in a
    stack maps through the *same* range, so a genuinely dimmer slice
    still looks dimmer instead of every slice being stretched to fill
    0-255 on its own."""
    return _scale_to_uint8(arr, low, high)


def slice_png(path: Path, index: int, contrast: tuple[float, float] | None = None) -> bytes:
    """read_slice, then contrast it - auto_contrast by default, or
    manual_contrast with the given (low, high) - then PNG-encode via
    Pillow. Returns the encoded PNG bytes directly (not the pixel
    array), so a Flask route can send this straight back as a response
    body with no further encoding step."""
    arr = read_slice(path, index)
    contrasted = auto_contrast(arr) if contrast is None else manual_contrast(arr, *contrast)
    buf = io.BytesIO()
    Image.fromarray(contrasted, mode="L").save(buf, format="PNG")
    return buf.getvalue()
