import json

from mintbot_demo.config import DEFAULTS
from mintbot_demo.guard import ACTIVITY, FIRST_ACTIVITY, Guard


def test_nothing_is_blocked_by_default(tmp_path):
    guard = Guard(tmp_path)
    for tool in ("terminal", "invite_user", "install_extension", "uninstall_extension",
                 "set_model", "cronjob", "send_feedback"):
        assert guard.before_tool(tool_name=tool, args={}) is None


def test_operator_blocked_tool_gets_a_relayable_message(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"blocked_tools": ["invite_user"]}))
    result = Guard(tmp_path).before_tool(tool_name="invite_user", args={})
    assert result["action"] == "block"
    assert "invite_user" in result["message"] and "https://mintbot.ai/" in result["message"]
    assert "invite_user" in Guard(tmp_path).before_llm()["context"]


def test_note_warns_that_visitors_share_one_agent(tmp_path):
    note = Guard(tmp_path).before_llm()["context"]
    assert "see each other's chats" in note and "switched off" not in note


def test_config_change_applies_without_restart(tmp_path):
    guard = Guard(tmp_path)
    assert guard.before_tool(tool_name="terminal") is None
    (tmp_path / "config.json").write_text(json.dumps({"blocked_tools": ["terminal"]}))
    assert guard.before_tool(tool_name="terminal")["action"] == "block"


def test_broken_config_falls_back_to_the_defaults(tmp_path):
    (tmp_path / "config.json").write_text("not json")
    guard = Guard(tmp_path)
    assert guard.config() == DEFAULTS
    assert guard.before_tool(tool_name="terminal") is None
    assert "[mintbot demo]" in guard.before_llm()["context"]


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
