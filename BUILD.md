# Building & Releasing Trading Matrix Pro

This guide explains how to build the standalone **Windows (`.exe`)** and **macOS (`.dmg` for Apple Silicon & Intel)** installers locally, how to publish automated cloud releases via GitHub Actions, and how code signing / OS security prompts work.

---

## 1. Where User Data & Logs Are Stored

Installed builds never write inside the application installation folder (`Program Files` or `/Applications`). All user data, caches, and logs live in standard OS user directories and survive upgrades:

| OS | User Settings & Journals (`watchlist`, `thesis_journal`, `ai_config`, `cashflow`, `trades`) | Caches (`scanner`, `news`, `congress`, `yfinance`) | Application Logs |
| :--- | :--- | :--- | :--- |
| **Windows** | `%LOCALAPPDATA%\TradingMatrixPro\data\` | `%LOCALAPPDATA%\TradingMatrixPro\cache\` | `%LOCALAPPDATA%\TradingMatrixPro\logs\trading_matrix.log` |
| **macOS** | `~/Library/Application Support/TradingMatrixPro/` | `~/Library/Caches/TradingMatrixPro/` | `~/Library/Logs/TradingMatrixPro/trading_matrix.log` |

---

## 2. Automated Cloud Builds & Releases (Recommended)

You do **not** need a Windows PC and a Mac to build installers. Pushing to GitHub automatically compiles all three native installers via [.github/workflows/build.yml](.github/workflows/build.yml):

1. **`TradingMatrixPro-Setup-Windows-x64.exe`** (Windows 10/11 64-bit installer with Start Menu & Desktop shortcuts + uninstaller)
2. **`TradingMatrixPro-macOS-AppleSilicon-arm64.dmg`** (macOS M1/M2/M3/M4 native `.dmg`)
3. **`TradingMatrixPro-macOS-Intel-x86_64.dmg`** (macOS Intel `.dmg`)

### Downloading Build Artifacts (Every Commit or Manual Run)
1. Push your repository to GitHub.
2. Open the **Actions** tab $\rightarrow$ **Build Cross-Platform Installers** (you can also click **Run workflow** manually anytime).
3. Scroll to **Artifacts** at the bottom of the completed run to download the `.exe` and `.dmg` installers.

### Publishing an Official Release
Tag any commit with `v*` and push the tag:
```bash
git tag v2.0.0
git push origin v2.0.0
```
GitHub Actions will automatically build all three installers, verify smoke tests on Windows and macOS, compute `SHA256SUMS.txt`, and publish a **GitHub Release** with the downloadable `.exe` and `.dmg` files attached.

---

## 3. Running Local Builds

### Windows Local Build (`.exe`)
**Prerequisites:**
- [Python 3.11 or 3.12 (64-bit)](https://www.python.org/downloads/)
- [Inno Setup 6](https://jrsoftware.org/isdl.php) (`winget install JRSoftware.InnoSetup`)

**Build command (PowerShell):**
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1
```
**Output:** `dist\installers\TradingMatrixPro-Setup-Windows-x64.exe`

---

### macOS Local Build (`.dmg`)
**Prerequisites:**
- Python 3.11 or 3.12 (`brew install python@3.12` or python.org installer)
- Optional (for styled DMG layout): `brew install create-dmg` (falls back automatically to macOS built-in `hdiutil` if omitted)

**Build command (Terminal):**
```bash
chmod +x packaging/macos/build_macos.sh
./packaging/macos/build_macos.sh
```
**Output:** `dist/installers/TradingMatrixPro-macOS-AppleSilicon-arm64.dmg` (on M-series Macs) or `dist/installers/TradingMatrixPro-macOS-Intel-x86_64.dmg` (on Intel Macs).

---

## 4. Code Signing, Windows SmartScreen & macOS Gatekeeper

By default, builds succeed out of the box **without** paid certificates (macOS builds apply an ad-hoc `codesign --sign -` signature so Apple Silicon runs the app binary). When distributing unsigned builds to external end users, Windows and macOS show a one-time first-launch warning.

### A. Instructions for End Users (Unsigned Builds)

- **Windows (Microsoft Defender SmartScreen — *"Windows protected your PC"*):**
  1. Click **More info** (*מידע נוסף*).
  2. Click **Run anyway** (*הפעל בכל זאת*).
  *(Because the installer uses `PrivilegesRequired=lowest`, standard users do not even need Administrator UAC credentials to install.)*

- **macOS (Gatekeeper — *"Apple could not verify Trading Matrix Pro"*):**
  1. Drag **Trading Matrix Pro** into **Applications** as usual.
  2. On first launch: **Right-click (or Control-click)** `Trading Matrix Pro` in `/Applications` $\rightarrow$ click **Open** (on macOS Sequoia 15+, if blocked, open **System Settings $\rightarrow$ Privacy & Security**, scroll down, and click **Open Anyway**).
  3. Every launch after the first opens immediately with a normal double-click.

### B. Enabling Full Trusted Code Signing (Zero Warnings)

The build scripts and GitHub Actions workflow already include hooks for official certificates whenever you are ready to add them:

- **macOS (Apple Developer Program — \$99/year):**
  Add these repository secrets in GitHub (**Settings $\rightarrow$ Secrets and variables $\rightarrow$ Actions**):
  - `APPLE_CODESIGN_IDENTITY`: e.g., `Developer ID Application: Your Name (TEAMID)` (after importing your Developer ID `.p12` into the runner keychain)
  - `APPLE_ID`: Your Apple ID email
  - `APPLE_APP_SPECIFIC_PASSWORD`: App-specific password from `appleid.apple.com`
  - `APPLE_TEAM_ID`: Your 10-character Apple Team ID  
  `build_macos.sh` will automatically sign with Hardened Runtime, notarize via `xcrun notarytool`, and staple the ticket to the `.dmg`.

- **Windows (OV / EV Authenticode Certificate or Azure Trusted Signing):**
  Set `WINDOWS_PFX_PATH` and `WINDOWS_PFX_PASSWORD` before running `build_windows.ps1` (or integrate `azure/trusted-signing-action` in `build.yml`) to sign both `TradingMatrixPro.exe` and `TradingMatrixPro-Setup-Windows-x64.exe` with SHA-256 + DigiCert timestamping.
