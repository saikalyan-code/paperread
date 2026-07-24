#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v codegraph >/dev/null 2>&1; then
  if command -v npm >/dev/null 2>&1; then
    npm install
    export PATH="$ROOT/node_modules/.bin:$PATH"
  else
    echo "Install Node.js 20+, then: npm install -g @colbymchenry/codegraph" >&2
    exit 1
  fi
fi

codegraph init
echo "CodeGraph ready. Restart Cursor to load .cursor/mcp.json (paperread + codegraph)."
