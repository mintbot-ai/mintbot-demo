import json

from mintbot_demo.config import DEFAULTS
from mintbot_demo.guard import Guard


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


def test_note_warns_that_visitors_share_one_server_as_root(tmp_path):
    note = Guard(tmp_path).before_llm()["context"]
    assert "root rights" in note and "read what the others did" in note
    assert "Switched off" not in note


def test_note_promises_no_reset(tmp_path):
    note = Guard(tmp_path).before_llm()["context"]
    assert "erased" not in note and "minutes" not in note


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


def test_note_is_the_same_bytes_every_turn_and_writes_nothing(tmp_path):
    guard = Guard(tmp_path)
    assert guard.before_llm(session_id="a") == guard.before_llm(session_id="b")
    assert list(tmp_path.iterdir()) == []


def test_hook_errors_fail_open(tmp_path, monkeypatch):
    guard = Guard(tmp_path)
    monkeypatch.setattr(guard, "config", lambda: {})  # no keys at all
    assert guard.before_llm() is None
    assert guard.before_tool(tool_name="terminal") is None
