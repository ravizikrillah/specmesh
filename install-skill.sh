#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="$SCRIPT_DIR/skills/specmesh/SKILL.md"

TARGETS=(
  "${HOME}/.agents/skills/specmesh"
  "${HOME}/.gemini/antigravity-cli/skills/specmesh"
  "${HOME}/.claude/skills/specmesh"
)

for dir in "${TARGETS[@]}"; do
  parent="$(dirname "$dir")"
  if [[ -d "$(dirname "$parent")" || "$dir" == "${HOME}/.agents/skills/specmesh" ]]; then
    mkdir -p "$dir"
    cp "$SKILL_SRC" "$dir/SKILL.md"
    echo "Installed specmesh skill -> $dir/SKILL.md"
  fi
done
