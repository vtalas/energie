#!/bin/zsh
# Builds ~/Applications/Energie.app, a launcher for `python -m energie.app` from this checkout.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${1:-$HOME/Applications/Energie.app}"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Energie</string>
  <key>CFBundleDisplayName</key><string>Energie</string>
  <key>CFBundleIdentifier</key><string>local.energie</string>
  <key>CFBundleExecutable</key><string>Energie</string>
  <key>CFBundleIconFile</key><string>Energie</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

cat > "$APP/Contents/MacOS/Energie" <<SH
#!/bin/zsh
cd "$ROOT"
mkdir -p "\$HOME/Library/Logs"
exec "$ROOT/.venv/bin/python" -m energie.app >> "\$HOME/Library/Logs/Energie.log" 2>&1
SH
chmod +x "$APP/Contents/MacOS/Energie"

ICONSET="$(mktemp -d)/Energie.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$ROOT/energie/static/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) "$ROOT/energie/static/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Energie.icns"
touch "$APP"
echo "built $APP"
