# Repository instructions for Codex

## Project overview

This repository contains `binance-bot-assistant`, a Python 3.11+ package that orchestrates six coding roles with LangGraph. The default runtime backend is the authenticated local `agy` CLI; Google, OpenAI, and Anthropic are optional providers. The assistant is intended to help maintain the separate `binance-bot.py` trading bot repository.

## Repository map

- `src/binance_bot_assistant/`: package implementation and CLI.
- `tests/`: offline unit tests.
- `templates/.agents/`: portable `agy` agents and separate `agy`/Codex skill templates for the target trading bot repository.
- `docs/`: architecture, usage, safety, and development notes.
- `scripts/install_agy_templates.sh`: installs the `.agents/` templates; preserve its dry-run behavior.
- `scripts/install_codex_skill.sh`: installs the Codex skill at user or project scope; preserve its dry-run and no-overwrite behavior.

## Development workflow

- Use Python `>=3.11` and manage dependencies with `uv`.
- Keep changes focused and follow the existing typing, formatting, and lint conventions in `pyproject.toml`.
- Useful checks: `uv run ruff check src tests`, `uv run ruff format --check src tests`, and `uv run pytest tests`.
- Do not run the assistant against a real trading bot or invoke external services unless the task explicitly requires it. Prefer offline unit tests and injected/fake role runners.
- Keep README and relevant `docs/` aligned when changing CLI options, providers, templates, or installation behavior.

## Trading safety and secrets

When editing prompts, templates, or behavior that affects the target `binance-bot.py` repository, preserve the rules in `docs/SAFETY_AND_SECURITY.md`:

- Keep `exchange.testnet` and `risk.paper_trading` independent.
- Keep `armed_for_live_orders` false in defaults, examples, setup flows, and tests. Do not weaken hard risk limits to force trades or pass checks.
- Preserve chronological backtest splits and prevent look-ahead bias or data leakage.
- Never read, print, commit, or expose credentials or local secrets. Respect the sensitive-path guards in `tools.py`.
- Avoid live exchange calls, destructive changes to audit databases or lock files, and E2E runs against a live bot.
- Keep role permissions least-privileged: architecture, research, planning, and review are read-only; execution and verification receive only the access they need.

## Change expectations

- Update relevant documentation and template copies together when changing shared safety instructions or agent behavior.
- Preserve compatibility with existing provider and CLI defaults unless the task asks to change them.
- Do not add dependencies for changes that can use the current stack.
