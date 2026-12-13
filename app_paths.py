"""
Cross-Platform Runtime Environment, OS Directories, Atomic JSON I/O & SSL Core
==============================================================================
Ensures Trading Matrix Pro runs identically from source or inside a read-only
installed bundle (Windows Program Files / AppData & macOS /Applications/*.app):

1. Separates read-only bundled assets (sys._MEIPASS / project root) from
   writable OS-standard user directories (data, cache, logs, WebView profile).
2. Seeds default user config/watchlist on first run without overwriting user data
   across app upgrades.
3. Provides thread-safe, Windows-Defender-safe atomic JSON read/write helpers.
4. Guards sys.stdout / sys.stderr in GUI/windowed mode (where streams are None on
   Windows) and forces UTF-8 logging so Hebrew/emoji output never crashes.
5. Provides a certifi-backed SSL context so HTTPS works reliably in frozen macOS
   and Windows builds.
"""

from __future__ import annotations

import io
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import shutil
import ssl
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

APP_NAME = "Trading Matrix Pro"
APP_SLUG = "TradingMatrixPro"
APP_BUNDLE_ID = "com.tradingmatrix.pro"
APP_VERSION = "2.0.0"

_FILE_LOCKS_GUARD = threading.Lock()
_FILE_LOCKS: Dict[str, threading.RLock] = {}
_RUNTIME_CONFIGURED = False
_LOGGER: Optional[logging.Logger] = None


def is_frozen() -> bool:
    """Return True when running inside a frozen executable bundle (e.g. PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> str:
    """Return the root directory containing read-only bundled application assets."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and os.path.isdir(meipass):
            return os.path.abspath(meipass)
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        # macOS .app fallback: Contents/MacOS -> Contents/Resources
        mac_res = os.path.normpath(os.path.join(exe_dir, "..", "Resources"))
        if sys.platform == "darwin" and os.path.isdir(os.path.join(mac_res, "dashboard")):
            return mac_res
        return exe_dir
    return os.path.dirname(os.path.abspath(__file__))


def get_bundled_path(*parts: str) -> str:
    """Resolve a path inside the read-only bundled resource directory."""
    return os.path.join(get_resource_dir(), *parts)


def get_dashboard_static_dir() -> str:
    """Return the read-only directory containing index.html, app.js, style.css, etc."""
    return get_bundled_path("dashboard")


def get_docs_dir() -> str:
    """Return the read-only directory containing trading framework .md/.txt files."""
    return get_bundled_path("trading information documents")


def _get_os_base_dirs() -> Dict[str, str]:
    """Compute OS-standard writable directories for data, cache, logs, and webview."""
    override = os.environ.get("TRADING_MATRIX_DATA_DIR", "").strip()
    if override:
        base = os.path.abspath(override)
        return {
            "data": os.path.join(base, "data"),
            "cache": os.path.join(base, "cache"),
            "logs": os.path.join(base, "logs"),
            "webview": os.path.join(base, "webview"),
        }

    if sys.platform == "win32":
        local_app_data = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        )
        root = os.path.join(local_app_data, APP_SLUG)
        return {
            "data": os.path.join(root, "data"),
            "cache": os.path.join(root, "cache"),
            "logs": os.path.join(root, "logs"),
            "webview": os.path.join(root, "webview"),
        }

    if sys.platform == "darwin":
        home = os.path.expanduser("~")
        app_support = os.path.join(home, "Library", "Application Support", APP_SLUG)
        return {
            "data": app_support,
            "cache": os.path.join(home, "Library", "Caches", APP_SLUG),
            "logs": os.path.join(home, "Library", "Logs", APP_SLUG),
            "webview": os.path.join(app_support, "webview"),
        }

    # Linux / POSIX XDG standard
    home = os.path.expanduser("~")
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    xdg_cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    xdg_state = os.environ.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    return {
        "data": os.path.join(xdg_data, APP_SLUG),
        "cache": os.path.join(xdg_cache, APP_SLUG),
        "logs": os.path.join(xdg_state, APP_SLUG, "logs"),
        "webview": os.path.join(xdg_data, APP_SLUG, "webview"),
    }


def _ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def get_user_data_dir() -> str:
    """Writable directory for persistent user settings, watchlist, thesis journal, trades, and cashflow."""
    return _ensure_dir(_get_os_base_dirs()["data"])


def get_user_cache_dir() -> str:
    """Writable directory for ephemeral market/news/congress caches and yfinance tz database."""
    return _ensure_dir(_get_os_base_dirs()["cache"])


def get_user_log_dir() -> str:
    """Writable directory for rotating application logs."""
    return _ensure_dir(_get_os_base_dirs()["logs"])


