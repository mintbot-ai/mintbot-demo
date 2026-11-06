import json

from mintbot_demo.config import DEFAULTS
from mintbot_demo.guard import ACTIVITY, FIRST_ACTIVITY, Guard


def test_blocked_tool_is_blocked_with_a_relayable_message(tmp_path):
    result = Guard(tmp_path).before_tool(tool_name="invite_user", args={})
    assert result["action"] == "block"
    assert "invite_user" in result["message"] and "https://mintbot.ai/" in result["message"]


def test_other_tools_pass(tmp_path):
    assert Guard(tmp_path).before_tool(tool_name="terminal", args={"command": "ls"}) is None


def test_config_change_applies_without_restart(tmp_path):
    guard = Guard(tmp_path)
    assert guard.before_tool(tool_name="terminal") is None
    (tmp_path / "config.json").write_text(json.dumps({"blocked_tools": ["terminal"]}))
    assert guard.before_tool(tool_name="terminal")["action"] == "block"


def test_broken_config_keeps_the_default_blocklist(tmp_path):
    (tmp_path / "config.json").write_text("not json")
    guard = Guard(tmp_path)
    for tool in DEFAULTS["blocked_tools"]:
        assert guard.before_tool(tool_name=tool)["action"] == "block"


def test_note_is_the_same_bytes_every_turn(tmp_path):
    clock = iter(range(1000, 2000, 7))
    guard = Guard(tmp_path, clock=lambda: next(clock))
    first, second = guard.before_llm(session_id="a"), guard.before_llm(session_id="b")
    assert first == second
    assert "20 minutes" in first["context"] and "120 minutes" in first["context"]


def test_turn_marks_activity_and_keeps_the_first_one(tmp_path):
    now = [1000.0]
    guard = Guard(tmp_path, clock=lambda: now[0])
    guard.before_llm()
    now[0] = 1600.0
    guard.before_llm()
    assert (tmp_path / FIRST_ACTIVITY).read_text().strip() == "1000"
    assert (tmp_path / ACTIVITY).stat().st_mtime == 1600.0


def test_hook_errors_fail_open(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    guard = Guard(blocker / "state")  # cannot be created
    assert guard.before_llm() is None
