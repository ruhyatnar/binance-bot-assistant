"""Shared state definition for the 6-agent coding & trading assistant."""

from typing import Annotated, Literal

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

WorkflowMode = Literal["full", "plan-only"]
ReviewStatus = Literal["", "approved", "changes_requested"]


class AssistantState(TypedDict):
    """State passed across the 6 specialized LangGraph agent nodes."""

    messages: Annotated[list[AnyMessage], add_messages]
    repo_path: str
    task: str
    workflow_mode: WorkflowMode
    architecture_notes: str
    research_notes: str
    plan: str
    execution_log: str
    test_results: str
    review_feedback: str
    review_status: ReviewStatus
    iteration: int
    max_iterations: int
