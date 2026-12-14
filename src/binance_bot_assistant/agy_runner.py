"""Zero-API-key execution backend powered by the local Antigravity (`agy`) CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from binance_bot_assistant.prompts import READ_ONLY_ROLES, ROLE_AGENT_NAMES, ROLE_PROMPTS

AgyMode = Literal["plan", "accept-edits", "auto"]

MAX_SECTION_CHARS = 20_000


class AgyRunnerError(RuntimeError):
    """Raised when the local `agy` CLI invocation fails or returns invalid output."""


@dataclass(frozen=True)
class AgyResult:
    """Structured result parsed from `agy --output-format=json`."""

    response: str
    conversation_id: str | None = None
    duration_seconds: float | None = None
    usage: dict[str, Any] | None = None


def truncate_context(text: str, max_chars: int = MAX_SECTION_CHARS) -> str:
    """Bound upstream context sections so CLI arguments stay concise and safe."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n... [truncated {omitted} chars]"


def parse_agy_json_output(raw_stdout: str) -> AgyResult:
    """Parse JSON emitted by `agy --output-format=json`, tolerating leading log lines."""
    stripped = raw_stdout.strip()
    if not stripped:
        raise AgyRunnerError("`agy` returned empty output.")

    payload: dict[str, Any] | None = None
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            payload = parsed
    except json.JSONDecodeError:
        for line in reversed(stripped.splitlines()):
            candidate = line.strip()
            if not candidate.startswith("{"):
                continue
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and ("response" in parsed or "status" in parsed):
                payload = parsed
                break

    if payload is None:
        raise AgyRunnerError(f"Could not parse JSON output from `agy`: {stripped[:500]}")

    status = str(payload.get("status", "")).upper()
    if status and status != "SUCCESS":
        err = payload.get("error") or payload.get("response") or stripped[:500]
        raise AgyRunnerError(f"`agy` exited with status={status}: {err}")

    response = str(payload.get("response", "")).strip()
    return AgyResult(
        response=response,
        conversation_id=payload.get("conversation_id"),
        duration_seconds=payload.get("duration_seconds"),
        usage=payload.get("usage") if isinstance(payload.get("usage"), dict) else None,
    )


class AgyRunner:
    """Runs LangGraph role prompts via the authenticated local `agy` CLI."""

    def __init__(
        self,
        *,
        agy_bin: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        write_mode: AgyMode = "auto",
        dangerously_skip_permissions: bool = False,
        timeout_seconds: int = 300,
        use_workspace_agents: bool = True,
    ) -> None:
        resolved = agy_bin or shutil.which("agy")
        if not resolved:
            raise AgyRunnerError(
                "`agy` CLI not found in PATH. Install/authenticate `agy` or select an external provider."
            )
        self.agy_bin = resolved
        self.model = model
        self.effort = effort
        self.write_mode = write_mode
        self.dangerously_skip_permissions = dangerously_skip_permissions
        self.timeout_seconds = timeout_seconds
        self.use_workspace_agents = use_workspace_agents

    def resolve_workspace_agent(self, role: str, repo_path: str) -> str | None:
        """Return custom `.agents/agents/<name>.md` agent name if present in `repo_path`."""
        if not self.use_workspace_agents:
            return None
        agent_name = ROLE_AGENT_NAMES.get(role)
        if not agent_name:
            return None
        agents_dir = Path(repo_path) / ".agents" / "agents"
        if (agents_dir / f"{agent_name}.md").is_file() or (
            agents_dir / agent_name / "agent.md"
        ).is_file():
            return agent_name
        return None

    def build_command(self, role: str, prompt: str, repo_path: str) -> list[str]:
        """Build the non-interactive `agy` CLI command for a given role."""
        is_read_only = role in READ_ONLY_ROLES
        mode: AgyMode = "plan" if is_read_only else self.write_mode
        workspace_agent = self.resolve_workspace_agent(role, repo_path)

        full_prompt = prompt
        if workspace_agent is None:
            role_prompt = ROLE_PROMPTS.get(role, "")
            if role_prompt:
                full_prompt = f"{role_prompt}\n\n---\n\n{prompt}"

        cmd = [
            self.agy_bin,
            "--output-format=json",
            f"--mode={mode}",
            "--disable-slash-commands",
        ]
        if workspace_agent is not None:
            cmd.append(f"--agent={workspace_agent}")
        if self.model:
            cmd.append(f"--model={self.model}")
        if self.effort:
            cmd.append(f"--effort={self.effort}")
        if self.timeout_seconds > 0:
            cmd.append(f"--print-timeout={self.timeout_seconds}s")
        if not is_read_only and self.dangerously_skip_permissions:
            cmd.append("--dangerously-skip-permissions")

        # Attach prompt via `--print=<prompt>` so flag parsing is never ambiguous.
        cmd.append(f"--print={full_prompt}")
        return cmd

    def run(self, role: str, prompt: str, repo_path: str) -> AgyResult:
        """Execute a role prompt inside `repo_path` using `agy --print`."""
        repo = Path(repo_path).resolve()
        if not repo.is_dir():
            raise AgyRunnerError(f"Repository path does not exist: {repo}")

        cmd = self.build_command(role=role, prompt=prompt, repo_path=str(repo))
        subprocess_timeout = self.timeout_seconds + 30 if self.timeout_seconds > 0 else None

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=subprocess_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AgyRunnerError(
                f"`agy` timed out after {self.timeout_seconds}s while running role `{role}`."
            ) from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()[:800]
            raise AgyRunnerError(
                f"`agy` failed for role `{role}` (exit {proc.returncode}): {detail}"
            )

        return parse_agy_json_output(proc.stdout)
