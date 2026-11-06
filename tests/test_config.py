import json

import pytest

from mintbot_demo.config import DEFAULTS, ConfigError, load, resolve_paths


def test_missing_file_is_the_defaults(tmp_path):
    assert load(tmp_path) == DEFAULTS


def test_file_overlays_the_defaults(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"idle_minutes": 5}))
    config = load(tmp_path)
    assert config["idle_minutes"] == 5
    assert config["blocked_tools"] == DEFAULTS["blocked_tools"]


@pytest.mark.parametrize("data", [
    {"idle_minutes": 0},
    {"idle_minutes": "20"},
    {"idle_minutes": True},
    {"idle_minutes": 30, "max_minutes": 10},
    {"blocked_tools": "invite_user"},
    {"paths": [""]},
    {"gateway_unit": None},
])
def test_bad_values_are_refused(tmp_path, data):
    (tmp_path / "config.json").write_text(json.dumps(data))
    with pytest.raises(ConfigError):
        load(tmp_path)


def test_broken_json_is_refused(tmp_path):
    (tmp_path / "config.json").write_text("{")
    with pytest.raises(ConfigError):
        load(tmp_path)


def test_paths_fill_in_the_hermes_home(tmp_path):
    paths = resolve_paths({"paths": ["{hermes_home}/memories"]}, tmp_path / "hermes")
    assert paths == [tmp_path / "hermes" / "memories"]


@pytest.mark.parametrize("raw", ["relative/path", "/root/../etc", "/root", "/"])
def test_unsafe_paths_are_refused(raw):
    with pytest.raises(ConfigError):
        resolve_paths({"paths": [raw]}, "/root/.hermes")


def test_default_paths_are_safe():
    assert len(resolve_paths(DEFAULTS, "/root/.hermes")) == len(DEFAULTS["paths"])