def get_webview_storage_dir() -> str:
    """Writable directory for WebView2 / WKWebView persistent localStorage & profile data."""
    return _ensure_dir(_get_os_base_dirs()["webview"])


def _get_file_lock(filepath: str) -> threading.RLock:
    norm = os.path.normcase(os.path.abspath(filepath))
    with _FILE_LOCKS_GUARD:
        lock = _FILE_LOCKS.get(norm)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[norm] = lock
        return lock


def ensure_user_data_file(
    filename: str,
    bundled_rel_parts: Optional[tuple[str, ...]] = None,
    default_data: Optional[Any] = None,
) -> str:
    """
    Return the full path to a writable user data file inside get_user_data_dir().
    If the file does not exist yet, seed it atomically from a bundled template
    (if non-empty) or from default_data.
    """
    target = os.path.join(get_user_data_dir(), filename)
    lock = _get_file_lock(target)
    with lock:
        if os.path.exists(target):
            return target

        if bundled_rel_parts:
            src = get_bundled_path(*bundled_rel_parts)
            if os.path.isfile(src):
                try:
                    with open(src, "r", encoding="utf-8") as f:
                        parsed = json.load(f)
                    # Only copy bundled file if it has meaningful initial content
                    # (e.g. watchlist.json or ai_config.json) or no default_data was given.
                    if parsed or default_data is None:
                        atomic_write_json(target, parsed)
                        return target
                except Exception:
                    try:
                        shutil.copyfile(src, target)
                        return target
                    except Exception:
                        pass

        if default_data is not None:
            atomic_write_json(target, default_data)

    return target


def get_cache_file_path(filename: str) -> str:
    """Return the full path to a writable cache file inside get_user_cache_dir()."""
    return os.path.join(get_user_cache_dir(), filename)


def read_json_safe(filepath: str, default_factory: Callable[[], Any]) -> Any:
    """Thread-safe UTF-8 JSON reader returning default_factory() if missing or corrupt."""
    lock = _get_file_lock(filepath)
    with lock:
        if not os.path.exists(filepath):
            return default_factory()
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default_factory()


def atomic_write_json(filepath: str, data: Any) -> None:
    """
    Thread-safe, atomic UTF-8 JSON writer with Windows transient lock retry.
    Protects against corruption under ThreadingHTTPServer concurrency and avoids
    WinError 5 / WinError 32 caused by Windows Defender scanning newly written files.
    """
    lock = _get_file_lock(filepath)
    with lock:
        parent = os.path.dirname(os.path.abspath(filepath))
        os.makedirs(parent, exist_ok=True)
        tmp_path = f"{filepath}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass

            last_err: Optional[OSError] = None
            for attempt in range(6):
                try:
                    os.replace(tmp_path, filepath)
                    last_err = None
                    break
                except PermissionError as err:
                    last_err = err
                    time.sleep(0.03 * (attempt + 1))
                except OSError as err:
                    # WinError 32: sharing violation
                    if getattr(err, "winerror", None) in (5, 32):
                        last_err = err
                        time.sleep(0.03 * (attempt + 1))
                    else:
                        raise
            if last_err is not None:
                raise last_err
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


