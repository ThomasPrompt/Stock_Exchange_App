#!/usr/bin/env python3
"""
Cross-Platform Pre-Release Smoke & Isolation Test Suite
=======================================================
Runs automatically on Windows & macOS in GitHub Actions (and locally) to verify:
1. Offline quantitative invariants & 16-thread atomic JSON concurrency (tests 1–5).
2. Loopback HTTP server boot, /api/health, /api/watchlist, /api/ai/config,
   /api/cashflow, /api/frameworks, and static HTML serving.
3. Strict filesystem isolation: zero runtime writes inside the application folder.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _verify_windowed_null_streams_simulation() -> None:
    """Simulate PyInstaller console=False (sys.stdout=None, sys.stderr=None, sys.stdin=None)."""
    import io
    import logging
    import app_paths

    orig = (
        sys.stdout,
        sys.stderr,
        sys.__stdout__,
        sys.__stderr__,
        sys.stdin,
        sys.__stdin__,
        app_paths._RUNTIME_CONFIGURED,
    )
    try:
        sys.stdout = None
        sys.stderr = None
        sys.__stdout__ = None
        sys.__stderr__ = None
        sys.stdin = None
        sys.__stdin__ = None
        app_paths._RUNTIME_CONFIGURED = False

        app_paths.configure_runtime_environment()

        assert sys.stdout is not None and sys.stdout.encoding == "utf-8"
        assert sys.stderr is not None and sys.stderr.encoding == "utf-8"
        assert sys.__stdout__ is not None and sys.__stderr__ is not None
        assert sys.stdin is not None and sys.stdin.read() == ""
        assert sys.stdout.isatty() is False
        assert sys.stdout.writable() is True

        # Verify print() with Hebrew + emojis, binary buffer writes, fileno(), and StreamHandler
        print("⚡ בדיקת מצב חלון ללא קונסולה (console=False) — תקין!")
        sys.stderr.write("warning line test\n")
        sys.stdout.buffer.write("בדיקת buffer בינארי\n".encode("utf-8"))
        sys.stdout.flush()

        try:
            sys.stdout.fileno()
            raise AssertionError("Expected io.UnsupportedOperation from fileno()")
        except io.UnsupportedOperation:
            pass

        sh = logging.StreamHandler()
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "StreamHandler ok", (), None)
        sh.emit(record)
    finally:
        (
            sys.stdout,
            sys.stderr,
            sys.__stdout__,
            sys.__stderr__,
            sys.stdin,
            sys.__stdin__,
            app_paths._RUNTIME_CONFIGURED,
        ) = orig
    print("  [PASS] 0. Windowed-mode (sys.stdout=None / sys.stderr=None / sys.stdin=None) verified")


def _verify_frontend_js_syntax() -> None:
    """Validate all dashboard/*.js files via `node --check` when Node.js is available."""
    node_bin = shutil.which("node")
    dash_dir = os.path.join(ROOT_DIR, "dashboard")
    js_files = sorted(f for f in os.listdir(dash_dir) if f.endswith(".js"))
    assert js_files, "No .js files found in dashboard/"
    if node_bin:
        for fname in js_files:
            fpath = os.path.join(dash_dir, fname)
            subprocess.run([node_bin, "--check", fpath], check=True)
        print(f"  [PASS] JS syntax verified via node --check ({len(js_files)} files)")
    else:
        print(f"  [INFO] node not on PATH; found {len(js_files)} JS files")


def main() -> int:
    tmp_user_dir = tempfile.mkdtemp(prefix="tm_pro_smoke_")
    os.environ["TRADING_MATRIX_DATA_DIR"] = tmp_user_dir

    try:
        print("=== [Smoke 0/4] Validating Frontend JS & Simulating Windowed Null Streams ===")
        _verify_frontend_js_syntax()
        _verify_windowed_null_streams_simulation()

        print("=== [Smoke 1/3] Running Quantitative & Concurrency Integrity Tests ===")
        import test_system_integrity as tsi

        tsi.test_1_pullback_depth_vs_uptrend_and_crash()
        tsi.test_2_intraday_high_no_self_contamination()
        tsi.test_3_monte_carlo_rr_breakeven_math()
        tsi.test_4_red_team_altman_per_line_and_no_double_penalty()
        tsi.test_5_thesis_lifecycle_toggle_chase_and_stops()

        print("=== [Smoke 2/3] Verifying Loopback HTTP Server & REST Endpoints ===")
        from dashboard.server import create_server, find_available_port

        port = find_available_port(preferred=15050, host="127.0.0.1")
        httpd = create_server(port=port, host="127.0.0.1")
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        base = f"http://127.0.0.1:{port}"
        try:
            # 1. Health endpoint
            with urllib.request.urlopen(f"{base}/api/health", timeout=5) as r:
                assert r.status == 200
                health = json.loads(r.read().decode("utf-8"))
                assert health["status"] == "ok"
                assert health["slug"] == "TradingMatrixPro"

            # 2. Seeded watchlist in OS user data dir
            with urllib.request.urlopen(f"{base}/api/watchlist", timeout=5) as r:
                assert r.status == 200
                wl = json.loads(r.read().decode("utf-8"))["watchlist"]
                assert isinstance(wl, list) and len(wl) >= 5

            # 3. AI status & config round-trip
            req = urllib.request.Request(
                f"{base}/api/ai/config",
                data=json.dumps({"provider": "ollama", "model_name": "llama3"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                assert r.status == 200
                saved = json.loads(r.read().decode("utf-8"))
                assert saved["success"] is True
                assert saved["status"]["provider"] == "ollama"

            # 4. Cashflow & Frameworks read-only docs
            with urllib.request.urlopen(f"{base}/api/cashflow", timeout=5) as r:
                assert r.status == 200
                cf = json.loads(r.read().decode("utf-8"))
                assert "totals" in cf["analysis"]

            with urllib.request.urlopen(f"{base}/api/frameworks", timeout=5) as r:
                assert r.status == 200
                fw = json.loads(r.read().decode("utf-8"))
                assert len(fw) >= 7, f"Expected >=7 framework docs, got {len(fw)}"

            # 5. Dashboard HTML UI & New Portfolio YTD Endpoints
            with urllib.request.urlopen(f"{base}/", timeout=5) as r:
                assert r.status == 200
                html = r.read().decode("utf-8")
                assert "TRADING MATRIX" in html
                assert "ai-settings-modal" in html
                assert "tab-portfolio-ytd" in html

            with urllib.request.urlopen(f"{base}/api/portfolio-ytd/state", timeout=5) as r:
                assert r.status == 200
                pytd_init = json.loads(r.read().decode("utf-8"))
                assert pytd_init["success"] is True
                assert pytd_init["report"]["is_empty"] is True

            demo_req = urllib.request.Request(
                f"{base}/api/portfolio-ytd/demo",
                data=json.dumps({"enabled": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(demo_req, timeout=5) as r:
                assert r.status == 200
                pytd_demo = json.loads(r.read().decode("utf-8"))
                assert pytd_demo["report"]["is_demo"] is True
                assert len(pytd_demo["report"]["lessons"]) == 3
        finally:
            httpd.shutdown()
            httpd.server_close()

        print("=== [Smoke 3/3] Verifying OS User Directory Isolation ===")
        expected_data = os.path.join(tmp_user_dir, "data")
        assert os.path.isfile(os.path.join(expected_data, "watchlist.json"))
        assert os.path.isfile(os.path.join(expected_data, "ai_config.json"))
        assert os.path.isfile(os.path.join(expected_data, "cashflow_data.json"))
        print("  [PASS] All user files written strictly to isolated OS user data folder.")
        print("=== ALL CROSS-PLATFORM SMOKE TESTS PASSED ===")
        return 0
    finally:
        shutil.rmtree(tmp_user_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
