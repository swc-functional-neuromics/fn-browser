import json
from pathlib import Path

import numpy as np
import pytest
import tifffile

from brain_browser.app import create_app


# Shaped like the pipeline's real <channel>.json output (values from a
# real run), for the fixture's 5-slice stack. numSlices is 6 so a test
# can tell slicesSaved (what's in the TIFF) apart from it.
ZSTACK_METADATA = {
    "SI": {
        "VERSION_MAJOR": 2023,
        "VERSION_MINOR": 0,
        "hMotors": {"axesPosition": [6984.38, 6664.3, -48540.4]},
        "hRoiManager": {
            "imagingFovUm": [
                [-101.25, -101.25],
                [101.25, -101.25],
                [101.25, 101.25],
                [-101.25, 101.25],
            ],
            "linesPerFrame": 512,
            "pixelsPerLine": 512,
            "scanFrameRate": 30.0228,
            "scanZoomFactor": 1,
        },
        "hScan2D": {"bidirectional": True, "logAverageFactor": 1},
        "hStackManager": {
            "actualStackZStepSize": 2,
            "framesPerSlice": 100,
            "numSlices": 6,
            "stackEndPowerFraction": [],
            "stackStartPowerFraction": [],
        },
    },
    "epoch": [2026, 7, 2, 17, 42, 54.802],
    "zplanes2stack": {
        "input": {
            "chan": 2,
            "freq_cutoff": 0,
            "refine": True,
            "sigma": 2,
            "needsBidiCorrection": True,
        },
        "derived": {
            "slicesSaved": 5,
            "cropEdgePixels": 30,
            "pixelSizeUm": [0.3955078125, 0.3955078125],
            "bidiShiftPixels": 1,
            "channel": 2,
        },
    },
}

SLICES_CSV = (
    "slice,zUm,shiftXPx,shiftYPx,stepXPx,stepYPx,framesAtZeroShiftWithinSlice\n"
    "1,0,0,0,0,0,88\n"
    "2,2,-0.5,-0.25,-0.5,-0.25,89\n"
    "3,4,-0.5,-3.25,0,-3,94\n"
    "4,6,NaN,-3.5,NaN,-0.25,84\n"
    "5,8,-1,-4,-0.5,-0.5,90\n"
)


# The shared fixture's main stack, as the pipeline names its files.
STACK_DIR = "rawdata/sub-001_id-A/ses-001/anat"
STEM = "sub-001_ses-001_data-zstack"
PREFIX = "sub-001_ses-001"
LOG = f"{PREFIX}_software-zplanes2tiff_datetime-20261116T134532.log"
SLICES = f"{PREFIX}_data-slices.csv"
QC = f"{PREFIX}_data-qc.json"
REVIEW_URL = f"/e/exp/sub-001_id-A/ses-001/anat/{STEM}/"
# A stack whose only file is the log of a run that failed before writing
# anything else.
NEXT_REVIEW_URL = "/e/exp/sub-002_id-B/ses-001/anat/sub-002_ses-001_data-zstack/"


def channel_file(label: str, suffix: str = ".tiff", stem: str = STEM) -> str:
    return f"{stem}_channel-{label}{suffix}"


def write_experiments(tmp_path: Path, root: Path) -> Path:
    """A one-experiment config named "exp" pointing at `root`."""
    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps({"experiments": [{"name": "exp", "path": str(root)}]})
    )
    return config_path


