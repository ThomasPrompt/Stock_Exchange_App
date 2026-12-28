# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Build Specification for Trading Matrix Pro (Windows .exe & macOS .app)
=================================================================================
Run via:
  pyinstaller --clean --noconfirm TradingMatrixPro.spec
"""

import os
import sys
from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT_DIR = os.path.abspath(SPECPATH)

datas = []
binaries = []
hiddenimports = [
    "app_paths",
    "ai_provider",
    "capital_and_cashflow",
    "congress_tracker",
    "hedge_fund_engine",
    "multi_agent_analyzer",
    "render_report",
    "scanner",
    "thesis_tracker",
    "trade_postmortem",
    "portfolio_ytd_engine",
    "portfolio_ytd_store",
    "portfolio_ytd_api",
    "dashboard.server",
]

# 1. Bundle default ai_config.json seed template
ai_cfg = os.path.join(ROOT_DIR, "ai_config.json")
if os.path.isfile(ai_cfg):
    datas.append((ai_cfg, "."))

# 2. Bundle dashboard static UI & seed JSON files (excluding any ephemeral *_cache.json)
dashboard_dir = os.path.join(ROOT_DIR, "dashboard")
for fname in sorted(os.listdir(dashboard_dir)):
    if fname.endswith("_cache.json") or fname.endswith(".pyc") or fname == "__pycache__":
        continue
    if fname.endswith((".html", ".css", ".js", ".json", ".svg", ".png", ".ico")):
        datas.append((os.path.join(dashboard_dir, fname), "dashboard"))

# 3. Bundle ONLY runtime-used .md and .txt framework documents (~70 KB; excludes ~24 MB unused PDFs/Pages)
docs_dir = os.path.join(ROOT_DIR, "trading information documents")
if os.path.isdir(docs_dir):
    for fname in sorted(os.listdir(docs_dir)):
        if fname.endswith((".md", ".txt")):
            datas.append((os.path.join(docs_dir, fname), "trading information documents"))

# 4. Collect critical cross-platform runtime packages (tzdata for Windows ZoneInfo, certifi CA roots, pywebview)
for pkg in ("tzdata", "certifi"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

for full_pkg in ("webview", "yfinance", "curl_cffi", "openpyxl"):
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(full_pkg)
        datas += pkg_datas
        binaries += pkg_bins
        hiddenimports += pkg_hidden
    except Exception:
        pass

if sys.platform == "win32":
    for win_pkg in ("clr_loader", "pythonnet"):
        try:
            p_datas, p_bins, p_hidden = collect_all(win_pkg)
            datas += p_datas
            binaries += p_bins
            hiddenimports += p_hidden
        except Exception:
            pass

icon_win = os.path.join(ROOT_DIR, "packaging", "assets", "icon.ico")
icon_mac = os.path.join(ROOT_DIR, "packaging", "assets", "icon.icns")
win_version_file = os.path.join(ROOT_DIR, "packaging", "windows", "file_version_info.txt")

a = Analysis(
    [os.path.join(ROOT_DIR, "desktop_app.py")],
    pathex=[ROOT_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=list(dict.fromkeys(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "IPython", "matplotlib", "scipy", "notebook", "jupyter"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TradingMatrixPro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=os.environ.get("APPLE_CODESIGN_IDENTITY") or None,
    entitlements_file=None,
    icon=icon_win if sys.platform == "win32" else (icon_mac if sys.platform == "darwin" else None),
    version=win_version_file if (sys.platform == "win32" and os.path.isfile(win_version_file)) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TradingMatrixPro",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Trading Matrix Pro.app",
        icon=icon_mac,
        bundle_identifier="com.tradingmatrix.pro",
        info_plist={
            "CFBundleName": "Trading Matrix Pro",
            "CFBundleDisplayName": "Trading Matrix Pro",
            "CFBundleIdentifier": "com.tradingmatrix.pro",
            "CFBundleVersion": "2.0.0",
            "CFBundleShortVersionString": "2.0.0",
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSPrincipalClass": "NSApplication",
            "NSAppTransportSecurity": {
                "NSAllowsLocalNetworking": True,
            },
        },
    )
