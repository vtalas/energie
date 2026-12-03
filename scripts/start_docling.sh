#!/bin/zsh
# Starts docling-serve on 127.0.0.1:5002 in the background (no API key, local only).
# DOCLING_VENV: virtualenv with docling-serve installed (default: .venv-docling in this repo).
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${DOCLING_VENV:-$ROOT/.venv-docling}"
LOG="$HOME/Library/Logs/docling-serve.log"
if [ ! -x "$VENV/bin/docling-serve" ]; then
  echo "docling-serve not found in $VENV; install it: python3 -m venv $VENV && $VENV/bin/pip install docling-serve" >&2
  exit 1
fi
mkdir -p "$(dirname "$LOG")"
export DOCLING_SERVE_MAX_SYNC_WAIT=900
nohup "$VENV/bin/docling-serve" run --host 127.0.0.1 --port 5002 > "$LOG" 2>&1 &
echo "docling-serve started, pid $!, log $LOG"