@pytest.fixture
def experiment_root(tmp_path: Path) -> Path:
    root = tmp_path

    anat = root / STACK_DIR
    anat.mkdir(parents=True)
    green = np.arange(5 * 8 * 6, dtype=np.int16).reshape(5, 8, 6)
    red = np.zeros((5, 8, 6), dtype=np.int16)
    tifffile.imwrite(anat / channel_file("green"), green)
    tifffile.imwrite(anat / channel_file("red"), red)
    # macOS writes these when copying onto a non-Apple filesystem (e.g. a
    # Ceph mount) — must never surface as a real channel.
    tifffile.imwrite(anat / ("._" + channel_file("green")), green)
    (anat / channel_file("green", ".json")).write_text(json.dumps(ZSTACK_METADATA))
    red_metadata = json.loads(json.dumps(ZSTACK_METADATA))
    red_metadata["zplanes2stack"]["derived"]["channel"] = 1
    (anat / channel_file("red", ".json")).write_text(json.dumps(red_metadata))
    (anat / SLICES).write_text(SLICES_CSV)
    (anat / LOG).write_text(
        "zplanes2tiff started 16-Nov-2026 13:45:32\n"
        "Toolbox commit: c094e58\n"
        "Input: /path/to/experiment-root/rawdata/file_00001.tif, chan 2\n"
        "Result: SUCCESS - saved 2 channels (00:05:30)\n"
    )
    (anat / "z-stack parameters.md").write_text("**Stack parameters:**\n\n* Z-step: 2um")
    (anat / "._z-stack parameters.md").write_text("junk")
    # A non-.md file, and a nested .md one level down — sidecars must
    # only count *.md files directly in the folder, not recurse.
    (anat / "readme.txt").write_text("not a sidecar")
    (anat / "subdir").mkdir()
    (anat / "subdir/nested.md").write_text("should not surface")

    # The original acquisition files, in their own subfolder — never a
    # channel or a stack of their own, even when named like one.
    scanimage = anat / f"{PREFIX}_software-scanimage"
    scanimage.mkdir()
    tifffile.imwrite(scanimage / "file_00001.tif", green)
    tifffile.imwrite(scanimage / channel_file("blue"), green)

    # A directory named like a channel — channels() must only count files.
    (anat / channel_file("weird")).mkdir()

    # A dot-named <datatype> folder holding a stack-named file — proves the
    # dot-exclusion applies when walking rawdata/.
    hidden = root / "rawdata/sub-001_id-A/ses-001/.ipynb_checkpoints"
    hidden.mkdir()
    tifffile.imwrite(hidden / channel_file("green"), green)

    # A plain file where a <datatype> folder would be.
    (root / "rawdata/sub-001_id-A/ses-001/not-a-folder.txt").write_bytes(b"")
    (root / "rawdata/sub-001_id-A/.DS_Store").write_bytes(b"")

    sub_002 = root / "rawdata/sub-002_id-B/ses-001/anat"
    sub_002.mkdir(parents=True)
    (sub_002 / "sub-002_ses-001_software-zplanes2tiff_datetime-20261116T140000.log").write_text(
        "Toolbox commit: c094e58\nResult: ERROR could not read the acquisition\n"
    )

    # Acquired but not processed yet.
    (root / "rawdata/sub-003_id-C/ses-001/anat/sub-003_ses-001_software-scanimage").mkdir(
        parents=True
    )

    # A plain file where a <session> folder would be — only directories
    # count, so this subject has no data.
    (root / "rawdata/sub-004_id-D").mkdir(parents=True)
    (root / "rawdata/sub-004_id-D/ses-001").write_bytes(b"")

    (root / "rawdata/misc").mkdir()

    # The previous layout, which is no longer read.
    old = root / "derivatives/sub-005_id-E/ses-01/funcimg/z-stack"
    old.mkdir(parents=True)
    tifffile.imwrite(old / "green.tiff", green)

    return root


@pytest.fixture
def client(tmp_path, experiment_root):
    config_path = tmp_path / "experiments.json"
    config_path.write_text(
        json.dumps(
            {
                "experiments": [
                    {"name": "exp", "path": str(experiment_root)},
                    {"name": "gone", "path": str(tmp_path / "does-not-exist")},
                ]
            }
        )
    )
    app = create_app(config_path)
    app.config["TESTING"] = True
    return app.test_client()
