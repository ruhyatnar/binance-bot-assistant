# `binance-bot.py` Architecture & Verification Reference

Use this quick reference to locate common ownership boundaries. Confirm current code and nested repository instructions before making changes.

## Module ownership

| Path | Ownership |
| :--- | :--- |
| `main.py` | Entrypoint, CLI commands (`doctor`, `preflight`), startup/shutdown wiring, loops, server launch |
| `core/config.py` | YAML/env loading and config validation |
| `core/executor.py` | Order & position lifecycle, stop/TP/trailing, reconciliation |
| `core/risk_manager.py` | Position sizing, notional/drawdown/loss-streak/cooldown guards, live arming gate |
| `core/paper_broker.py` | Local paper-trading simulator (independent of `exchange.testnet`) |
| `core/ws_client.py`, `core/rest_client.py`, `core/depth_manager.py` | Binance WebSocket API execution, REST fallback, market-data/depth/kline caches |
| `core/state.py`, `core/database.py`, `core/history_store.py`, `core/instance_lock.py` | Runtime state, SQLite WAL audit DB, single-instance lock |
| `core/rate_limiter.py`, `core/readiness.py`, `core/error_taxonomy.py`, `core/notifier.py`, `core/telegram_rpc.py` | Resilience, readiness, error classification, notifications & RPC |
| `strategy/` | Scanner, indicators, filters, pair screening, correlation, trade policy, drift monitoring, validation |
| `server/` | FastAPI control plane, token auth, rate limiting, AI analyst |
| `webui/` | Static HTML/CSS/ES-module JS; no build step |
| `scripts/` | Setup wizard, doctor, preflight probes, environment drift, key generation, backtest, watchdog, research |
| `config/` | `config.example.yaml` is the tracked safe template; `config.yaml` is local runtime config |
| `tests/` | Backend tests and isolated Playwright E2E specs |

## Critical trading and security invariants

1. `exchange.testnet` selects Binance Testnet vs Mainnet; `risk.paper_trading` selects local paper simulation vs real exchange orders. Never treat one as implying the other.
2. `armed_for_live_orders` stays `false` in `config/config.example.yaml`, setup wizards, and tests. Never relax hard risk limits to force entries.
3. Never read, log, edit, or commit `.env`, `keys/`, `*.pem`, `*.key`, `config/config.yaml`, audit database files, or `BOT_ADMIN_TOKEN`.
4. Preserve chronological train/test splits and prevent look-ahead bias in backtesting and strategy validation.
5. Run Playwright E2E only against an isolated disposable instance configured through `BOT_E2E_URL`, never a live bot.

## Standard verification suite

Run from the target repository root. The installed script is also available at `$HOME/.agents/skills/binance-bot-codex/scripts/verify_bot.sh` for user-scoped installation.

```bash
# Fast local checks (compileall + env drift + read-only doctor + JS syntax)
bash "$HOME/.agents/skills/binance-bot-codex/scripts/verify_bot.sh" --fast

# Targeted pytest + fast checks
bash "$HOME/.agents/skills/binance-bot-codex/scripts/verify_bot.sh" tests/test_risk_manager_enhancements.py

# Full verification (fast checks + entire pytest suite)
bash "$HOME/.agents/skills/binance-bot-codex/scripts/verify_bot.sh"
```
