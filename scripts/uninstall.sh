#!/bin/zsh
# Removes Energie: the launcher, the code and its Python environments.
#   --all  also settings, cache and reports (~/Library/Application Support/Energie).
# The invoice library folder is never touched.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$HOME/Library/Application Support/Energie"
APP="${ENERGIE_APP:-$HOME/Applications/Energie.app}"

pkill -f "$ROOT/.venv/bin/python -m energie.app" 2>/dev/null || true
pkill -f "$ROOT/.venv-docling/bin/docling-serve" 2>/dev/null || true  # installs from before 2026-12
rm -rf "$APP"
echo "odstraněno: $APP"
if [[ "${1:-}" == --all ]]; then
  rm -rf "$DATA"
  echo "odstraněno: $DATA (nastavení, cache, reporty)"
fi
if [[ "$ROOT" == "$DATA/app" || -d "$ROOT/.venv" && ! -d "$ROOT/.git" ]]; then
  rm -rf "$ROOT" "$DATA/bin"
  echo "odstraněno: $ROOT"
fi
echo "Knihovna s fakturami zůstala, kde byla."
