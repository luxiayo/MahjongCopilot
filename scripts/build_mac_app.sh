#!/bin/bash
# Build MahjongCopilot.app (macOS) via PyInstaller BUNDLE and pack a DMG.
# Usage: ./scripts/build_mac_app.sh
set -euo pipefail
cd "$(dirname "$0")/.."   # repo root

APP_NAME="MahjongCopilot"
VERSION=$(tr -d '[:space:]' < version)
DIST="dist"
APPDIR="$(pwd)/$DIST/$APP_NAME.app"   # absolute: smoke test execs it from another CWD
CONTENTS="$APPDIR/Contents"

echo "== 1/5 Generate app icon"
mkdir -p build
ICONSET="$(mktemp -d)/$APP_NAME.iconset"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
    sips -z $size $size resources/icon.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    dbl=$((size * 2))
    sips -z $dbl $dbl resources/icon.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o build/icon.icns

echo "== 2/5 PyInstaller build (BUNDLE)"
./venv/bin/pyinstaller MahjongCopilot-mac.spec --noconfirm

echo "== 3/5 Copy runtime data into Contents/"
mkdir -p "$CONTENTS/models" "$CONTENTS/resources" "$CONTENTS/custom" "$CONTENTS/libriichi3p" "$CONTENTS/liqi_proto"
cp resources/*.png "$CONTENTS/resources/"
cp custom/browser.yaml "$CONTENTS/custom/"
cp models/mortal.pth models/mortal_3p.pth "$CONTENTS/models/"
cp libriichi3p/libriichi3p-*.so "$CONTENTS/libriichi3p/"
cp liqi_proto/liqi.json liqi_proto/liqi.proto "$CONTENTS/liqi_proto/"
cp version "$CONTENTS/"

echo "== 4/5 Smoke test from a neutral CWD (simulates Finder double-click)"
TEST_DIR=$(mktemp -d)
( cd "$TEST_DIR" && "$APPDIR/Contents/MacOS/$APP_NAME" > "$TEST_DIR/out.log" 2>&1 & echo $! > "$TEST_DIR/pid" )
TEST_PID=$(cat "$TEST_DIR/pid")
# poll up to ~60s. Checkpoints are interaction-free: settings.json + pre-generated
# CA. Cert trust install may wait for a SecurityAgent confirmation dialog, which
# cannot render in headless runs, so "Created bot" is not a reliable gate here.
CA_FILE="$CONTENTS/mitm_config/mitmproxy-ca-cert.cer"
SETTINGS_FOUND=""
CA_OK=0
for i in $(seq 1 20); do
    sleep 3
    if ! kill -0 "$TEST_PID" 2>/dev/null; then
        echo "!! Smoke test FAILED - app exited, output:"; cat "$TEST_DIR/out.log"; exit 1
    fi
    [ -z "$SETTINGS_FOUND" ] && SETTINGS_FOUND=$(find "$APPDIR" -maxdepth 3 -name settings.json 2>/dev/null | head -1)
    if [ -n "$SETTINGS_FOUND" ] && [ -f "$CA_FILE" ]; then
        CA_OK=1; break
    fi
done
kill "$TEST_PID" 2>/dev/null || true
pkill -f "add-trusted-cert.*$APP_NAME" 2>/dev/null || true
if [ -z "$SETTINGS_FOUND" ]; then
    echo "!! settings.json was not created inside the .app"; exit 1
fi
if [ "$CA_OK" != "1" ]; then
    echo "!! mitmproxy CA was not generated"; exit 1
fi
echo "   smoke test OK: settings.json + CA generated, CWD-independent"

echo "== 4.5/5 Clean runtime artifacts from the test"
rm -rf "$CONTENTS/settings.json" "$CONTENTS/log" "$CONTENTS/mitm_config" "$CONTENTS/browser_data"

echo "== 5/5 Pack DMG"
hdiutil create -volname "$APP_NAME $VERSION" -srcfolder "$APPDIR" -ov -format UDZO \
    "$DIST/$APP_NAME-$VERSION-macOS.dmg"
echo "== Done: $DIST/$APP_NAME-$VERSION-macOS.dmg"
