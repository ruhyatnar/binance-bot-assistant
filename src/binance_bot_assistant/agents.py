"""Agent node factories supporting `agy` CLI (default, zero API keys) and external LLM APIs."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from binance_bot_assistant.agy_runner import AgyMode, AgyRunner, truncate_context
from binance_bot_assistant.prompts import ROLE_PROMPTS
from binance_bot_assistant.state import AssistantState, ReviewStatus
from binance_bot_assistant.tools import make_workspace_tools

RoleRunner = Callable[[str, str, str], str]

_APPROVED_RE = re.compile(r"^\s*(?:[*_`#>\-]+\s*)*(?:verdict\s*:\s*)?approved\b", re.IGNORECASE)
_CHANGES_RE = re.compile(
    r"^\s*(?:[*_`#>\-]+\s*)*(?:verdict\s*:\s*)?changes[_\s-]*requested\b", re.IGNORECASE
)


def extract_message_text(content: Any) -> str:
    """Normalize string or content-block list payloads from LangChain chat models."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "\n".join(p for p in parts if p).strip()
    return str(content)


def parse_review_verdict(feedback: str) -> ReviewStatus:
    """Determine reviewer verdict (`approved` vs `changes_requested`) robustly."""
    for raw_line in feedback.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _CHANGES_RE.match(line):
            return "changes_requested"
        if _APPROVED_RE.match(line):
            return "approved"
        # Check inline fallback if first line is a heading like `## Review`
        if line.startswith("#"):
            continue
        break

    upper = feedback.upper()
    if "CHANGES_REQUESTED:" in upper:
        return "changes_requested"
    if "APPROVED:" in upper:
        return "approved"
    return "changes_requested"


def get_llm(provider: str = "google", model: str | None = None) -> BaseChatModel:
    """Instantiate an optional external chat model (requires provider package & API key)."""
    provider = provider.lower()
    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise ImportError(
                "Install optional extra `openai` (`uv sync --extra openai`) to use `--provider openai`."
            ) from exc
        return ChatOpenAI(model=model or os.environ.get("OPENAI_MODEL", "gpt-4o"))

    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as exc:
            raise ImportError(
                "Install optional extra `anthropic` (`uv sync --extra anthropic`) to use `--provider anthropic`."
            ) from exc
        return ChatAnthropic(
            model=model or os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
        )

    if provider == "google":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise ImportError(
                "Install optional extra `google` (`uv sync --extra google`) to use `--provider google`."
            ) from exc
        return ChatGoogleGenerativeAI(
            model=model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        )

    raise ValueError(
        f"Unsupported LLM provider: {provider}. Use `agy` (default), `google`, `openai`, or `anthropic`."
    )


def _run_tool_loop(
    llm: BaseChatModel,
    tools: list[Any],
    system_prompt: str,
    user_prompt: str,
    max_steps: int = 8,
) -> str:
    """Run a bounded tool-calling loop and return the final text response."""
    bound_llm = llm.bind_tools(tools) if tools else llm
    tool_map = {t.name: t for t in tools}
    messages: list[Any] = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    last_ai_text = ""
    for _ in range(max_steps):
        response = bound_llm.invoke(messages)
        messages.append(response)
        text = extract_message_text(getattr(response, "content", ""))
        if text:
            last_ai_text = text

        tool_calls = getattr(response, "tool_calls", None)
        if not tool_calls:
            return text or last_ai_text

        for tc in tool_calls:
            tool_fn = tool_map.get(tc["name"])
            if tool_fn is None:
                result = f"Unknown tool: {tc['name']}"
            else:
                try:
                    result = str(tool_fn.invoke(tc["args"]))
                except Exception as exc:  # noqa: BLE001
                    result = f"Tool error: {exc}"
            messages.append(ToolMessage(content=result, tool_call_id=tc["id"]))

    # Final synthesis turn without tools so tool findings are never discarded.
    messages.append(
        HumanMessage(
            content=(
                "Tool step budget reached. Provide your concise final summary now based on the "
                "gathered observations."
            )
        )
    )
    final_response = llm.invoke(messages)
    final_text = extract_message_text(getattr(final_response, "content", ""))
    return final_text or last_ai_text or "(max steps reached without final text)"


def make_llm_role_runner(llm: BaseChatModel) -> RoleRunner:
    """Wrap a LangChain `BaseChatModel` + workspace tools into a `RoleRunner`."""
    role_tool_kind = {
        "architecture": ("read", 8),
        "researcher": ("read", 8),
        "planner": ("read", 4),
        "executor": ("write", 12),
        "debugger_tester": ("test", 8),
        "reviewer": ("read", 6),
    }

    def _run(role: str, user_prompt: str, repo_path: str) -> str:
        toolsets = make_workspace_tools(repo_path)
        kind, max_steps = role_tool_kind.get(role, ("read", 6))
        return _run_tool_loop(
            llm=llm,
            tools=toolsets[kind],
            system_prompt=ROLE_PROMPTS[role],
            user_prompt=user_prompt,
            max_steps=max_steps,
        )

    return _run


