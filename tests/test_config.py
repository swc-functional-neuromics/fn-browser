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
