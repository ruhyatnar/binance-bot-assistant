"""Workspace-scoped tools for inspecting, editing, and testing `binance-bot.py`.

Used when running with an external LLM API provider (`google`, `openai`, `anthropic`).
When running with the default `agy` provider, `agy` supplies its own native tools and
workspace MCP servers (`codegraph`, `context7`, `playwright`).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool

DEFAULT_REPO = str(Path.home() / "binance-bot.py")

_SENSITIVE_READ_FILENAMES = frozenset({".env", ".envrc"})
_SENSITIVE_WRITE_PATHS = frozenset({"config/config.yaml"})
_SENSITIVE_SUFFIXES = (".pem", ".key", ".db", ".db-wal", ".db-shm")
_IGNORE_DIRS = frozenset(
    {".git", "venv", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".codegraph"}
)


def get_default_repo() -> str:
    """Resolve the active repository path dynamically from environment or default."""
    return os.environ.get("BINANCE_BOT_REPO", DEFAULT_REPO)


def resolve_safe_path(relative_path: str, repo_path: str | None = None) -> Path:
    """Resolve `relative_path` inside `repo_path`, preventing directory escape."""
    base = Path(repo_path or get_default_repo()).resolve()
    target = (base / relative_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"Path '{relative_path}' escapes repository root '{base}'")
    return target


def _rel_posix(target: Path, base: Path) -> str:
    return target.relative_to(base).as_posix()


def _is_sensitive_read(rel_posix: str) -> bool:
    name = Path(rel_posix).name
    if name in _SENSITIVE_READ_FILENAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if rel_posix == "keys" or rel_posix.startswith("keys/"):
        return True
    if rel_posix == "secrets" or rel_posix.startswith("secrets/"):
        return True
    if any(name.endswith(suffix) for suffix in (".pem", ".key")):
        return True
    return False


def _is_sensitive_write(rel_posix: str) -> bool:
    if _is_sensitive_read(rel_posix):
        return True
    if rel_posix in _SENSITIVE_WRITE_PATHS:
        return True
    if rel_posix == "data" or rel_posix.startswith("data/"):
        return True
    if any(rel_posix.endswith(suffix) for suffix in _SENSITIVE_SUFFIXES):
        return True
    return False


def make_workspace_tools(repo_path: str) -> dict[str, list[BaseTool]]:
    """Create workspace-scoped toolsets bound explicitly to `repo_path`."""
    base = Path(repo_path).resolve()

    @tool
    def list_files(directory: str = ".", max_depth: int = 3) -> str:
        """List files inside the target repository up to `max_depth`."""
        target = resolve_safe_path(directory, str(base))
        if not target.exists():
            return f"Directory not found: {directory}"

        results: list[str] = []
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in _IGNORE_DIRS]
            rel_root = Path(root).relative_to(base)
            depth = 0 if str(rel_root) == "." else len(rel_root.parts)
            if depth > max_depth:
                dirs[:] = []
                continue
            for filename in sorted(files):
                rel = rel_root / filename if str(rel_root) != "." else Path(filename)
                results.append(rel.as_posix())
                if len(results) >= 200:
                    results.append("... (truncated at 200 files)")
                    return "\n".join(results)
        return "\n".join(results) if results else "(empty)"

    @tool
    def read_file(path: str, start_line: int = 1, end_line: int = 200) -> str:
        """Read lines `[start_line, end_line]` from a non-sensitive file in the repository."""
        target = resolve_safe_path(path, str(base))
        rel = _rel_posix(target, base)
        if _is_sensitive_read(rel):
            return f"Blocked: reading sensitive file '{rel}' is prohibited for secret hygiene."
        if not target.is_file():
            return f"File not found: {path}"
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, start_line) - 1
        end = min(len(lines), max(start, end_line))
        numbered = [f"{i + 1}: {lines[i]}" for i in range(start, end)]
        return "\n".join(numbered)

    @tool
    def search_code(pattern: str, directory: str = ".") -> str:
        """Search for a regex pattern in the repository using grep."""
        target = resolve_safe_path(directory, str(base))
        cmd = [
            "grep",
            "-rn",
            "--exclude-dir=.git",
            "--exclude-dir=venv",
            "--exclude-dir=.venv",
            "--exclude-dir=node_modules",
            "--exclude-dir=__pycache__",
            "--exclude-dir=.codegraph",
            "--exclude-dir=keys",
            "--exclude-dir=data",
            "--exclude=.env",
            "--exclude=*.pem",
            "--exclude=*.key",
            "-m",
            "50",
            "--",
            pattern,
            str(target),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        except subprocess.TimeoutExpired:
            return "Search timed out after 15s."
        if proc.returncode not in (0, 1):
            return f"Search error: {proc.stderr.strip()}"
        output = proc.stdout.strip()
        return output[:8000] if output else "No matches found."

    @tool
    def edit_file(path: str, old_text: str, new_text: str) -> str:
        """Apply a surgical replacement of `old_text` with `new_text` in an existing file."""
        target = resolve_safe_path(path, str(base))
        rel = _rel_posix(target, base)
        if _is_sensitive_write(rel):
            return f"Blocked: modifying sensitive/runtime file '{rel}' is prohibited."
        if not target.is_file():
            return f"File not found: {path}"
        if not old_text:
            return "Error: `old_text` must be non-empty."
        content = target.read_text(encoding="utf-8")
        count = content.count(old_text)
        if count == 0:
            return f"Error: `old_text` not found in {rel}."
        if count > 1:
            return (
                f"Error: `old_text` matched {count} times in {rel}; "
                "provide more surrounding context for a unique match."
            )
        updated = content.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"Successfully updated {rel}."

    @tool
    def write_file(path: str, content: str) -> str:
        """Write full content to a non-sensitive file inside the repository."""
        target = resolve_safe_path(path, str(base))
        rel = _rel_posix(target, base)
        if _is_sensitive_write(rel):
            return f"Blocked: writing sensitive/runtime file '{rel}' is prohibited."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Successfully wrote {len(content)} bytes to {rel}"

    @tool
    def git_status() -> str:
        """Show short `git status` for the repository."""
        try:
            proc = subprocess.run(
                ["git", "status", "--short"],
                cwd=str(base),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "git status timed out."
        if proc.returncode != 0:
            return f"git status error: {proc.stderr.strip()}"
        return proc.stdout.strip() or "(working tree clean)"

    @tool
    def git_diff(path: str = "", staged: bool = False) -> str:
        """Show `git diff` (optionally scoped to `path` or `--staged`)."""
        cmd = ["git", "diff"]
        if staged:
            cmd.append("--staged")
        if path:
            target = resolve_safe_path(path, str(base))
            cmd.extend(["--", _rel_posix(target, base)])
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(base),
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "git diff timed out."
        if proc.returncode != 0:
            return f"git diff error: {proc.stderr.strip()}"
        output = proc.stdout.strip()
        return output[:12000] if output else "(no diff)"

    @tool
    def run_command(command: str, timeout: int = 120) -> str:
        """Run a shell command (e.g., `./venv/bin/python -m pytest -q`) inside the repository."""
        bounded_timeout = max(1, min(timeout, 300))
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(base),
                capture_output=True,
                text=True,
                timeout=bounded_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"Command timed out after {bounded_timeout}s: {command}"

        output = f"Exit code: {proc.returncode}\n"
        if proc.stdout:
            output += f"STDOUT:\n{proc.stdout[-4000:]}\n"
        if proc.stderr:
            output += f"STDERR:\n{proc.stderr[-4000:]}\n"
        return output

    read_tools: list[BaseTool] = [list_files, read_file, search_code, git_status, git_diff]
    write_tools: list[BaseTool] = [
        list_files,
        read_file,
        search_code,
        edit_file,
        write_file,
        git_status,
        git_diff,
        run_command,
    ]
    test_tools: list[BaseTool] = [
        list_files,
        read_file,
        search_code,
        git_status,
        git_diff,
        run_command,
    ]
    return {"read": read_tools, "write": write_tools, "test": test_tools}


def get_default_tools() -> dict[str, Any]:
    """Build toolsets for the current default repository path."""
    return make_workspace_tools(get_default_repo())
