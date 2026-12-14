"""LangGraph `StateGraph` wiring for the 6-agent coding & trading assistant."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from binance_bot_assistant.agents import (
    RoleRunner,
    get_llm,
    make_agent_nodes,
    make_agy_role_runner,
    make_llm_role_runner,
    parse_review_verdict,
)
from binance_bot_assistant.agy_runner import AgyMode
from binance_bot_assistant.state import AssistantState, WorkflowMode


def _route_after_planner(state: AssistantState) -> str:
    """Stop after planning in `plan-only` mode; otherwise proceed to execution."""
    if state.get("workflow_mode", "full") == "plan-only":
        return END
    return "executor"


def _route_after_review(state: AssistantState) -> str:
    """Route back to executor if changes are requested and iterations remain."""
    status = state.get("review_status") or parse_review_verdict(state.get("review_feedback", ""))
    iteration = state.get("iteration", 0)
    max_iterations = state.get("max_iterations", 2)

    if status == "approved" or iteration >= max_iterations:
        return END
    return "executor"


def make_initial_state(
    task: str,
    repo_path: str,
    *,
    workflow_mode: WorkflowMode = "full",
    max_iterations: int = 2,
) -> AssistantState:
    """Build a cleanly initialized `AssistantState`."""
    return {
        "messages": [],
        "repo_path": repo_path,
        "task": task,
        "workflow_mode": workflow_mode,
        "architecture_notes": "",
        "research_notes": "",
        "plan": "",
        "execution_log": "",
        "test_results": "",
        "review_feedback": "",
        "review_status": "",
        "iteration": 0,
        "max_iterations": max(1, max_iterations),
    }


def build_graph(
    provider: str = "agy",
    model: str | None = None,
    *,
    effort: str | None = None,
    agy_write_mode: AgyMode = "auto",
    dangerously_skip_permissions: bool = False,
    timeout_seconds: int = 300,
    use_workspace_agents: bool = True,
    role_runner: RoleRunner | None = None,
    llm: BaseChatModel | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = ...,  # type: ignore[assignment]
):
    """Build and compile the 6-agent LangGraph `StateGraph` workflow.

    Defaults to `provider="agy"` (zero external API keys, powered by local `agy` CLI)
    with an `InMemorySaver` checkpointer. Pass `role_runner` or `llm` for custom/test setups.
    """
    if role_runner is not None:
        resolved_runner = role_runner
    elif llm is not None:
        resolved_runner = make_llm_role_runner(llm)
    elif provider.lower() == "agy":
        resolved_runner = make_agy_role_runner(
            model=model,
            effort=effort,
            write_mode=agy_write_mode,
            dangerously_skip_permissions=dangerously_skip_permissions,
            timeout_seconds=timeout_seconds,
            use_workspace_agents=use_workspace_agents,
        )
    else:
        resolved_llm = get_llm(provider=provider, model=model)
        resolved_runner = make_llm_role_runner(resolved_llm)

    nodes = make_agent_nodes(resolved_runner)

    builder = StateGraph(AssistantState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)

    builder.add_edge(START, "architecture")
    builder.add_edge("architecture", "researcher")
    builder.add_edge("researcher", "planner")
    builder.add_conditional_edges(
        "planner",
        _route_after_planner,
        {"executor": "executor", END: END},
    )
    builder.add_edge("executor", "debugger_tester")
    builder.add_edge("debugger_tester", "reviewer")
    builder.add_conditional_edges(
        "reviewer",
        _route_after_review,
        {"executor": "executor", END: END},
    )

    resolved_checkpointer = InMemorySaver() if checkpointer is ... else checkpointer
    return builder.compile(checkpointer=resolved_checkpointer)


def get_graph_mermaid() -> str:
    """Return the Mermaid representation of the compiled 6-agent LangGraph workflow."""
    graph = build_graph(role_runner=lambda _r, _p, _repo: "", checkpointer=None)
    return graph.get_graph().draw_mermaid()