def make_agy_role_runner(
    *,
    model: str | None = None,
    effort: str | None = None,
    write_mode: AgyMode = "auto",
    dangerously_skip_permissions: bool = False,
    timeout_seconds: int = 300,
    use_workspace_agents: bool = True,
) -> RoleRunner:
    """Create a zero-API-key `RoleRunner` backed by the local `agy` CLI."""
    runner = AgyRunner(
        model=model,
        effort=effort,
        write_mode=write_mode,
        dangerously_skip_permissions=dangerously_skip_permissions,
        timeout_seconds=timeout_seconds,
        use_workspace_agents=use_workspace_agents,
    )

    def _run(role: str, user_prompt: str, repo_path: str) -> str:
        result = runner.run(role=role, prompt=user_prompt, repo_path=repo_path)
        return result.response

    return _run


def _collect_git_review_context(repo_path: str) -> str:
    """Collect read-only `git status` and `git diff` context for the reviewer."""
    repo = Path(repo_path)
    if not repo.is_dir():
        return "(repository path unavailable)"

    def _run_git(args: list[str], max_chars: int) -> str:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "(git unavailable)"
        if proc.returncode != 0:
            return "(not a git repository or git error)"
        out = proc.stdout.strip()
        return truncate_context(out, max_chars=max_chars) if out else "(clean / none)"

    status_out = _run_git(["status", "--short"], max_chars=4_000)
    diff_out = _run_git(["diff"], max_chars=12_000)
    return f"git status --short:\n{status_out}\n\ngit diff:\n{diff_out}"


def make_agent_nodes(role_runner: RoleRunner) -> dict[str, Any]:
    """Create the 6 LangGraph agent node callables backed by `role_runner`."""

    def architecture_node(state: AssistantState) -> dict[str, Any]:
        prompt = f"Task:\n{state['task']}\n\nRepository: {state['repo_path']}"
        notes = role_runner("architecture", prompt, state["repo_path"])
        return {
            "architecture_notes": notes,
            "messages": [AIMessage(content=f"[Architecture]\n{notes}")],
        }

    def researcher_node(state: AssistantState) -> dict[str, Any]:
        prompt = (
            f"Task:\n{state['task']}\n\n"
            f"Architecture Notes:\n{truncate_context(state.get('architecture_notes', ''))}"
        )
        notes = role_runner("researcher", prompt, state["repo_path"])
        return {
            "research_notes": notes,
            "messages": [AIMessage(content=f"[Researcher]\n{notes}")],
        }

    def planner_node(state: AssistantState) -> dict[str, Any]:
        prompt = (
            f"Task:\n{state['task']}\n\n"
            f"Architecture Notes:\n{truncate_context(state.get('architecture_notes', ''))}\n\n"
            f"Research Notes:\n{truncate_context(state.get('research_notes', ''))}"
        )
        plan = role_runner("planner", prompt, state["repo_path"])
        return {
            "plan": plan,
            "messages": [AIMessage(content=f"[Planner]\n{plan}")],
        }

    def executor_node(state: AssistantState) -> dict[str, Any]:
        prompt_parts = [
            f"Task:\n{state['task']}",
            f"Approved Plan:\n{truncate_context(state.get('plan', ''))}",
        ]
        prev_tests = state.get("test_results", "").strip()
        prev_review = state.get("review_feedback", "").strip()
        if prev_tests:
            prompt_parts.append(
                f"Previous Debugger/Tester Results:\n{truncate_context(prev_tests)}"
            )
        if prev_review:
            prompt_parts.append(f"Previous Reviewer Feedback:\n{truncate_context(prev_review)}")

        log = role_runner("executor", "\n\n".join(prompt_parts), state["repo_path"])
        return {
            "execution_log": log,
            "iteration": state.get("iteration", 0) + 1,
            "messages": [AIMessage(content=f"[Executor]\n{log}")],
        }

    def debugger_tester_node(state: AssistantState) -> dict[str, Any]:
        prompt = (
            f"Task:\n{state['task']}\n\n"
            f"Plan (Verification Steps):\n{truncate_context(state.get('plan', ''))}\n\n"
            f"Execution Log:\n{truncate_context(state.get('execution_log', ''))}"
        )
        results = role_runner("debugger_tester", prompt, state["repo_path"])
        return {
            "test_results": results,
            "messages": [AIMessage(content=f"[Debugger/Tester]\n{results}")],
        }

    def reviewer_node(state: AssistantState) -> dict[str, Any]:
        git_context = _collect_git_review_context(state["repo_path"])
        prompt = (
            f"Task:\n{state['task']}\n\n"
            f"Plan:\n{truncate_context(state.get('plan', ''))}\n\n"
            f"Execution Log:\n{truncate_context(state.get('execution_log', ''))}\n\n"
            f"Debugger/Tester Results:\n{truncate_context(state.get('test_results', ''))}\n\n"
            f"Workspace Git Snapshot (read-only):\n{git_context}"
        )
        feedback = role_runner("reviewer", prompt, state["repo_path"])
        verdict = parse_review_verdict(feedback)
        return {
            "review_feedback": feedback,
            "review_status": verdict,
            "messages": [AIMessage(content=f"[Reviewer ({verdict})]\n{feedback}")],
        }

    return {
        "architecture": architecture_node,
        "researcher": researcher_node,
        "planner": planner_node,
        "executor": executor_node,
        "debugger_tester": debugger_tester_node,
        "reviewer": reviewer_node,
    }
