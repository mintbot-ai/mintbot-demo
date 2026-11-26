import json
import subprocess

import pytest

from mintbot_demo.config import DEFAULTS
from mintbot_demo.watchdog import BROKEN_SUFFIX, CLEANUPS, Watchdog

UNIT = DEFAULTS["gateway_unit"]
RESTART = ["systemctl", "--no-block", "restart", UNIT]
START = ["systemctl", "--no-block", "start", UNIT]


class Machine:
    """A demo machine whose gateway, disk and plugin the test sets."""

    def __init__(self, tmp_path, **config):
        self.calls = []
        self.unit = "active"
        self.answering = True
        self.free = 50_000
        self.plugin_gone = False
        self.hermes = tmp_path / "hermes"
        self.hermes.mkdir()
        self.settings = self.hermes / "config.yaml"
        self.settings.write_text("model: good\n")
        self.state = tmp_path / "state"
        self.dog = Watchdog(self.state, self.hermes, {**DEFAULTS, **config}, run=self.run,
                            answers=lambda url: self.answering, free_mb=lambda: self.free,
                            repair_plugin=self.repair_plugin, clock=lambda: 1000.0)

    def run(self, args):
        args = list(args)
        self.calls.append(args)
        out = self.unit + "\n" if args[:2] == ["systemctl", "is-active"] else ""
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def repair_plugin(self):
        gone, self.plugin_gone = self.plugin_gone, False
        return gone


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path)


def test_a_working_agent_is_left_alone(machine):
    assert machine.dog.check() == {"gateway": "active", "well": True, "strikes": 0, "actions": []}
    assert machine.calls == [["systemctl", "is-active", UNIT]]


@pytest.mark.parametrize("state", ["inactive", "failed"])
def test_a_stopped_gateway_is_started_at_once(machine, state):
    machine.unit = state
    report = machine.dog.check()
    assert report["actions"] == [f"started {UNIT} (it was {state})"]
    # A visitor may have masked or disabled it, not just stopped it.
    assert machine.calls[1:] == [["systemctl", "unmask", UNIT], ["systemctl", "reset-failed", UNIT],
                                 ["systemctl", "enable", UNIT], START]


def test_a_gateway_on_its_way_up_is_not_started_again(machine):
    machine.unit = "activating"
    assert machine.dog.check()["actions"] == []


def test_a_silent_gateway_is_restarted_after_three_checks(machine):
    machine.answering = False
    assert [machine.dog.check()["actions"] for _ in range(2)] == [[], []]
    assert RESTART not in machine.calls
    assert machine.dog.check()["actions"] == [f"restarted {UNIT} (unwell for 3 checks)"]
    assert machine.calls.count(RESTART) == 1
    # ... and not on every check after that.
    assert machine.dog.check()["actions"] == []


def test_recovery_clears_the_strikes(machine):
    machine.answering = False
    machine.dog.check()
    machine.dog.check()
    machine.answering = True
    assert machine.dog.check()["strikes"] == 0
    machine.answering = False
    assert machine.dog.check()["strikes"] == 1


def test_broken_settings_are_put_back_when_restarts_do_not_help(machine):
    machine.dog.pin()
    machine.settings.write_text("model: [broken\n")
    machine.answering = False
    reports = [machine.dog.check() for _ in range(6)]
    assert reports[-1]["actions"] == [f"put back the pinned {machine.settings}",
                                      f"restarted {UNIT} (unwell for 6 checks)"]
    assert machine.settings.read_text() == "model: good\n"
    broken = machine.settings.with_name("config.yaml" + BROKEN_SUFFIX)
    assert broken.read_text() == "model: [broken\n"
    assert reports[-1]["strikes"] == 0  # the ladder starts over
    assert machine.calls.count(RESTART) == 2


def test_a_deleted_settings_file_is_put_back(machine):
    machine.dog.pin()
    machine.settings.unlink()
    assert machine.dog.restore_pinned() == [str(machine.settings)]
    assert machine.settings.read_text() == "model: good\n"


def test_unchanged_settings_are_not_touched(machine):
    machine.dog.pin()
    assert machine.dog.restore_pinned() == []
    assert not machine.settings.with_name("config.yaml" + BROKEN_SUFFIX).exists()


def test_nothing_is_restored_without_a_pin(machine):
    machine.settings.write_text("model: [broken\n")
    machine.answering = False
    for _ in range(6):
        report = machine.dog.check()
    assert report["actions"] == [f"restarted {UNIT} (unwell for 6 checks)"]
    assert machine.settings.read_text() == "model: [broken\n"


def test_pin_notes_a_file_that_does_not_exist(tmp_path):
    machine = Machine(tmp_path, pinned_paths=["{hermes_home}/config.yaml", "{hermes_home}/absent"])
    files = machine.dog.pin()["files"]
    assert [entry["stored"] for entry in files] == ["0-config.yaml", None]
    assert machine.dog.restore_pinned() == []


def test_a_new_pin_replaces_the_old_one(machine):
    machine.dog.pin()
    machine.settings.write_text("model: better\n")
    machine.dog.pin()
    machine.settings.write_text("model: [broken\n")
    machine.dog.restore_pinned()
    assert machine.settings.read_text() == "model: better\n"


def test_a_deleted_plugin_is_put_back_and_loaded(machine):
    machine.plugin_gone = True
    assert machine.dog.check()["actions"] == ["put the Hermes plugin back",
                                              f"restarted {UNIT} to load the plugin"]
    assert machine.dog.check()["actions"] == []


def test_a_plugin_that_cannot_be_put_back_does_not_stop_the_round(machine):
    def refuse():
        raise RuntimeError("refusing to replace an unrelated Hermes plugin")
    machine.dog.repair_plugin = refuse
    machine.unit = "failed"
    actions = machine.dog.check()["actions"]
    assert actions[0].startswith("could not put the Hermes plugin back: refusing")
    assert START in machine.calls


def test_a_nearly_full_disk_is_cleaned(machine):
    machine.free = 100
    actions = machine.dog.check()["actions"]
    assert actions == ["freed disk space (100 MB free before, 100 MB after)"]
    assert machine.calls[:len(CLEANUPS)] == [list(command) for command in CLEANUPS]


def test_cleanup_only_removes_caches_and_old_temporary_files():
    for command in CLEANUPS:
        assert command[0] in ("journalctl", "apt-get", "find")
    find = next(command for command in CLEANUPS if command[0] == "find")
    assert set(find[1:3]) == {"/tmp", "/var/tmp"} and "-mtime" in find and "-xdev" in find


def test_the_probe_can_be_switched_off(tmp_path):
    machine = Machine(tmp_path, health_url="")
    machine.answering = False
    assert machine.dog.check()["well"] is True


def test_a_damaged_state_file_starts_from_zero(machine):
    machine.state.mkdir()
    (machine.state / "watch.json").write_text("not json")
    machine.answering = False
    assert machine.dog.check()["strikes"] == 1


def test_status_reports_the_last_action(machine):
    machine.unit = "failed"
    machine.dog.check()
    machine.unit = "active"
    status = machine.dog.status()
    assert status["gateway"] == "active" and status["well"] is True
    assert status["last_actions"] == [f"started {UNIT} (it was failed)"]
    assert status["last_action_at"] == 1000.0 and status["free_mb"] == 50_000
    assert json.loads((machine.state / "watch.json").read_text())["strikes"] == 1
