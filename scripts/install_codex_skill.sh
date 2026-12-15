#!/usr/bin/env bash
set -euo pipefail

# Install the Codex skill into a target repository or the current user's Codex skill directory.
# Usage: install_codex_skill.sh [--dry-run] [--force] [--user | TARGET_REPO]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SKILL_SRC="$PKG_ROOT/templates/.agents/skills/binance-bot-codex"

DRY_RUN=false
FORCE=false
USER_SCOPE=false
TARGET_REPO=""

for arg in "$@"; do
  case "$arg" in
    --dry-run)
      DRY_RUN=true
      ;;
    --force)
      FORCE=true
      ;;
    --user)
      USER_SCOPE=true
      ;;
    -h|--help)
      echo "Usage: $0 [--dry-run] [--force] [--user | TARGET_REPO]"
      echo "Installs binance-bot-codex into TARGET_REPO/.agents/skills or \$HOME/.agents/skills."
      echo "Existing files are preserved unless --force is specified."
      exit 0
      ;;
    *)
      if [[ -n "$TARGET_REPO" ]]; then
        echo "ERROR: Only one target repository may be specified." >&2
        exit 2
      fi
      TARGET_REPO="$arg"
      ;;
  esac
done

if [[ "$USER_SCOPE" == "true" && -n "$TARGET_REPO" ]]; then
  echo "ERROR: --user cannot be combined with a target repository." >&2
  exit 2
fi

if [[ "$USER_SCOPE" == "true" ]]; then
  DEST="$HOME/.agents/skills/binance-bot-codex"
else
  TARGET_REPO="${TARGET_REPO:-${BINANCE_BOT_REPO:-$HOME/binance-bot.py}}"
  if [[ ! -d "$TARGET_REPO" ]]; then
    echo "ERROR: Target repository directory not found: $TARGET_REPO" >&2
    exit 1
  fi
  TARGET_REPO="$(cd "$TARGET_REPO" && pwd)"
  DEST="$TARGET_REPO/.agents/skills/binance-bot-codex"
fi

FILES=(
  "SKILL.md"
  "references/binance-bot-architecture.md"
  "scripts/verify_bot.sh"
)

if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] Would install Codex skill from $SKILL_SRC -> $DEST"
  for file in "${FILES[@]}"; do
    if [[ -e "$DEST/$file" && "$FORCE" != "true" ]]; then
      echo "[SKIP] Existing file would be preserved: $DEST/$file"
    else
      echo "[COPY] $SKILL_SRC/$file -> $DEST/$file"
    fi
  done
  exit 0
fi

mkdir -p "$DEST"
for file in "${FILES[@]}"; do
  if [[ -e "$DEST/$file" && "$FORCE" != "true" ]]; then
    echo "[SKIP] Preserving existing file: $DEST/$file"
    continue
  fi
  mkdir -p "$DEST/$(dirname "$file")"
  cp "$SKILL_SRC/$file" "$DEST/$file"
  echo "[COPY] Installed $DEST/$file"
done
chmod +x "$DEST/scripts/verify_bot.sh"

echo "Codex skill installed at $DEST"
