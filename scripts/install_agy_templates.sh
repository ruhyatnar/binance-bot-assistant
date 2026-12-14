#!/usr/bin/env bash
set -euo pipefail

# Install the 6 custom agy agents and the binance-bot-multiagent skill into a binance-bot.py checkout.
# Usage:
#   ./scripts/install_agy_templates.sh [--dry-run] [TARGET_REPO]
#
# Defaults to ${BINANCE_BOT_REPO:-$HOME/binance-bot.py}.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TEMPLATE_ROOT="$PKG_ROOT/templates/.agents"

DRY_RUN=false
TARGET_REPO=""

for arg in "$@"; do
  case "$arg" in
    --dry-run)
      DRY_RUN=true
      ;;
    -h|--help)
      echo "Usage: $0 [--dry-run] [TARGET_REPO]"
      echo "Installs .agents/agents/bot-*.md and .agents/skills/binance-bot-multiagent/ into TARGET_REPO."
      exit 0
      ;;
    *)
      TARGET_REPO="$arg"
      ;;
  esac
done

TARGET_REPO="${TARGET_REPO:-${BINANCE_BOT_REPO:-$HOME/binance-bot.py}}"

if [[ ! -d "$TARGET_REPO" ]]; then
  echo "ERROR: Target repository directory not found: $TARGET_REPO" >&2
  exit 1
fi

AGENTS_SRC="$TEMPLATE_ROOT/agents"
SKILL_SRC="$TEMPLATE_ROOT/skills/binance-bot-multiagent"
AGENTS_DST="$TARGET_REPO/.agents/agents"
SKILL_DST="$TARGET_REPO/.agents/skills/binance-bot-multiagent"

if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] Would copy agents from $AGENTS_SRC -> $AGENTS_DST"
  ls -1 "$AGENTS_SRC"
  echo "[DRY-RUN] Would copy skill from $SKILL_SRC -> $SKILL_DST"
  find "$SKILL_SRC" -type f | sort
  exit 0
fi

mkdir -p "$AGENTS_DST" "$SKILL_DST/references" "$SKILL_DST/scripts"

cp "$AGENTS_SRC"/bot-*.md "$AGENTS_DST/"
cp "$SKILL_SRC/SKILL.md" "$SKILL_DST/SKILL.md"
cp "$SKILL_SRC/references/binance-bot-architecture.md" "$SKILL_DST/references/binance-bot-architecture.md"
cp "$SKILL_SRC/scripts/verify_bot.sh" "$SKILL_DST/scripts/verify_bot.sh"
chmod +x "$SKILL_DST/scripts/verify_bot.sh"

echo "Installed 6 custom agy agents -> $AGENTS_DST"
echo "Installed skill binance-bot-multiagent -> $SKILL_DST"
echo "Verify with: cd \"$TARGET_REPO\" && agy agents"
