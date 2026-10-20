import json
from pathlib import Path

import pytest

from brain_browser.config import Experiment, load_config


def write_config(tmp_path: Path, data: dict) -> Path:
    config_path = tmp_path / "experiments.json"
    config_path.write_text(json.dumps(data))
    return config_path


def test_load_config_reads_names_and_paths(tmp_path, experiment_root):
    config_path = write_config(
        tmp_path,
        {"experiments": [{"name": "example-experiment", "path": str(experiment_root)}]},
    )

    experiments = load_config(config_path)

    assert experiments == [Experiment("example-experiment", experiment_root)]


def test_name_defaults_to_folder_name(tmp_path, experiment_root):
    config_path = write_config(
        tmp_path, {"experiments": [{"path": str(experiment_root)}]}
    )

    experiments = load_config(config_path)

    assert experiments[0].name == experiment_root.name


def test_relative_path_resolved_against_config_dir(tmp_path):
    (tmp_path / "exp-a").mkdir()
    config_path = write_config(
        tmp_path, {"experiments": [{"name": "exp-a", "path": "exp-a"}]}
    )

    experiments = load_config(config_path)

    assert experiments[0].path == tmp_path / "exp-a"
    assert experiments[0].path.is_absolute()
    assert experiments[0].available is True


def test_relative_path_resolved_even_when_config_path_itself_relative(
    tmp_path, monkeypatch
):
    (tmp_path / "exp-a").mkdir()
    write_config(tmp_path, {"experiments": [{"name": "exp-a", "path": "exp-a"}]})
    monkeypatch.chdir(tmp_path)

    experiments = load_config(Path("experiments.json"))

    assert experiments[0].path == tmp_path / "exp-a"


def test_relative_path_can_point_outside_config_dir(tmp_path):
    (tmp_path / "config-dir").mkdir()
    (tmp_path / "elsewhere").mkdir()
    config_path = write_config(
        tmp_path / "config-dir",
        {"experiments": [{"name": "elsewhere", "path": "../elsewhere"}]},
    )

    experiments = load_config(config_path)

    assert experiments[0].path == tmp_path / "elsewhere"


def test_duplicate_names_rejected(tmp_path, experiment_root):
    config_path = write_config(
        tmp_path,
        {
            "experiments": [
                {"name": "example-experiment", "path": str(experiment_root)},
                {"name": "example-experiment", "path": str(experiment_root)},
            ]
        },
    )

    with pytest.raises(ValueError):
        load_config(config_path)


def test_missing_root_is_unavailable_not_error(tmp_path):
    missing = tmp_path / "does-not-exist"
    config_path = write_config(
        tmp_path, {"experiments": [{"name": "gone", "path": str(missing)}]}
    )

    experiments = load_config(config_path)

    assert experiments[0].available is False


def test_unsafe_explicit_name_rejected(tmp_path, experiment_root):
    config_path = write_config(
        tmp_path,
        {"experiments": [{"name": "my experiment", "path": str(experiment_root)}]},
    )

    with pytest.raises(ValueError):
        load_config(config_path)


def test_unsafe_default_name_rejected(tmp_path):
    unsafe_root = tmp_path / "my experiment"
    unsafe_root.mkdir()
    config_path = write_config(
        tmp_path, {"experiments": [{"path": str(unsafe_root)}]}
    )

    with pytest.raises(ValueError):
        load_config(config_path)


def test_dot_and_dotdot_explicit_names_rejected(tmp_path, experiment_root):
    for bad_name in [".", ".."]:
        config_path = write_config(
            tmp_path,
            {"experiments": [{"name": bad_name, "path": str(experiment_root)}]},
        )

        with pytest.raises(ValueError):
            load_config(config_path)


def test_dotdot_path_segment_is_normalized_before_naming(tmp_path):
    (tmp_path / "exp-a").mkdir()
    dotdot_path = tmp_path / "exp-a" / ".."
    config_path = write_config(
        tmp_path, {"experiments": [{"path": str(dotdot_path)}]}
    )

    experiments = load_config(config_path)

    assert experiments[0].path == tmp_path
    assert experiments[0].name == tmp_path.name


def test_relative_and_absolute_symlink_get_same_name(tmp_path):
    (tmp_path / "real-exp").mkdir()
    link = tmp_path / "link-exp"
    link.symlink_to(tmp_path / "real-exp")

    absolute_config = write_config(
        tmp_path, {"experiments": [{"path": str(link)}]}
    )
    absolute_name = load_config(absolute_config)[0].name

    (tmp_path / "config-dir").mkdir()
    relative_config = write_config(
        tmp_path / "config-dir",
        {"experiments": [{"path": "../link-exp"}]},
    )
    relative_name = load_config(relative_config)[0].name

    assert absolute_name == relative_name == "link-exp"


def test_config_read_as_utf8_regardless_of_default_encoding(tmp_path, monkeypatch):
    import io

    monkeypatch.setattr(
        io, "text_encoding", lambda encoding, stacklevel=2: encoding or "ascii"
    )
    unicode_path = tmp_path / "café"
    config_path = tmp_path / "experiments.json"
    config_path.write_bytes(
        json.dumps(
            {"experiments": [{"name": "cafe", "path": str(unicode_path)}]},
            ensure_ascii=False,
        ).encode("utf-8")
    )

    experiments = load_config(config_path)

    assert experiments[0].path == unicode_path
