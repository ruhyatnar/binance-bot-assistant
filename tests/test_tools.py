"""Tests for workspace-scoped tools, path safety, secret guards, and surgical edits."""

from __future__ import annotations

from pathlib import Path

import pytest

from binance_bot_assistant.tools import make_workspace_tools, resolve_safe_path


def _tool_by_name(toolset: list, name: str):
    for t in toolset:
        if t.name == name:
            return t
    raise KeyError(name)


def test_resolve_safe_path_blocks_sibling_prefix_bypass(tmp_path: Path) -> None:
    repo = tmp_path / "binance-bot.py"
    evil = tmp_path / "binance-bot.py-evil"
    repo.mkdir()
    evil.mkdir()
    secret = evil / "secret.txt"
    secret.write_text("top-secret", encoding="utf-8")

    with pytest.raises(ValueError, match="escapes repository root"):
        resolve_safe_path("../binance-bot.py-evil/secret.txt", str(repo))


def test_sensitive_files_blocked_for_read_and_write(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("BINANCE_API_SECRET=real\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("BINANCE_API_SECRET=placeholder\n", encoding="utf-8")
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "ed25519.pem").write_text("PRIVATE KEY", encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "config.yaml").write_text("armed: false\n", encoding="utf-8")
    (tmp_path / "config" / "config.example.yaml").write_text("armed: false\n", encoding="utf-8")

    tools = make_workspace_tools(str(tmp_path))["write"]
    read_file = _tool_by_name(tools, "read_file")
    write_file = _tool_by_name(tools, "write_file")
    edit_file = _tool_by_name(tools, "edit_file")

    assert "Blocked" in read_file.invoke({"path": ".env"})
    assert "Blocked" in read_file.invoke({"path": "keys/ed25519.pem"})
    assert "placeholder" in read_file.invoke({"path": ".env.example"})

    assert "Blocked" in write_file.invoke({"path": ".env", "content": "x"})
    assert "Blocked" in write_file.invoke({"path": "config/config.yaml", "content": "x"})
    assert "Blocked" in write_file.invoke({"path": "data/bot_audit.db", "content": "x"})
    assert "Blocked" in edit_file.invoke(
        {"path": "config/config.yaml", "old_text": "false", "new_text": "true"}
    )


def test_edit_file_surgical_replacement_and_ambiguity_guard(tmp_path: Path) -> None:
    target = tmp_path / "strategy.py"
    target.write_text("alpha = 1\nbeta = 2\nalpha = 1\n", encoding="utf-8")

    tools = make_workspace_tools(str(tmp_path))["write"]
    edit_file = _tool_by_name(tools, "edit_file")

    ambiguous = edit_file.invoke(
        {"path": "strategy.py", "old_text": "alpha = 1", "new_text": "alpha = 9"}
    )
    assert "matched 2 times" in ambiguous

    missing = edit_file.invoke(
        {"path": "strategy.py", "old_text": "gamma = 3", "new_text": "gamma = 4"}
    )
    assert "not found" in missing

    ok = edit_file.invoke({"path": "strategy.py", "old_text": "beta = 2", "new_text": "beta = 20"})
    assert "Successfully updated" in ok
    assert "beta = 20" in target.read_text(encoding="utf-8")


def test_search_code_handles_hyphen_pattern_and_ignores_secrets(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("FLAG = '--skip-rest'\n", encoding="utf-8")
    (tmp_path / ".env").write_text("FLAG = '--skip-rest'\n", encoding="utf-8")

    tools = make_workspace_tools(str(tmp_path))["read"]
    search_code = _tool_by_name(tools, "search_code")

    result = search_code.invoke({"pattern": "--skip-rest"})
    assert "app.py" in result
    assert ".env" not in result


def test_run_command_respects_bound_repo_and_timeout(tmp_path: Path) -> None:
    marker = tmp_path / "hello.txt"
    marker.write_text("hi", encoding="utf-8")

    tools = make_workspace_tools(str(tmp_path))["test"]
    run_command = _tool_by_name(tools, "run_command")

    out = run_command.invoke({"command": "cat hello.txt"})
    assert "Exit code: 0" in out
    assert "hi" in out

    timed_out = run_command.invoke({"command": "sleep 3", "timeout": 1})
    assert "timed out" in timed_out
