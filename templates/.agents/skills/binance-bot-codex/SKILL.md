---
name: binance-bot-codex
description: Use when developing, debugging, reviewing, or auditing the binance-bot.py trading bot and you want a structured six-role workflow with explicit architecture, research, planning, implementation, verification, and safety review stages in Codex.
---

# Binance Bot Multi-Agent Workflow for Codex

Use this workflow for tasks in the separate `binance-bot.py` repository. Work through six roles as explicit stages in this Codex session: architecture, researcher, planner, executor, debugger/tester, and reviewer. Do not assume `agy` tools or agents are available. Delegate to subagents only when the user or applicable instructions request delegation.

For module ownership, trading invariants, and verification commands, read [binance-bot-architecture.md](./references/binance-bot-architecture.md) as needed.

## Select the workflow

- For implementation, bug fixes, and refactors: use all six stages.
- For audits, investigations, and plans: use architecture, research, planning, and review as useful; stop before editing unless the user asked for a fix.
- For a narrow question or small edit, keep the workflow proportional and skip stages that add no value.

## Six stages

1. **Architecture:** Identify relevant modules, boundaries, and safety constraints. Follow repository instructions and use CodeGraph when available.
2. **Research:** Inspect relevant code and tests. Consult current library documentation when the task depends on an external API or library.
3. **Planning:** State a short, ordered plan and the checks appropriate for the change.
4. **Execution:** Make focused changes and update regression tests when appropriate for the task.
5. **Debugger/tester:** Run checks requested by the user or required by applicable repository instructions. For this target bot, use its `./venv/bin/python`. The bundled verification script expects the target repository as the current directory or `BOT_REPO_ROOT`; keep E2E tests isolated from live instances.
6. **Reviewer:** Inspect the final diff and status, check the safety invariants below, and report any remaining issue plainly.

## Non-negotiable safety rules

- Never inspect, print, modify, or commit `.env`, `keys/`, `config/config.yaml`, `data/bot_audit.db`, or secrets and tokens.
- Keep `exchange.testnet` and `risk.paper_trading` independent. Keep `armed_for_live_orders` false in defaults, templates, setup flows, and tests.
- Never weaken hard risk limits or run mutative API or Playwright tests against a live trading bot.
- Preserve chronological backtest splits and prevent look-ahead bias or data leakage.
- Never delete audit database files or instance lock files.
- Run Python verification in the target repo with `./venv/bin/python`, not global Python or bare `pytest`.

Use the least access needed, preserve existing user changes, and summarize what changed and what was verified.
