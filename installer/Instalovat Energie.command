#!/bin/zsh
# Energie – instalátor na dvojklik. Stáhne install.sh z GitHubu a spustí ho.
# Co přesně install.sh dělá: https://github.com/vtalas/energie#co-instalátor-dělá-na-pozadí
setopt pipefail
INSTALL_URL="https://raw.githubusercontent.com/vtalas/energie/main/install.sh"
printf '\e]0;Instalace Energie\a'
clear
cat <<'TXT'
  Energie – instalace
  ───────────────────
  Instalátor teď:
    1. zkontroluje, že Mac splňuje požadavky (Apple Silicon, macOS 14+, 8 GB paměti, 10 GB místa),
    2. stáhne správce Pythonu uv a s ním Python 3.12,
    3. stáhne aplikaci Energie z github.com/vtalas/energie a nainstaluje její knihovny,
    4. stáhne jazykový model pro čtení faktur (asi 2,3 GB),
    5. vytvoří aplikaci ~/Applications/Energie.app a otevře ji.

  Vše jde do ~/Library/Application Support/Energie. Nic se neinstaluje systémově,
  heslo správce není potřeba. Poprvé to trvá 5 až 10 minut.

TXT
read -r "?  Pokračovat? Enter = ano, Ctrl+C = zrušit "
script="$(mktemp -t energie-install)"
if ! curl -fsSL "$INSTALL_URL" -o "$script"; then
  print -P "\n%F{red}✗%f Instalátor se nepodařilo stáhnout. Je Mac připojený k internetu?"
  read -r "?  Enter zavře okno. "
  exit 1
fi
zsh "$script"
result=$?
rm -f "$script"
echo
if (( result == 0 )); then read -r "?  Hotovo. Enter zavře okno. "; else read -r "?  Instalace selhala, viz výpis výše. Enter zavře okno. "; fi
exit $result
