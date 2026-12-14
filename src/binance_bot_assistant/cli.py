"""CLI entrypoint for running the `binance-bot.py` 6-agent LangGraph assistant."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

from binance_bot_assistant.agy_runner import AgyRunnerError
from binance_bot_assistant.graph import build_graph, get_graph_mermaid, make_initial_state
from binance_bot_assistant.prompts import ROLE_AGENT_NAMES
from binance_bot_assistant.tools import get_default_repo


def run_self_check(repo_path: str, provider: str) -> int:
    """Verify environment, `agy` CLI, target repo, custom agents, skill, and graph build."""
    ok = True
    repo = Path(repo_path).resolve()

    print(f"[CHECK] Provider: {provider}")
    if provider == "agy":
        agy_bin = shutil.which("agy")
        if agy_bin:
            print(f"[OK] agy CLI ditemukan: {agy_bin}")
        else:
            print("[FAIL] `agy` CLI tidak ditemukan di PATH.", file=sys.stderr)
            ok = False

    if repo.is_dir():
        print(f"[OK] Target repo ditemukan: {repo}")
    else:
        print(f"[FAIL] Target repo tidak ditemukan: {repo}", file=sys.stderr)
        ok = False

    venv_py = repo / "venv" / "bin" / "python"
    if venv_py.is_file():
        print(f"[OK] Virtualenv target ditemukan: {venv_py}")
    else:
        print(f"[WARN] Virtualenv target belum ditemukan di {venv_py}")

    skill_file = repo / ".agents" / "skills" / "binance-bot-multiagent" / "SKILL.md"
    if skill_file.is_file():
        print(f"[OK] Skill agy ditemukan: {skill_file}")
    else:
        print(f"[WARN] Skill agy belum ditemukan di {skill_file}")

    verify_script = (
        repo / ".agents" / "skills" / "binance-bot-multiagent" / "scripts" / "verify_bot.sh"
    )
    if verify_script.is_file() and os.access(verify_script, os.X_OK):
        print(f"[OK] Script verifikasi siap dijalankan: {verify_script}")
    else:
        print(f"[WARN] Script verifikasi tidak ditemukan/belum executable: {verify_script}")

    missing_agents = [
        agent_name
        for agent_name in ROLE_AGENT_NAMES.values()
        if not (repo / ".agents" / "agents" / f"{agent_name}.md").is_file()
    ]
    if not missing_agents:
        print(f"[OK] Semua 6 custom agent agy terdaftar ({', '.join(ROLE_AGENT_NAMES.values())})")
    else:
        print(f"[WARN] Custom agent belum lengkap: {', '.join(missing_agents)}")

    try:
        graph = build_graph(role_runner=lambda _r, _p, _repo: "")
        nodes = sorted(n for n in graph.nodes if n != "__start__")
        print(f"[OK] LangGraph StateGraph terkompilasi ({len(nodes)} nodes: {', '.join(nodes)})")
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Gagal mengompilasi LangGraph: {exc}", file=sys.stderr)
        ok = False

    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="binance-assistant",
        description=(
            "LangGraph 6-agent coding & trading assistant for binance-bot.py "
            "(defaults to local `agy` CLI with zero external API keys)"
        ),
    )
    parser.add_argument("task", nargs="?", help="Task or prompt for the 6-agent team")
    parser.add_argument(
        "--repo",
        default=get_default_repo(),
        help="Path to the binance-bot.py repository",
    )
    parser.add_argument(
        "--provider",
        default=os.environ.get("LLM_PROVIDER", "agy"),
        choices=["agy", "google", "openai", "anthropic"],
        help="Backend provider (`agy` requires no external API keys; default: agy)",
    )
    parser.add_argument(
        "--mode",
        default="full",
        choices=["full", "plan-only"],
        help="Workflow mode: `full` (all 6 agents) or `plan-only` (read-only architecture+research+plan)",
    )
    parser.add_argument("--model", default=None, help="Optional model name override")
    parser.add_argument(
        "--effort",
        default=None,
        choices=["none", "low", "medium", "high", "xhigh", "max"],
        help="Optional reasoning effort passed to `agy`",
    )
    parser.add_argument(
        "--agy-write-mode",
        default="auto",
        choices=["auto", "accept-edits", "plan"],
        help="Execution mode passed to `agy` for write/test roles (`executor`, `debugger_tester`)",
    )
    parser.add_argument(
        "--dangerously-skip-permissions",
        action="store_true",
        help="Pass `--dangerously-skip-permissions` to `agy` for write/test roles (use with care)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Per-agent timeout in seconds for `agy` runs (default: 300)",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=2,
        help="Maximum executor-reviewer iterations (default: 2)",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        help="Optional LangGraph checkpointer thread ID (auto-generated if omitted)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify `agy`, target repo, custom agents, skill, and LangGraph compilation, then exit",
    )
    parser.add_argument(
        "--show-graph",
        action="store_true",
        help="Print the compiled LangGraph Mermaid diagram and exit",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.show_graph:
        print(get_graph_mermaid())
        return 0

    if args.check:
        return run_self_check(repo_path=args.repo, provider=args.provider)

    if args.max_iterations < 1:
        print("Error: --max-iterations harus >= 1.", file=sys.stderr)
        return 2

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"Error: repository tidak ditemukan: {repo}", file=sys.stderr)
        return 2

    task = args.task
    if not task:
        if sys.stdin.isatty():
            task = input("Task untuk binance-bot.py: ").strip()
        else:
            task = sys.stdin.read().strip()

    if not task:
        print("Error: task tidak boleh kosong.", file=sys.stderr)
        return 1

    os.environ["BINANCE_BOT_REPO"] = str(repo)
    try:
        graph = build_graph(
            provider=args.provider,
            model=args.model,
            effort=args.effort,
            agy_write_mode=args.agy_write_mode,
            dangerously_skip_permissions=args.dangerously_skip_permissions,
            timeout_seconds=args.timeout,
        )
    except (AgyRunnerError, ImportError, ValueError) as exc:
        print(f"Error konfigurasi: {exc}", file=sys.stderr)
        return 1

    thread_id = args.thread_id or f"binance-bot-{uuid.uuid4().hex[:8]}"
    initial_state = make_initial_state(
        task=task,
        repo_path=str(repo),
        workflow_mode=args.mode,
        max_iterations=args.max_iterations,
    )
    config = {"configurable": {"thread_id": thread_id}}

    try:
        for event in graph.stream(initial_state, config=config, stream_mode="updates"):
            for node_name, update in event.items():
                print(f"\n{'=' * 60}")
                print(f"AGENT: {node_name.upper()} (thread={thread_id})")
                print("=" * 60)
                for msg in update.get("messages", []):
                    print(msg.content)
    except (AgyRunnerError, RuntimeError) as exc:
        print(f"\nError saat menjalankan workflow: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
