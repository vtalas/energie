#!/bin/zsh
# Builds dist/Energie-instalator.zip (keeps the executable bit, which a plain download of the .command loses).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/dist"
rm -f "$ROOT/dist/Energie-instalator.zip"
ditto -c -k --norsrc "$ROOT/installer/Instalovat Energie.command" "$ROOT/dist/Energie-instalator.zip"
echo "$ROOT/dist/Energie-instalator.zip"