class _BinaryLogBuffer:
    """Binary buffer shim for sys.stdout.buffer / sys.stderr.buffer in GUI builds."""

    def __init__(self, text_writer: "_LogStreamWriter"):
        self._text_writer = text_writer

    def write(self, data: bytes | bytearray | memoryview) -> int:
        if not data:
            return 0
        raw = bytes(data)
        self._text_writer.write(raw.decode("utf-8", errors="replace"))
        return len(raw)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    def isatty(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def readable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return False

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")


class _LogStreamWriter:
    """
    Safe UTF-8 file-like stream redirecting print()/stdout/stderr writes in GUI-less
    windowed builds (PyInstaller console=False, where sys.stdout/sys.stderr are None).

    Does NOT inherit from io.TextIOBase (whose C 'encoding' attribute on _io._TextIOBase
    is read-only), while implementing the full text stream interface expected by stdlib
    and third-party libraries (http.server, logging, warnings, traceback, tqdm, pandas,
    yfinance, and pywebview/pythonnet).
    """

    def __init__(self, logger: logging.Logger, level: int, name: str = "<log>"):
        self._logger = logger
        self._level = level
        self._name = name
        self._buffer = _BinaryLogBuffer(self)

    @property
    def encoding(self) -> str:
        return "utf-8"

    @property
    def errors(self) -> str:
        return "replace"

    @property
    def closed(self) -> bool:
        return False

    @property
    def name(self) -> str:
        return self._name

    @property
    def mode(self) -> str:
        return "w"

    @property
    def buffer(self) -> _BinaryLogBuffer:
        return self._buffer

    def write(self, message: str | bytes | bytearray) -> int:
        if not message:
            return 0
        if isinstance(message, (bytes, bytearray)):
            text_raw = bytes(message).decode("utf-8", errors="replace")
            length = len(message)
        else:
            text_raw = str(message)
            length = len(text_raw)
        text = text_raw.rstrip("\r\n")
        if text.strip():
            try:
                self._logger.log(self._level, text)
            except Exception:
                pass
        return length

    def writelines(self, lines) -> None:
        for line in lines:
            self.write(line)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        # Never allow third-party libraries to close process-wide stdout/stderr
        pass

    def isatty(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def readable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return False

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")


def get_logger() -> logging.Logger:
    """Return the shared rotating application logger."""
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER

    logger = logging.getLogger(APP_SLUG)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        try:
            log_file = os.path.join(get_user_log_dir(), "trading_matrix.log")
            file_handler = RotatingFileHandler(
                log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
            )
            logger.addHandler(file_handler)
        except Exception:
            logger.addHandler(logging.NullHandler())

    _LOGGER = logger
    return logger


def _ensure_safe_standard_streams(logger: logging.Logger) -> None:
    """
    Ensure sys.stdout, sys.stderr, sys.__stdout__, sys.__stderr__, sys.stdin, and
    sys.__stdin__ are valid non-None UTF-8 streams. Critical for PyInstaller
    windowed builds (console=False) on Windows and macOS .app bundles.
    """
    for stream_name, level in (("stdout", logging.INFO), ("stderr", logging.WARNING)):
        stream = getattr(sys, stream_name, None)
        if stream is None or not hasattr(stream, "write"):
            setattr(sys, stream_name, _LogStreamWriter(logger, level, f"<{stream_name}>"))
        elif hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if getattr(sys, "__stdout__", None) is None or not hasattr(sys.__stdout__, "write"):
        sys.__stdout__ = sys.stdout
    if getattr(sys, "__stderr__", None) is None or not hasattr(sys.__stderr__, "write"):
        sys.__stderr__ = sys.stderr

    if getattr(sys, "stdin", None) is None or not hasattr(sys.stdin, "read"):
        sys.stdin = io.StringIO("")
    if getattr(sys, "__stdin__", None) is None or not hasattr(sys.__stdin__, "read"):
        sys.__stdin__ = sys.stdin

    # Repair any pre-existing logging.StreamHandler initialized while sys.stderr was None
    for handler in list(logging.root.handlers):
        if isinstance(handler, logging.StreamHandler) and getattr(handler, "stream", None) is None:
            handler.stream = sys.stderr


def configure_runtime_environment() -> None:
    """
    Idempotent startup initializer for Windows & macOS:
    - Configures UTF-8 stdout/stderr/stdin or redirects None streams in GUI builds to rotating log file.
    - Ensures a writable working directory when launched from Finder (cwd='/') or Program Files.
    - Directs Edge WebView2 user data folder to writable %LOCALAPPDATA% on Windows.
    - Directs yfinance SQLite timezone cache to writable OS cache directory.
    """
    global _RUNTIME_CONFIGURED

    logger = get_logger()
    _ensure_safe_standard_streams(logger)

    if _RUNTIME_CONFIGURED:
        return
    _RUNTIME_CONFIGURED = True

    if is_frozen():
        logging.raiseExceptions = False
        try:
            os.chdir(get_user_data_dir())
        except Exception:
            pass

    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

    if sys.platform == "win32":
        try:
            os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", get_webview_storage_dir())
        except Exception:
            pass

    # Configure certifi SSL environment defaults for requests / curl_cffi / urllib
    try:
        import certifi

        ca_bundle = certifi.where()
        if ca_bundle and os.path.isfile(ca_bundle):
            os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
            os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)
    except Exception:
        pass

    # Point yfinance SQLite cache to OS cache directory so read-only installs never fail
    try:
        import yfinance as yf

        yf_cache = os.path.join(get_user_cache_dir(), "yfinance")
        os.makedirs(yf_cache, exist_ok=True)
        if hasattr(yf, "set_tz_cache_location"):
            yf.set_tz_cache_location(yf_cache)
    except Exception:
        pass


def get_ssl_context() -> ssl.SSLContext:
    """Return a verified TLS context backed by certifi CA roots across macOS and Windows."""
    try:
        import certifi

        ca_bundle = certifi.where()
        if ca_bundle and os.path.isfile(ca_bundle):
            return ssl.create_default_context(cafile=ca_bundle)
    except Exception:
        pass
    return ssl.create_default_context()
