"""Tests for the LangGraph 6-agent StateGraph routing, state passing, and tool loop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

from binance_bot_assistant.agents import (
    _run_tool_loop,
    extract_message_text,
    parse_review_verdict,
)
from binance_bot_assistant.graph import build_graph, get_graph_mermaid, make_initial_state
from binance_bot_assistant.tools import make_workspace_tools


def test_parse_review_verdict_variants() -> None:
    assert parse_review_verdict("APPROVED: all checks pass") == "approved"
    assert parse_review_verdict("\n  **APPROVED:** clean diff") == "approved"
    assert parse_review_verdict("## Verdict\nVerdict: APPROVED") == "approved"
    assert parse_review_verdict("CHANGES_REQUESTED: missing test") == "changes_requested"
    assert parse_review_verdict("**CHANGES_REQUESTED:** fix stop-loss") == "changes_requested"
    assert parse_review_verdict("Unclear response without keyword") == "changes_requested"


def test_extract_message_text_handles_strings_and_blocks() -> None:
    assert extract_message_text("hello") == "hello"
    blocks = [{"type": "text", "text": "line 1"}, {"type": "text", "text": "line 2"}]
    assert extract_message_text(blocks) == "line 1\nline 2"


def test_full_pipeline_happy_path_and_checkpoint_persistence(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []

    def fake_runner(role: str, prompt: str, repo_path: str) -> str:
        assert repo_path == str(tmp_path)
        calls.append((role, prompt))
        if role == "reviewer":
            return "APPROVED: verified and safe"
        return f"output-from-{role}"

    graph = build_graph(role_runner=fake_runner)
    config = {"configurable": {"thread_id": "test-happy"}}
    result = graph.invoke(
        make_initial_state("Add risk check", str(tmp_path), workflow_mode="full", max_iterations=2),
        config=config,
    )

    assert [role for role, _ in calls] == [
        "architecture",
        "researcher",
        "planner",
        "executor",
        "debugger_tester",
        "reviewer",
    ]
    assert result["review_status"] == "approved"
    assert result["iteration"] == 1
    assert len(result["messages"]) == 6

    snapshot = graph.get_state(config)
    assert snapshot.values["review_status"] == "approved"
    assert snapshot.values["plan"] == "output-from-planner"


def test_plan_only_mode_stops_after_planner(tmp_path: Path) -> None:
    visited: list[str] = []

    def fake_runner(role: str, prompt: str, repo_path: str) -> str:
        visited.append(role)
        return f"{role}-notes"

    graph = build_graph(role_runner=fake_runner)
    result = graph.invoke(
        make_initial_state("Audit websocket reconnect", str(tmp_path), workflow_mode="plan-only"),
        config={"configurable": {"thread_id": "test-plan-only"}},
    )

    assert visited == ["architecture", "researcher", "planner"]
    assert result["execution_log"] == ""
    assert result["iteration"] == 0


def test_changes_requested_loops_back_with_test_and_review_feedback(tmp_path: Path) -> None:
    visited: list[str] = []
    executor_prompts: list[str] = []
    review_count = 0

    def fake_runner(role: str, prompt: str, repo_path: str) -> str:
        nonlocal review_count
        visited.append(role)
        if role == "executor":
            executor_prompts.append(prompt)
            return f"exec-attempt-{len(executor_prompts)}"
        if role == "debugger_tester":
            return (
                "FAIL: AssertionError in test_risk.py" if review_count == 0 else "PASS: 428 passed"
            )
        if role == "reviewer":
            review_count += 1
            if review_count == 1:
                return "CHANGES_REQUESTED: fix stop-loss rounding"
            return "APPROVED: fixed and verified"
        return f"{role}-ok"

    graph = build_graph(role_runner=fake_runner)
    result = graph.invoke(
        make_initial_state("Fix stop-loss", str(tmp_path), max_iterations=3),
        config={"configurable": {"thread_id": "test-retry"}},
    )

    assert visited == [
        "architecture",
        "researcher",
        "planner",
        "executor",
        "debugger_tester",
        "reviewer",
        "executor",
        "debugger_tester",
        "reviewer",
    ]
    assert result["iteration"] == 2
    assert result["review_status"] == "approved"
    # Second executor prompt MUST include BOTH previous test failures and review feedback.
    assert "AssertionError in test_risk.py" in executor_prompts[1]
    assert "fix stop-loss rounding" in executor_prompts[1]


def test_max_iterations_caps_retry_loop(tmp_path: Path) -> None:
    visited: list[str] = []

    def always_reject(role: str, prompt: str, repo_path: str) -> str:
        visited.append(role)
        if role == "reviewer":
            return "CHANGES_REQUESTED: still broken"
        return f"{role}-out"

    graph = build_graph(role_runner=always_reject)
    result = graph.invoke(
        make_initial_state("Tough bug", str(tmp_path), max_iterations=2),
        config={"configurable": {"thread_id": "test-cap"}},
    )

    assert visited.count("executor") == 2
    assert visited.count("reviewer") == 2
    assert result["iteration"] == 2
    assert result["review_status"] == "changes_requested"


def test_tool_loop_executes_tool_and_synthesizes_on_step_limit(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text("VALUE = 42\n", encoding="utf-8")
    read_tools = make_workspace_tools(str(tmp_path))["read"]

    class FakeBoundLLM:
        def __init__(self, responses: list[AIMessage]) -> None:
            self._responses = list(responses)

        def invoke(self, messages: list[Any]) -> AIMessage:
            return self._responses.pop(0)

    class FakeLLM:
        def __init__(self) -> None:
            self.bound_responses = [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "read_file", "args": {"path": "sample.py"}, "id": "call-1"}
                    ],
                )
            ]
            self.final_messages: list[Any] = []

        def bind_tools(self, tools: list[Any]) -> FakeBoundLLM:
            return FakeBoundLLM(self.bound_responses)

        def invoke(self, messages: list[Any]) -> AIMessage:
            self.final_messages = list(messages)
            return AIMessage(content=[{"type": "text", "text": "Synthesized VALUE=42"}])

    llm = FakeLLM()
    out = _run_tool_loop(llm, read_tools, "sys", "read sample.py", max_steps=1)  # type: ignore[arg-type]
    assert out == "Synthesized VALUE=42"
    assert any("VALUE = 42" in str(getattr(m, "content", "")) for m in llm.final_messages)


def test_get_graph_mermaid_includes_all_six_nodes() -> None:
    mermaid = get_graph_mermaid()
    for node in (
        "architecture",
        "researcher",
        "planner",
        "executor",
        "debugger_tester",
        "reviewer",
    ):
        assert node in mermaid


def test_reviewer_receives_git_snapshot_context(tmp_path: Path) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=str(tmp_path), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=str(tmp_path),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=str(tmp_path),
        check=True,
        capture_output=True,
    )
    tracked = tmp_path / "risk.py"
    tracked.write_text("MAX_LOSS = 10\n", encoding="utf-8")
    subprocess.run(["git", "add", "risk.py"], cwd=str(tmp_path), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=str(tmp_path), check=True, capture_output=True
    )
    tracked.write_text("MAX_LOSS = 5\n", encoding="utf-8")

    reviewer_prompts: list[str] = []

    def fake_runner(role: str, prompt: str, repo_path: str) -> str:
        if role == "reviewer":
            reviewer_prompts.append(prompt)
            return "APPROVED: verified git diff"
        return f"{role}-done"

    graph = build_graph(role_runner=fake_runner)
    graph.invoke(
        make_initial_state("Tighten MAX_LOSS", str(tmp_path)),
        config={"configurable": {"thread_id": "test-git-ctx"}},
    )

    assert len(reviewer_prompts) == 1
    assert "Workspace Git Snapshot" in reviewer_prompts[0]
    assert "-MAX_LOSS = 10" in reviewer_prompts[0]
    assert "+MAX_LOSS = 5" in reviewer_prompts[0]
