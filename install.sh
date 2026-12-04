#!/bin/zsh
# Energie installer. Run it again to update.
#
#   curl -fsSL https://raw.githubusercontent.com/vtalas/energie/main/install.sh | zsh
#
# Needs nothing preinstalled: Python comes through uv, which is downloaded into the app folder.
# Environment overrides (mostly for testing):
#   ENERGIE_SOURCE=<git checkout>  install the committed state of a local checkout instead of GitHub
#   ENERGIE_PREFIX=<dir>           where the code and Python environments go
#   ENERGIE_APP=<path.app>         where the launcher goes (default ~/Applications/Energie.app)
#   ENERGIE_SKIP_MODELS=1          do not download the language model now (it downloads on first use)
#   ENERGIE_NO_OPEN=1              do not open the app at the end
#
# --claude (or ENERGIE_MODE=remote; --remote is the older name): only the app, without the local model and docling.
# Invoices are then read by Claude (API key in the app's Settings) or other remote services. Works on Intel Macs.
#   curl -fsSL https://raw.githubusercontent.com/vtalas/energie/main/install.sh | zsh -s -- --claude
set -euo pipefail

REPO="vtalas/energie"
BRANCH="${ENERGIE_BRANCH:-main}"
DATA="$HOME/Library/Application Support/Energie"
PREFIX="${ENERGIE_PREFIX:-$DATA/app}"
APP="${ENERGIE_APP:-$HOME/Applications/Energie.app}"
PYTHON_VERSION=3.12
MODEL="mlx-community/Qwen3-4B-Instruct-2507-4bit"
MODE="${ENERGIE_MODE:-local}"
[[ "${1:-}" == --remote || "${1:-}" == --claude ]] && MODE=remote

step() { print -P "\n%F{blue}==>%f %B$1%b" }
note() { print -P "    $1" }
fail() { print -P "\n%F{red}✗%f $1" >&2; exit 1 }

# 1. Requirements
step "Kontroluji požadavky"
[[ "$(uname -s)" == Darwin ]] || fail "Energie běží jen na macOS."
macos=$(sw_vers -productVersion)
(( ${macos%%.*} >= 14 )) || fail "Je potřeba macOS 14 Sonoma nebo novější, tento Mac má $macos."
mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
mkdir -p "$PREFIX"
free_gb=$(df -g "$PREFIX" | awk 'NR==2 {print $4}')
if [[ $MODE == remote ]]; then
  (( free_gb >= 2 )) || fail "Je potřeba aspoň 2 GB volného místa, volno je $free_gb GB."
  note "macOS $macos · $(uname -m) · varianta bez lokálního modelu, faktury čte Claude (--claude)"
else
  [[ "$(uname -m)" == arm64 ]] || fail "Lokální model (MLX) potřebuje Mac s Apple Silicon (M1 a novější).
  Na tomto Macu jde nainstalovat varianta, kde faktury čte Claude:
  curl -fsSL https://raw.githubusercontent.com/$REPO/main/install.sh | zsh -s -- --claude"
  (( mem_gb >= 8 )) || fail "Lokální model potřebuje aspoň 8 GB paměti, tento Mac má $mem_gb GB. Zkuste variantu --claude."
  installed=0; [[ -x "$PREFIX/.venv-docling/bin/docling-serve" ]] && installed=1
  (( installed || free_gb >= 10 )) || fail "Je potřeba aspoň 10 GB volného místa, volno je $free_gb GB."
  note "macOS $macos · Apple Silicon · $mem_gb GB paměti · $free_gb GB volného místa"
  (( mem_gb >= 16 )) || note "%F{yellow}S $mem_gb GB paměti bude čtení faktur pomalejší.%f"
fi

# 2. uv (Python and package manager)
UV="$(command -v uv || true)"
if [[ -z "$UV" ]]; then
  UV="$DATA/bin/uv"
  if [[ ! -x "$UV" ]]; then
    step "Stahuji uv"
    mkdir -p "$DATA/bin"
    curl -LsSf https://astral.sh/uv/install.sh |
      env UV_INSTALL_DIR="$DATA/bin" UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh >/dev/null
  fi
fi
note "$("$UV" --version)"

# 3. Code
step "Stahuji Energie"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/src"
if [[ -n "${ENERGIE_SOURCE:-}" ]]; then
  git -C "$ENERGIE_SOURCE" archive HEAD | tar -x -C "$tmp/src"
  note "z $ENERGIE_SOURCE ($(git -C "$ENERGIE_SOURCE" rev-parse --short HEAD))"
else
  curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" | tar -xz -C "$tmp/src" --strip-components 1
  note "z github.com/$REPO ($BRANCH)"
fi
rsync -a --delete --exclude .venv --exclude .venv-docling "$tmp/src/" "$PREFIX/"

# 4. Python environments: the app and docling-serve live apart, their dependencies would clash
if [[ $MODE == remote ]]; then step "Instaluji Python a knihovny"; else step "Instaluji Python a knihovny (poprvé to trvá pár minut, stahuje se asi 2,5 GB)"; fi
"$UV" venv --quiet --allow-existing --python "$PYTHON_VERSION" "$PREFIX/.venv"
"$UV" pip install --quiet --python "$PREFIX/.venv/bin/python" -r "$PREFIX/requirements.txt"
note "aplikace ✓"
if [[ $MODE != remote ]]; then
"$UV" pip install --quiet --python "$PREFIX/.venv/bin/python" -r "$PREFIX/requirements-local.txt"
note "lokální model (MLX) ✓"
"$UV" venv --quiet --allow-existing --python "$PYTHON_VERSION" "$PREFIX/.venv-docling"
"$UV" pip install --quiet --python "$PREFIX/.venv-docling/bin/python" -r "$PREFIX/requirements-docling.txt"
note "docling-serve ✓"
fi

# 5. Language model, so that the first invoice does not wait for a 2.3 GB download
if [[ $MODE != remote && "${ENERGIE_SKIP_MODELS:-}" != 1 ]]; then
  step "Stahuji jazykový model ($MODEL, asi 2,3 GB)"
  "$PREFIX/.venv/bin/python" -c "from huggingface_hub import snapshot_download; snapshot_download('$MODEL')" 2>/dev/null
  note "model ✓"
fi

# 6. Launcher
step "Vytvářím aplikaci"
"$PREFIX/scripts/make_app.sh" "$APP" >/dev/null
note "$APP"

print -P "\n%F{green}✓%f %BEnergie je nainstalovaná.%b Spustíte ji ze Spotlightu nebo ze složky Aplikace ve vaší domovské složce."
[[ $MODE == remote ]] && note "%F{yellow}Aplikace se při prvním spuštění zeptá na API klíč pro Claude (console.anthropic.com).%f"
note "Aktualizace: spusťte tento instalátor znovu. Odinstalace: \"$PREFIX/scripts/uninstall.sh\""
[[ "${ENERGIE_NO_OPEN:-}" == 1 ]] || open "$APP"
