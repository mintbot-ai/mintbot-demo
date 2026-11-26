import json

import pytest

from mintbot_demo.config import DEFAULTS, ConfigError, load, resolve_paths


def test_missing_file_is_the_defaults(tmp_path):
    assert load(tmp_path) == DEFAULTS


def test_file_overlays_the_defaults(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"min_free_mb": 5}))
    config = load(tmp_path)
    assert config["min_free_mb"] == 5
    assert config["blocked_tools"] == DEFAULTS["blocked_tools"]


@pytest.mark.parametrize("data", [
    {"restart_after_checks": 0},
    {"restart_after_checks": "3"},
    {"restart_after_checks": True},
    {"restart_after_checks": 9, "restore_after_checks": 4},
    {"min_free_mb": -1},
    {"blocked_tools": "invite_user"},
    {"pinned_paths": [""]},
    {"gateway_unit": None},
    {"gateway_unit": ""},
    {"health_url": 8642},
])
def test_bad_values_are_refused(tmp_path, data):
    (tmp_path / "config.json").write_text(json.dumps(data))
    with pytest.raises(ConfigError):
        load(tmp_path)


def test_broken_json_is_refused(tmp_path):
    (tmp_path / "config.json").write_text("{")
    with pytest.raises(ConfigError):
        load(tmp_path)


def test_the_health_probe_can_be_switched_off(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"health_url": ""}))
    assert load(tmp_path)["health_url"] == ""


def test_paths_fill_in_the_hermes_home(tmp_path):
    paths = resolve_paths({"pinned_paths": ["{hermes_home}/config.yaml"]}, tmp_path / "hermes")
    assert paths == [tmp_path / "hermes" / "config.yaml"]


@pytest.mark.parametrize("raw", ["relative/path", "/root/../etc", "/root", "/"])
def test_unsafe_paths_are_refused(raw):
    with pytest.raises(ConfigError):
        resolve_paths({"pinned_paths": [raw]}, "/root/.hermes")


def test_default_paths_are_safe_and_pin_no_rotating_secret():
    paths = resolve_paths(DEFAULTS, "/root/.hermes")
    assert len(paths) == len(DEFAULTS["pinned_paths"])
    assert not any(path.name == "auth.json" for path in paths)
