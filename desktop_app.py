#!/usr/bin/env python3
"""
Trading Matrix Pro — Cross-Platform Native Desktop Entry Point
==============================================================
Starts the embedded loopback HTTP server (127.0.0.1), verifies server health,
and opens the dashboard inside a native OS desktop window (Edge WebView2 on
Windows, Apple WKWebView on macOS) with persistent storage and clean shutdown.

Automatically reuses an already-running instance on port 5050, falls back to
ports 5051+ if another application holds 5050, and seamlessly falls back to the
system default browser + compact status controller if a native WebView runtime
is unavailable.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import webbrowser
from typing import Optional

from app_paths import (
    APP_NAME,
    APP_SLUG,
    configure_runtime_environment,
    get_logger,
    get_user_log_dir,
    get_webview_storage_dir,
)


def _show_native_error_dialog(title: str, message: str) -> None:
    """Show a native OS alert box if a fatal startup exception occurs in GUI mode."""
    try:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        if sys.platform == "darwin":
            safe_msg = message.replace('"', "'")
            safe_title = title.replace('"', "'")
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display alert "{safe_title}" message "{safe_msg}" as critical',
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            return
    except Exception:
        pass


def _probe_existing_instance(host: str = "127.0.0.1", port: int = 5050) -> bool:
    """Return True if an active Trading Matrix Pro server is already listening on host:port."""
    url = f"http://{host}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.6) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                return payload.get("slug") == APP_SLUG
    except Exception:
        pass
    return False


def _wait_for_server_ready(url: str, timeout_sec: float = 12.0) -> bool:
    """Poll /api/health until the embedded server responds 200 OK."""
    deadline = time.time() + timeout_sec
    health_url = f"{url.rstrip('/')}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.08)
    return False


def _run_browser_fallback_controller(app_url: str, owns_server: bool) -> None:
    """
    Fallback UX when pywebview/WebView2 is unavailable or --browser is requested:
    opens the user's default browser and displays a lightweight native status window
    so the user can reopen the dashboard or stop the server cleanly without a terminal.
    """
    webbrowser.open(app_url)
    if not owns_server:
        return

    try:
        import tkinter as tk

        root = tk.Tk()
        root.title(APP_NAME)
        root.geometry("380x165")
        root.resizable(False, False)
        root.configure(bg="#0a0d14")

        lbl_title = tk.Label(
            root,
            text="⚡ Trading Matrix Pro פועל",
            fg="#f1f5f9",
            bg="#0a0d14",
            font=("Segoe UI", 13, "bold"),
        )
        lbl_title.pack(pady=(16, 4))

        lbl_sub = tk.Label(
            root,
            text=f"המערכת פתוחה בדפדפן בכתובת:\n{app_url}",
            fg="#94a3b8",
            bg="#0a0d14",
            font=("Segoe UI", 9),
        )
        lbl_sub.pack(pady=(0, 12))

        btn_frame = tk.Frame(root, bg="#0a0d14")
        btn_frame.pack()

        tk.Button(
            btn_frame,
            text="פתח בדפדפן",
            command=lambda: webbrowser.open(app_url),
            bg="#06b6d4",
            fg="#000000",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
            relief="flat",
        ).pack(side="left", padx=6)

        tk.Button(
            btn_frame,
            text="סגור תוכנה",
            command=root.destroy,
            bg="#ef4444",
            fg="#ffffff",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
            relief="flat",
        ).pack(side="left", padx=6)

        root.mainloop()
    except Exception:
        # Headless / no-Tk fallback: keep server alive until interrupted
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass


def main() -> int:
    httpd = None
    server_thread: Optional[threading.Thread] = None
    owns_server = False

    try:
        # Must execute inside try-block BEFORE importing server or webview modules
        configure_runtime_environment()
        logger = get_logger()

        from dashboard.server import create_server, find_available_port

        force_browser = "--browser" in sys.argv
        host = "127.0.0.1"
        preferred_port = 5050

        if _probe_existing_instance(host, preferred_port):
            port = preferred_port
            logger.info("Reusing existing Trading Matrix Pro server on %s:%d", host, port)
        else:
            port = find_available_port(preferred=preferred_port, host=host)
            httpd = create_server(port=port, host=host)
            owns_server = True
            server_thread = threading.Thread(
                target=httpd.serve_forever,
                name="TradingMatrixHTTPServer",
                daemon=True,
            )
            server_thread.start()
            base_url = f"http://{host}:{port}"
            if not _wait_for_server_ready(base_url, timeout_sec=15.0):
                raise RuntimeError(f"Embedded server failed to respond at {base_url}/api/health")
            logger.info("Embedded server ready at %s", base_url)

        base_url = f"http://{host}:{port}"
        desktop_url = f"{base_url}/?desktop=1"

        if force_browser:
            _run_browser_fallback_controller(base_url, owns_server=owns_server)
            return 0

        try:
            import webview

            storage_dir = get_webview_storage_dir()
            webview.create_window(
                title=f"{APP_NAME} — מערכת מעקב ואנליזה מרובת-סוכנים",
                url=desktop_url,
                width=1440,
                height=900,
                min_size=(1024, 680),
                background_color="#0a0d14",
                text_select=True,
                zoomable=True,
            )
            preferred_gui = "edgechromium" if sys.platform == "win32" else None
            webview.start(gui=preferred_gui, private_mode=False, storage_path=storage_dir)
        except Exception as webview_err:
            logger.warning(
                "Native WebView unavailable (%s); falling back to system browser.",
                webview_err,
            )
            _run_browser_fallback_controller(base_url, owns_server=owns_server)

        return 0

    except Exception as exc:
        tb_text = traceback.format_exc()
        log_path = os.path.join(tempfile.gettempdir(), "trading_matrix_crash.log")
        try:
            log_path = os.path.join(get_user_log_dir(), "trading_matrix.log")
            get_logger().error("Fatal startup error:\n%s", tb_text)
        except Exception:
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(tb_text + "\n")
            except Exception:
                pass
        _show_native_error_dialog(
            f"{APP_NAME} — Startup Error",
            f"Could not start {APP_NAME}:\n{exc}\n\nLog file:\n{log_path}",
        )
        return 1

    finally:
        if owns_server and httpd is not None:
            logger.info("Shutting down embedded HTTP server...")
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
