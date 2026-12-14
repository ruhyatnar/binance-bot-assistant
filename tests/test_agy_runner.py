"""Tests for the zero-API-key `AgyRunner` backend."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from binance_bot_assistant.agy_runner import (
    AgyRunner,
    AgyRunnerError,
    parse_agy_json_output,
    truncate_context,
)


def test_parse_agy_json_output_clean_and_noisy() -> None:
    payload = {
        "conversation_id": "conv-123",
        "status": "SUCCESS",
        "response": "APPROVED: looks solid\n",
        "duration_seconds": 1.25,
        "usage": {"total_tokens": 420},
    }
    clean = parse_agy_json_output(json.dumps(payload))
    assert clean.response == "APPROVED: looks solid"
    assert clean.conversation_id == "conv-123"
    assert clean.duration_seconds == 1.25

    noisy = parse_agy_json_output("Loading workspace...\n" + json.dumps(payload) + "\n")
    assert noisy.response == "APPROVED: looks solid"


def test_parse_agy_json_output_errors() -> None:
    with pytest.raises(AgyRunnerError, match="empty"):
        parse_agy_json_output("   ")

    with pytest.raises(AgyRunnerError, match="status=FAILED"):
        parse_agy_json_output(json.dumps({"status": "FAILED", "error": "auth expired"}))

    with pytest.raises(AgyRunnerError, match="Could not parse JSON"):
        parse_agy_json_output("plain non-json text")


def test_build_command_uses_workspace_agent_and_enforces_read_only_mode(tmp_path: Path) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "bot-architecture.md").write_text("---\nname: bot-architecture\n---\n")
    (agents_dir / "bot-executor.md").write_text("---\nname: bot-executor\n---\n")

    runner = AgyRunner(
        agy_bin="/usr/local/bin/agy",
        model="gemini-4-neon-high",
        effort="medium",
        write_mode="auto",
        dangerously_skip_permissions=True,
        timeout_seconds=120,
    )

    arch_cmd = runner.build_command("architecture", "Inspect core/", str(tmp_path))
    assert "--mode=plan" in arch_cmd
    assert "--agent=bot-architecture" in arch_cmd
    assert "--model=gemini-4-neon-high" in arch_cmd
    assert "--effort=medium" in arch_cmd
    assert "--print-timeout=120s" in arch_cmd
    assert "--dangerously-skip-permissions" not in arch_cmd
    assert arch_cmd[-1] == "--print=Inspect core/"

    exec_cmd = runner.build_command("executor", "Apply fix", str(tmp_path))
    assert "--mode=auto" in exec_cmd
    assert "--agent=bot-executor" in exec_cmd
    assert "--dangerously-skip-permissions" in exec_cmd


def test_build_command_embeds_role_prompt_when_workspace_agent_absent(tmp_path: Path) -> None:
    runner = AgyRunner(agy_bin="/usr/local/bin/agy")
    cmd = runner.build_command("planner", "Create plan", str(tmp_path))
    assert not any(arg.startswith("--agent=") for arg in cmd)
    assert "Planner" in cmd[-1]
    assert "Create plan" in cmd[-1]


def test_run_handles_success_nonzero_and_timeout(tmp_path: Path) -> None:
    runner = AgyRunner(agy_bin="/usr/local/bin/agy", timeout_seconds=10)

    ok_proc = MagicMock(
        returncode=0,
        stdout=json.dumps({"status": "SUCCESS", "response": "Done."}),
        stderr="",
    )
    with patch("binance_bot_assistant.agy_runner.subprocess.run", return_value=ok_proc) as mocked:
        result = runner.run("researcher", "Check scanner.py", str(tmp_path))
        assert result.response == "Done."
        assert mocked.call_args.kwargs["cwd"] == str(tmp_path.resolve())

    fail_proc = MagicMock(returncode=1, stdout="", stderr="not authenticated")
    with (
        patch("binance_bot_assistant.agy_runner.subprocess.run", return_value=fail_proc),
        pytest.raises(AgyRunnerError, match="not authenticated"),
    ):
        runner.run("researcher", "Check scanner.py", str(tmp_path))

    with (
        patch(
            "binance_bot_assistant.agy_runner.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd=["agy"], timeout=40),
        ),
        pytest.raises(AgyRunnerError, match="timed out"),
    ):
        runner.run("researcher", "Check scanner.py", str(tmp_path))


def test_truncate_context() -> None:
    assert truncate_context("short", max_chars=20) == "short"
    truncated = truncate_context("x" * 50, max_chars=10)
    assert truncated.startswith("x" * 10)
    assert "truncated 40 chars" in truncated
