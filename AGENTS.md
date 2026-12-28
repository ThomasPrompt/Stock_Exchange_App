# Project Rules — Trading Matrix Pro & Portfolio YTD Tab

## Architecture & Packaging
- **Tech Stack:** Cross-platform desktop app built with Python (`ThreadingHTTPServer` + `pywebview`) and Vanilla RTL HTML/CSS/JS, packaged via PyInstaller (`TradingMatrixPro.spec`) for Windows (`.exe`) and macOS (`.dmg` Intel & Apple Silicon) in `.github/workflows/build.yml`. Do NOT introduce React, Vite, or Node.js build pipelines.
- **Zero Regression:** Keep the 4 original tabs, their routes in `server.py`, and their data files completely isolated from the `פיוס בנק ויומן YTD` tab.
- **Frozen Mode Safety:** Always ensure code runs cleanly when packaged with PyInstaller (`sys.stdout` / `sys.stderr` may be `None` on Windows) and resolve bundled assets via `sys._MEIPASS` / `app_paths.py`. Any new frontend file or Python dependency must be added to `requirements.txt` and `TradingMatrixPro.spec`.
- **100% Offline UI:** Never load chart libraries, fonts, or scripts from external CDNs.

## Personal Portfolio YTD Tab Rules
- **Privacy First:** Never add analytics, telemetry, cloud sync, or external API requests that transmit user transactions, holdings, or balances. All data lives strictly locally in `portfolio_ytd_state.json` (managed via `app_paths.py`) with JSON backup/restore and strict separation between demo data and real data.
- **Language & RTL:** All user-facing UI text must be Hebrew (`dir="rtl"`). Use `tabular-nums` for financial figures and never truncate Hebrew labels in charts or headers.
- **Math Purity:** Keep all financial formulas (`XIRR`, `TWR`, `Bank TWR Recovery`, `FX Attribution`, `FIFO`, `3 Lessons Engine`) strictly inside pure, UI-independent Python functions in `portfolio_ytd_engine.py`.
- **Portfolio Assumptions & FX:** Treat the portfolio as 100% USD-denominated by default when applying telescoping TWR recovery (`(1 + bankTwrILS) / (1 + rFX) - 1`), and guard/warn if ILS assets are ever added. Use multiplicative FX math only — never simple addition.
- **Bank CSV/Excel Compatibility:** Always preserve support for `UTF-8` and `Windows-1255` encodings for Hebrew CSVs, `.xlsx` via `openpyxl`, and HTML-disguised `.xls` exports from Israeli banks.
- **Tax Disclaimer:** Never present realized P&L estimates as official tax advice or a substitute for Israeli Form `867`.

## Verification Before Declaring Completion
- Whenever modifying calculation logic, CSV/Excel parsing, or server routes, run `pytest -v`.
- Whenever modifying any `.js` file (such as `portfolio_ytd.js`), run `node --check` on all `.js` files to prevent silent syntax errors.
- Do not push version tags (`v*`) until `checks` pass on `main`.
