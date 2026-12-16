#!/usr/bin/env bash
# Symlink swarm-it into the global skill dirs of Claude Code and OpenCode.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
SKILL="$ROOT/.claude/skills/swarm-it"
[ -f "$SKILL/SKILL.md" ] || { echo "missing $SKILL/SKILL.md" >&2; exit 1; }

for dest in "$HOME/.claude/skills/swarm-it" "$HOME/.config/opencode/skills/swarm-it"; do
  mkdir -p "$(dirname "$dest")"
  if [ -e "$dest" ] && [ ! -L "$dest" ]; then
    echo "skip (exists and is not a symlink): $dest"
    continue
  fi
  ln -sfn "$SKILL" "$dest"
  echo "linked $dest -> $SKILL"
done
echo "Done. Claude Code: /swarm-it <goal>   OpenCode: ask 'swarm it: <goal>'"
