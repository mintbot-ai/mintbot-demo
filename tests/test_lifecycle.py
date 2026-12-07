import importlib.util
import json
import shutil
import subprocess
import sys

import pytest

from mintbot_demo.config import DEFAULTS
from mintbot_demo.lifecycle import OWNER, PLUGIN, Lifecycle, main

GATEWAY = DEFAULTS["gateway_unit"]


class Runner:
    def __init__(self, returncode=0):
        self.calls = []
        self.returncode = returncode

    def __call__(self, args, check=True, timeout=None):
        self.calls.append(list(args))
        return subprocess.CompletedProcess(args, self.returncode)


@pytest.fixture
def life(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)
    hermes = tmp_path / "hermes"
    cli = hermes / "hermes-agent" / "venv" / "bin" / "hermes"
    cli.parent.mkdir(parents=True)
    cli.write_text("")
    systemd = tmp_path / "systemd"
    systemd.mkdir()
    env = {"AXP_PREFIX": str(tmp_path / "prefix"), "AXP_STATE_DIR": str(tmp_path / "state"),
           "AXP_HERMES_HOME": str(hermes), "AXP_HOST": "test", "AXP_ENABLED": "1"}
    runner = Runner()
    return Lifecycle(env=env, run=runner, systemd_dir=systemd, euid=0), runner, tmp_path


def test_install_lays_everything_down(life):
    lc, runner, tmp = life
    lc.install()
    assert (tmp / "prefix" / "lib" / "mintbot_demo" / "watchdog.py").exists()
    assert (tmp / "prefix" / "lib" / "plugin" / "plugin.yaml").exists()
    launcher = (tmp / "prefix" / "bin" / "mintbot-demo").read_text()
    assert "-P -m mintbot_demo" in launcher and str(tmp / "state") in launcher
    plugin = tmp / "hermes" / "plugins" / PLUGIN
    assert {p.name for p in plugin.iterdir()} == {
        "plugin.yaml", "__init__.py", "guard.py", "config.py", "demo.json", OWNER}
    assert json.loads((plugin / "demo.json").read_text()) == {"state_dir": str(tmp / "state")}
    assert json.loads((tmp / "state" / "config.json").read_text())["restart_after_checks"] == 3
    assert (tmp / "systemd" / "mintbot-demo-watch.service").read_text().rstrip().endswith("mintbot-demo watch")
    assert (tmp / "systemd" / "mintbot-demo-watch.timer").exists()
    assert (tmp / "state" / "pinned" / "index.json").exists()
    assert any(c[-2:] == [str(lc.hermes), "enable"] for c in runner.calls)
    assert ["systemctl", "enable", "--now", "mintbot-demo-watch.timer"] in runner.calls
    assert any(c[0] == "systemd-run" and c[-1] == "restart-gateway" for c in runner.calls)
    # Never the gateway itself from inside the hook.
    assert not any(GATEWAY in c for c in runner.calls)


def test_upgrade_keeps_the_operators_config(life):
    lc, _, tmp = life
    lc.install()
    (tmp / "state" / "config.json").write_text(json.dumps({"min_free_mb": 7}))
    lc.upgrade()
    assert json.loads((tmp / "state" / "config.json").read_text()) == {"min_free_mb": 7}


def test_upgrade_preserves_the_known_good_snapshot(life):
    lc, _, tmp = life
    settings = tmp / "hermes" / "config.yaml"
    settings.write_text("model: good\n")
    lc.install()
    settings.write_text("unverified change\n")
    lc.upgrade()
    assert (lc.state / "pinned" / "0-config.yaml").read_text() == "model: good\n"


def test_install_pins_the_working_settings(life):
    lc, _, tmp = life
    settings = tmp / "hermes" / "config.yaml"
    settings.write_text("model: good\n")
    lc.install()
    index = json.loads((tmp / "state" / "pinned" / "index.json").read_text())
    assert index["files"] == [{"path": str(settings), "stored": "0-config.yaml"}]
    assert (tmp / "state" / "pinned" / "0-config.yaml").read_text() == "model: good\n"


def test_a_deleted_plugin_is_put_back_from_the_installed_copy(life):
    lc, runner, tmp = life
    lc.install()
    assert lc.repair_plugin() is False
    plugin = tmp / "hermes" / "plugins" / PLUGIN
    shutil.rmtree(plugin)
    runner.calls.clear()
    # The watchdog runs from the prefix, long after the artifact is gone.
    installed = Lifecycle(env=lc.env, run=runner, systemd_dir=lc.systemd_dir, euid=0)
    installed.source = tmp / "prefix" / "lib"
    assert installed.repair_plugin() is True
    assert (plugin / OWNER).exists() and (plugin / "guard.py").exists()
    assert runner.calls[-1][-2:] == [str(lc.hermes), "enable"]


