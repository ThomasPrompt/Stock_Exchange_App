#!/usr/bin/env bash
# =============================================================================
# Trading Matrix Pro — Automated macOS Build Script (PyInstaller .app + .dmg)
# Supports both Apple Silicon (arm64) and Intel (x86_64) runners natively.
# Output: dist/installers/TradingMatrixPro-macOS-<arch>.dmg
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT"

ARCH_RAW="$(uname -m)"
if [ "$ARCH_RAW" = "arm64" ]; then
    ARCH_LABEL="AppleSilicon-arm64"
else
    ARCH_LABEL="Intel-x86_64"
fi

echo "=== [1/5] Preparing Isolated Build Environment ($ARCH_LABEL) ==="
PYTHON_BIN="${PYTHON_BIN:-python3}"
if [ ! -x ".build-venv/bin/python" ]; then
    "$PYTHON_BIN" -m venv .build-venv
fi

./.build-venv/bin/python -m pip install --upgrade pip wheel
./.build-venv/bin/python -m pip install -r requirements.txt "pyinstaller>=6.10.0"

echo "=== [2/5] Vendoring Frontend Assets ==="
./.build-venv/bin/python packaging/fetch_vendor_assets.py

echo "=== [3/5] Building macOS .app Bundle with PyInstaller ==="
rm -rf build "dist/Trading Matrix Pro.app" "dist/TradingMatrixPro"
./.build-venv/bin/python -m PyInstaller --clean --noconfirm TradingMatrixPro.spec

APP_BUNDLE="dist/Trading Matrix Pro.app"
if [ ! -d "$APP_BUNDLE" ]; then
    echo "ERROR: $APP_BUNDLE was not created by PyInstaller."
    exit 1
fi

echo "=== [4/5] Code Signing .app Bundle ==="
if [ -n "${APPLE_CODESIGN_IDENTITY:-}" ]; then
    echo "Signing with Developer ID: $APPLE_CODESIGN_IDENTITY"
    codesign --force --deep --options runtime --timestamp --sign "$APPLE_CODESIGN_IDENTITY" "$APP_BUNDLE"
else
    echo "Applying ad-hoc signature (required for Apple Silicon execution without paid certificate)..."
    codesign --force --deep --sign - "$APP_BUNDLE"
fi

echo "=== [5/5] Packaging macOS .dmg Installer ==="
mkdir -p dist/installers
DMG_NAME="TradingMatrixPro-macOS-${ARCH_LABEL}.dmg"
DMG_PATH="dist/installers/${DMG_NAME}"
rm -f "$DMG_PATH"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT
cp -R "$APP_BUNDLE" "$STAGE_DIR/"

if command -v create-dmg &>/dev/null; then
    EXTRA_DMG_ARGS=()
    if [ "${CI:-}" = "true" ]; then
        EXTRA_DMG_ARGS+=("--skip-jenkins")
    fi
    create-dmg \
        "${EXTRA_DMG_ARGS[@]}" \
        --volname "Trading Matrix Pro" \
        --volicon "packaging/assets/icon.icns" \
        --window-pos 200 120 \
        --window-size 660 400 \
        --icon-size 110 \
        --icon "Trading Matrix Pro.app" 180 185 \
        --hide-extension "Trading Matrix Pro.app" \
        --app-drop-link 480 185 \
        --no-internet-enable \
        "$DMG_PATH" \
        "$STAGE_DIR" || {
            echo "create-dmg UI layout fallback (headless CI): using hdiutil..."
            rm -f "$DMG_PATH"
            ln -sf /Applications "$STAGE_DIR/Applications"
            hdiutil create -volname "Trading Matrix Pro" -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_PATH"
        }
else
    ln -sf /Applications "$STAGE_DIR/Applications"
    hdiutil create -volname "Trading Matrix Pro" -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_PATH"
fi

# Optional Apple Notarization when credentials are configured in CI secrets
if [ -n "${APPLE_CODESIGN_IDENTITY:-}" ] && [ -n "${APPLE_ID:-}" ] && [ -n "${APPLE_APP_SPECIFIC_PASSWORD:-}" ] && [ -n "${APPLE_TEAM_ID:-}" ]; then
    echo "=== Submitting DMG for Apple Notarization ==="
    xcrun notarytool submit "$DMG_PATH" \
        --apple-id "$APPLE_ID" \
        --password "$APPLE_APP_SPECIFIC_PASSWORD" \
        --team-id "$APPLE_TEAM_ID" \
        --wait
    xcrun stapler staple "$DMG_PATH"
fi

ls -lh "$DMG_PATH"
echo "=== SUCCESS: Built $DMG_PATH ==="
