import json
from pathlib import Path

import numpy as np
import pytest
import tifffile

from brain_browser.app import create_app


@pytest.fixture
def experiment_root(tmp_path: Path) -> Path:
    root = tmp_path

    z_stack = root / "derivatives/sub-001_id-A/ses-01/funcimg/z-stack"
    z_stack.mkdir(parents=True)
    green = np.arange(5 * 8 * 6, dtype=np.int16).reshape(5, 8, 6)
    red = np.zeros((5, 8, 6), dtype=np.int16)
    tifffile.imwrite(z_stack / "green.tiff", green)
    tifffile.imwrite(z_stack / "red.tiff", red)
    # macOS writes these when copying onto a non-Apple filesystem (e.g. a
    # Ceph mount) — must never surface as a real channel.
    tifffile.imwrite(z_stack / "._green.tiff", green)
    (z_stack / "zplanes2tiff_2026-11-16_134532.log").write_text(
        "zplanes2tiff started 16-Nov-2026 13:45:32\n"
        "Toolbox commit: c094e58\n"
        "Input: /path/to/experiment-root/rawdata/file_00001.tif, chan 2\n"
        "Result: SUCCESS - saved red.tiff, green.tiff (00:05:30)\n"
    )
    # A subdirectory of z-stack/ itself, proving channels() doesn't
    # recurse — any file in here must never show up as a channel.
    nested = z_stack / "not-a-channel"
    nested.mkdir()
    tifffile.imwrite(nested / "x.tiff", green)

    # A directory that happens to be named like a TIFF — channels() must
    # only count files, not anything matching the suffix.
    (z_stack / "weird.tiff").mkdir()

    # A sibling of z-stack/ (not nested inside it) at the <name> level
    # list_derivatives walks directly — this is what exercises its
    # dot-name exclusion.
    funcimg = root / "derivatives/sub-001_id-A/ses-01/funcimg"
    dot_sibling = funcimg / ".ipynb_checkpoints"
    dot_sibling.mkdir()
    tifffile.imwrite(dot_sibling / "x.tiff", green)

    # A plain file sitting where a <name> folder would be — list_derivatives
    # must only count directories.
    (funcimg / "not-a-folder.txt").write_bytes(b"")

    # A dot-named <datatype> folder (one level up from the above) —
    # proves the dot-exclusion applies there too, not just at <name>.
    hidden_datatype = root / "derivatives/sub-001_id-A/ses-01/.hidden_datatype/x"
    hidden_datatype.mkdir(parents=True)

    (root / "derivatives/sub-001_id-A/.DS_Store").write_bytes(b"")

    (root / "derivatives/sub-002_id-B/ses-01/funcimg/z-stack").mkdir(
        parents=True
    )

    (root / "derivatives/misc").mkdir(parents=True)

    # A plain file where a <session> folder would be — unprocessed_sessions
    # must only count directories.
    (root / "rawdata/sub-004_id-D").mkdir(parents=True)
    (root / "rawdata/sub-004_id-D/ses-01").write_bytes(b"")

    rawdata_funcimg = root / "rawdata/sub-001_id-A/ses-01/funcimg"
    rawdata_funcimg.mkdir(parents=True)
    (rawdata_funcimg / "z-stack parameters.md").write_text(
        "**Stack parameters:**\n\n* Z-step: 2um"
    )
    (rawdata_funcimg / "._z-stack parameters.md").write_text("junk")
    # A non-.md file, and a nested .md one level down — rawdata_sidecars
    # must only count *.md files directly in the folder, not recurse.
    (rawdata_funcimg / "readme.txt").write_text("not a sidecar")
    nested_rawdata = rawdata_funcimg / "subdir"
    nested_rawdata.mkdir()
    (nested_rawdata / "nested.md").write_text("should not surface")

    (root / "rawdata/sub-003_id-C/ses-01/funcimg").mkdir(parents=True)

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