def test_install_refuses_an_unrelated_plugin(life):
    lc, _, tmp = life
    (tmp / "hermes" / "plugins" / PLUGIN).mkdir(parents=True)
    with pytest.raises(RuntimeError, match="unrelated"):
        lc.install()


def test_install_needs_root(life):
    lc, _, _ = life
    lc.euid = 1000
    with pytest.raises(RuntimeError, match="root"):
        lc.install()


def test_install_refuses_a_local_computer(life):
    lc, _, _ = life
    lc.env["MINTBOT_AGENT_HOME"] = "/srv/mintbot-local"
    with pytest.raises(RuntimeError, match="local computer"):
        lc.install()


def test_disabled_install_switches_nothing_on(life):
    lc, runner, _ = life
    lc.env["AXP_ENABLED"] = "0"
    lc.install()
    assert not any("enable" in c for c in runner.calls)


def test_plugin_selection_never_invokes_a_package_launcher(life):
    lc, runner, _ = life
    lc.enable()
    lc.disable()
    shutil.rmtree(lc.plugin_dir, ignore_errors=True)
    lc.repair_plugin()
    lc.uninstall()
    external = [c for c in runner.calls if c[0] not in ('systemctl', 'systemd-run')]
    assert [c[0] for c in external] == ['/opt/mintbot-agent/local-api/venv/bin/python3'] * 4
    assert [c[-1] for c in external] == ['enable', 'disable', 'enable', 'disable']


def test_uninstall_removes_and_purges(life):
    lc, runner, tmp = life
    lc.install()
    runner.calls.clear()
    lc.env["AXP_PURGE"] = "1"
    lc.uninstall()
    assert not (tmp / "hermes" / "plugins" / PLUGIN).exists()
    assert not (tmp / "systemd" / "mintbot-demo-watch.timer").exists()
    assert not (tmp / "state").exists()
    assert (tmp / "prefix").exists()  # the host removes its own prefix
    assert runner.calls[-1][0] == "systemd-run"
    assert runner.calls[-1][-3:] == ["systemctl", "restart", GATEWAY]


def test_health_names_what_is_missing(life):
    lc, _, _ = life
    lc.install()
    lc.health()
    lc.run = Runner(returncode=3)
    with pytest.raises(RuntimeError, match="timer"):
        lc.health()
    lc.run = Runner()
    shutil.rmtree(lc.state / "pinned")
    with pytest.raises(RuntimeError, match="no pinned settings"):
        lc.health()


def test_installed_plugin_registers_both_hooks(life):
    lc, _, tmp = life
    lc.install()
    plugin = tmp / "hermes" / "plugins" / PLUGIN
    spec = importlib.util.spec_from_file_location(
        "demo_plugin_under_test", plugin / "__init__.py", submodule_search_locations=[str(plugin)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    hooks = {}

    class Ctx:
        def register_hook(self, event, fn):
            hooks[event] = fn

    module.register(Ctx())
    assert set(hooks) == {"pre_tool_call", "pre_llm_call"}
    assert hooks["pre_tool_call"](tool_name="set_model", args={}) is None
    (tmp / "state" / "config.json").write_text(json.dumps({"blocked_tools": ["set_model"]}))
    assert hooks["pre_tool_call"](tool_name="set_model", args={})["action"] == "block"
    assert "[mintbot demo]" in hooks["pre_llm_call"](session_id="s")["context"]


def test_main_reports_errors_without_a_traceback(capsys, monkeypatch):
    monkeypatch.setattr("os.geteuid", lambda: 1000)
    assert main(["install"]) == 1
    assert "needs root" in capsys.readouterr().err
    assert main(["bogus"]) == 2

def test_upgrade_installs_package_owned_public_service(life):
    lc, runner, _ = life
    # Legacy installation: old watchdog unit and operator state, no renderer.
    lc.state.mkdir()
    (lc.state / 'config.json').write_text(json.dumps({'min_free_mb': 8}))
    (lc.systemd_dir / 'mintbot-demo-watch.service').touch()
    lc.upgrade()
    assert json.loads((lc.state / 'config.json').read_text()) == {'min_free_mb': 8}
    assert (lc.prefix / 'lib/mintbot_demo/pages.py').is_file()
    assert (lc.systemd_dir / 'mintbot-demo-pages.service').is_file()
    assert ['systemctl', 'restart', 'mintbot-demo-pages.service'] in runner.calls
    lc.disable()
    assert ['systemctl', 'disable', '--now', 'mintbot-demo-pages.service'] in runner.calls
    lc.uninstall()
    assert not (lc.systemd_dir / 'mintbot-demo-pages.service').exists()
