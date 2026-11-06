import json
import os

import pytest

from mintbot_demo.config import DEFAULTS
from mintbot_demo.guard import ACTIVITY, FIRST_ACTIVITY
from mintbot_demo.reset import Machine, ResetError

UNIT = DEFAULTS["gateway_unit"]


@pytest.fixture
def box(tmp_path):
    hermes = tmp_path / "root" / "hermes"
    (hermes / "memories").mkdir(parents=True)
    (hermes / "memories" / "MEMORY.md").write_text("golden memory")
    (hermes / "state.db").write_text("golden db")
    calls = []
    now = [10_000.0]
    config = {**DEFAULTS, "paths": [
        "{hermes_home}/memories", "{hermes_home}/state.db", "{hermes_home}/state.db-wal",
        str(tmp_path / "root" / "projects")]}
    machine = Machine(tmp_path / "state", hermes, config,
                      systemctl=lambda *a: calls.append(a), clock=lambda: now[0])
    return machine, hermes, tmp_path, calls, now


def test_reset_without_snapshot_refuses(box):
    machine, *_ = box
    with pytest.raises(ResetError):
        machine.reset()


def test_reset_puts_everything_back(box):
    machine, hermes, tmp, calls, _ = box
    index = machine.snapshot()
    assert index["paths"][str(hermes / "state.db-wal")] == "absent"
    assert calls == [("stop", UNIT), ("start", UNIT)]
    # A visitor at work.
    (hermes / "memories" / "MEMORY.md").write_text("visitor memory")
    (hermes / "memories" / "extra.md").write_text("new")
    (hermes / "state.db").write_text("visitor db")
    (hermes / "state.db-wal").write_text("wal")
    (tmp / "root" / "projects" / "evil").mkdir(parents=True)
    calls.clear()
    machine.reset()
    assert (hermes / "memories" / "MEMORY.md").read_text() == "golden memory"
    assert not (hermes / "memories" / "extra.md").exists()
    assert (hermes / "state.db").read_text() == "golden db"
    assert not (hermes / "state.db-wal").exists()
    assert not (tmp / "root" / "projects").exists()
    assert calls == [("stop", UNIT), ("start", UNIT)]


def test_reset_keeps_modes_and_symlinks(box):
    machine, hermes, *_ = box
    os.chmod(hermes / "state.db", 0o640)
    (hermes / "memories" / "link").symlink_to("MEMORY.md")
    machine.snapshot()
    (hermes / "memories" / "link").unlink()
    os.chmod(hermes / "state.db", 0o666)
    machine.reset()
    assert (hermes / "state.db").stat().st_mode & 0o777 == 0o640
    assert os.readlink(hermes / "memories" / "link") == "MEMORY.md"


def test_gateway_starts_again_when_the_copy_fails(box, monkeypatch):
    machine, _, _, calls, _ = box
    machine.snapshot()
    calls.clear()
    import mintbot_demo.reset as reset

    def broken(*_):
        raise OSError("disk full")
    monkeypatch.setattr(reset, "_copy", broken)
    with pytest.raises(OSError):
        machine.reset()
    assert calls[-1] == ("start", UNIT)


def test_second_reset_at_once_is_refused(box):
    machine, *_ = box
    machine.snapshot()
    with machine.locked():
        with pytest.raises(ResetError, match="another"):
            machine.reset()


def _visit(machine, at, first=None):
    machine.state_dir.mkdir(parents=True, exist_ok=True)
    (machine.state_dir / FIRST_ACTIVITY).write_text(f"{first if first is not None else at}\n")
    (machine.state_dir / ACTIVITY).touch()
    os.utime(machine.state_dir / ACTIVITY, (at, at))


def test_not_due_without_a_visitor(box):
    machine, *_ = box
    assert machine.due() is None
    assert machine.reset_if_due() is None


def test_due_after_idle(box):
    machine, _, _, _, now = box
    _visit(machine, now[0] - 19 * 60)
    assert machine.due() is None
    _visit(machine, now[0] - 20 * 60)
    assert machine.due() == "idle"


def test_due_after_max_even_while_active(box):
    machine, _, _, _, now = box
    _visit(machine, now[0] - 60, first=now[0] - 120 * 60)
    assert machine.due() == "max"


def test_reset_if_due_clears_the_markers(box):
    machine, _, _, _, now = box
    machine.snapshot()
    _visit(machine, now[0] - 3600)
    assert machine.reset_if_due()["reason"] == "idle"
    assert machine.due() is None
    status = machine.status()
    assert status["last_reset"] == int(now[0]) and status["snapshot"]["matches_config"] is True


def test_snapshot_clears_the_operators_own_activity(box):
    machine, _, _, _, now = box
    _visit(machine, now[0] - 3600)
    machine.snapshot()
    assert machine.due() is None


def test_status_notices_a_config_that_moved_on(box):
    machine, *_ = box
    machine.snapshot()
    machine.config = {**machine.config, "paths": machine.config["paths"][:1]}
    assert machine.status()["snapshot"]["matches_config"] is False


def test_snapshot_index_is_on_disk(box):
    machine, *_ = box
    machine.snapshot()
    index = json.loads((machine.golden / "index.json").read_text())
    assert set(index["paths"].values()) == {"present", "absent"}
