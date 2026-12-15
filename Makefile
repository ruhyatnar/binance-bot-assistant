.PHONY: format lint test check install-templates install-codex-skill

TEST ?= tests
REPO ?= $(HOME)/binance-bot.py

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

test:
	uv run pytest $(TEST)

check:
	uv run binance-assistant --check --repo "$(REPO)"

install-templates:
	./scripts/install_agy_templates.sh "$(REPO)"

install-codex-skill:
	./scripts/install_codex_skill.sh "$(REPO)"
