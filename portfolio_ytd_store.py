"""
Local Persistence, Demo Sandbox & Israeli Bank CSV/XLSX/HTML-.XLS Ingestion Store
================================================================================
Persists all user data strictly locally inside app_paths.get_user_data_dir()
('portfolio_ytd_state.json') with zero cloud calls and zero overlap with any
existing Trading Matrix Pro files.

Features:
- Strict separation between Real User Data (starts empty) and synthetic 2026 Demo Data.
- Flexible tabular parser supporting:
  * CSV / TSV with explicit UTF-8 and Windows-1255 (CP1255 Hebrew) encoding selector
  * Modern Excel .xlsx (via openpyxl, with stdlib zipfile+XML fallback)
  * Israeli Bank (Bank Leumi / Discount) HTML-disguised .xls and SpreadsheetML 2003 .xls
  * Clear Hebrew guidance if a legacy binary BIFF8 OLE2 .xls is uploaded
- Reusable column-mapping presets, Hebrew action-type normalization, and SHA-256 deduplication.
- Full JSON backup export / import and CRUD helpers for transactions, snapshots, and FX table.
"""

from __future__ import annotations

import csv
import hashlib
from html.parser import HTMLParser
import io
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from app_paths import atomic_write_json, get_user_data_dir, read_json_safe
from portfolio_ytd_engine import DEFAULT_FX_SEEDS, format_iso_date, safe_num

STATE_FILENAME = "portfolio_ytd_state.json"
_STORE_LOCK = threading.RLock()
_DEMO_SESSION_CACHE: Optional[Dict[str, Any]] = None


def get_state_file_path() -> str:
    return os.path.join(get_user_data_dir(), STATE_FILENAME)


def _default_fx_table() -> List[Dict[str, Any]]:
    return [
        {
            "date": d,
            "boiRate": vals["boi"],
            "marketCloseRate": vals["market_close"],
            "bankRate": None,
        }
        for d, vals in sorted(DEFAULT_FX_SEEDS.items())
    ]


def default_empty_real_state() -> Dict[str, Any]:
    """Clean initial empty state for real user portfolio data."""
    return {
        "schema_version": 1,
        "demo_mode": False,
        "bank_summary": {
            "bankStartDate": "2026-01-01",
            "bankEndDate": "2026-12-24",
            "bankV0_ILS": 0.0,
            "bankNetFlow_ILS": 0.0,
            "bankProfit_ILS": 0.0,
            "bankV1_ILS": 0.0,
            "bankTwrILS": 0.0,
            "is100PctUSD": True,
            "fxSource": "boi",
            "fxStart": 3.1900,
            "fxEnd": 3.3090,
        },
        "transactions": [],
        "snapshots": [],
        "fx_rates": _default_fx_table(),
        "mapping_presets": {
            "לאומי טרייד (ברירת מחדל)": {
                "date": "תאריך ביצוע",
                "type": "סוג פעולה",
                "ticker": "סימול / נייר",
                "qty": "כמות",
                "price": "שער ביצוע",
                "currency": "מטבע",
                "fee": "עמלה",
                "fxRateActual": "שער מט״ח",
                "cashflowILS": "תמורה בש״ח",
                "notes": "פרטים",
            }
        },
        "settings": {
            "fxSource": "boi",
            "defaultBankFxSpreadPct": 0.70,
            "dateFormat": "DD/MM/YYYY",
            "targetAllocations": [
                {"bucket": "S&P 500", "tickers": ["SPY", "VOO", "IVV", "CSPX"], "targetPct": 40.0},
                {"bucket": "QQQ / Nasdaq", "tickers": ["QQQ", "QQQM"], "targetPct": 40.0},
                {"bucket": "Crypto ETF", "tickers": ["IBIT", "FBTC", "ETHA"], "targetPct": 20.0},
            ],
        },
    }


def build_demo_2026_state() -> Dict[str, Any]:
    """
    Isolated synthetic 2026 dataset demonstrating a 100%-USD Israeli bank portfolio
    (SPY, QQQ, IBIT) with mid-year trough-FX deposit, FX-reversal round-trip, fee/spread
    drag, disposition asymmetry, and Bank Leumi reconciliation diff.
    """
    base = default_empty_real_state()
    base["demo_mode"] = True

    base["fx_rates"] = [
        {"date": "2025-12-31", "boiRate": 3.1900, "marketCloseRate": 3.1856, "bankRate": 3.2120},
        {"date": "2026-01-01", "boiRate": 3.1900, "marketCloseRate": 3.1856, "bankRate": 3.2120},
        {"date": "2026-01-15", "boiRate": 3.1800, "marketCloseRate": 3.1780, "bankRate": 3.2020},
        {"date": "2026-03-31", "boiRate": 3.0450, "marketCloseRate": 3.0410, "bankRate": 3.0660},
        {"date": "2026-06-18", "boiRate": 2.8350, "marketCloseRate": 2.8320, "bankRate": 2.8150},
        {"date": "2026-06-30", "boiRate": 2.8110, "marketCloseRate": 2.8080, "bankRate": 2.8310},
        {"date": "2026-08-20", "boiRate": 2.9800, "marketCloseRate": 2.9760, "bankRate": 3.0010},
        {"date": "2026-09-30", "boiRate": 3.1120, "marketCloseRate": 3.1090, "bankRate": 3.1330},
        {"date": "2026-11-12", "boiRate": 3.2400, "marketCloseRate": 3.2370, "bankRate": 3.2180},
        {"date": "2026-12-24", "boiRate": 3.3090, "marketCloseRate": 3.2994, "bankRate": 3.3310},
    ]

    # Starting portfolio on 2026-01-01: $100,000 USD @ 3.1900 = 319,000 ILS
    # Mid-year deposit on 2026-06-30: 56,220 ILS ($19,858.71 after bank FX 2.8310 vs 2.8110 BOI)
    base["transactions"] = [
        # Pre-2026 opening core lots
        {
            "id": "demo-tx-1",
            "date": "2025-12-31",
            "type": "BUY",
            "ticker": "SPY",
            "qty": 80,
            "price": 550.0,
            "currency": "USD",
            "fee": 15.0,
            "fxRateActual": 3.1900,
            "cashflowILS": 140407.85,
            "notes": "שכבת ליבה פותחת S&P 500 (דוגמה)",
        },
        {
            "id": "demo-tx-2",
            "date": "2025-12-31",
            "type": "BUY",
            "ticker": "QQQ",
            "qty": 80,
            "price": 475.0,
            "currency": "USD",
            "fee": 15.0,
            "fxRateActual": 3.1900,
            "cashflowILS": 121267.85,
            "notes": "שכבת ליבה פותחת Nasdaq-100 (דוגמה)",
        },
        {
            "id": "demo-tx-3",
            "date": "2025-12-31",
            "type": "BUY",
            "ticker": "IBIT",
            "qty": 360,
            "price": 50.0,
            "currency": "USD",
            "fee": 15.0,
            "fxRateActual": 3.1900,
            "cashflowILS": 57467.85,
            "notes": "שכבת ליבה פותחת Crypto ETF (דוגמה)",
        },
        # Tactical Trade 1: FX Reversal! Bought QQQ @ $480 (FX 3.2020), Sold @ $504 (+5% USD!) when FX plunged to 2.8150 -> USD Gain, ILS Loss!
        {
            "id": "demo-tx-4",
            "date": "2026-01-15",
            "type": "BUY",
            "ticker": "SMH",
            "qty": 20,
            "price": 250.0,
            "currency": "USD",
            "fee": 18.0,
            "fxRateActual": 3.2020,
            "cashflowILS": 16067.64,
            "notes": "טרייד סווינג שבבים (דוגמה להיפוך מט״ח)",
        },
        {
            "id": "demo-tx-5",
            "date": "2026-06-18",
            "type": "SELL",
            "ticker": "SMH",
            "qty": 20,
            "price": 264.0,
            "currency": "USD",
            "fee": 18.0,
            "fxRateActual": 2.8150,
            "cashflowILS": 14812.53,
            "notes": "רווח בדולר (+$244) שהפך להפסד שקלי בגלל צניחת הדולר ל-2.81",
        },
        # Mid-year DCA Deposit at Trough FX (2026-06-30)
        {
            "id": "demo-tx-6",
            "date": "2026-06-30",
            "type": "DEPOSIT",
            "ticker": "",
            "qty": 1,
            "price": 56220.0,
            "currency": "ILS",
            "fee": 0.0,
            "fxRateActual": 2.8310,
            "cashflowILS": 56220.0,
            "notes": "הפקדת אמצע שנה בשפל הדולר (דוגמה)",
        },
        {
            "id": "demo-tx-7",
            "date": "2026-06-30",
            "type": "BUY",
            "ticker": "SPY",
            "qty": 32,
            "price": 575.0,
            "currency": "USD",
            "fee": 16.0,
            "fxRateActual": 2.8310,
            "cashflowILS": 52135.69,
            "notes": "הגדלת SPY מהפקדת יוני",
        },
        # Tactical Trade 2 & 3: Small-ticket high-fee churn + long-held outlier loss on BITX
        {
            "id": "demo-tx-8",
            "date": "2026-07-10",
            "type": "BUY",
            "ticker": "BITX",
            "qty": 60,
            "price": 42.0,
            "currency": "USD",
            "fee": 22.0,
            "fxRateActual": 2.8600,
            "cashflowILS": 7270.12,
            "notes": "פוזיציה ממונפת קטנה שהוחזקה בהפסד ממושך (דוגמה)",
        },
        {
            "id": "demo-tx-9",
            "date": "2026-09-28",
            "type": "SELL",
            "ticker": "BITX",
            "qty": 60,
            "price": 29.5,
            "currency": "USD",
            "fee": 22.0,
            "fxRateActual": 3.1050,
            "cashflowILS": 5427.54,
            "notes": "חיתוך מאוחר אחרי 80 ימי החזקה בהפסד",
        },
        {
            "id": "demo-tx-10",
            "date": "2026-10-05",
            "type": "BUY",
            "ticker": "BITX",
            "qty": 35,
            "price": 34.0,
            "currency": "USD",
            "fee": 20.0,
            "fxRateActual": 3.1400,
            "cashflowILS": 3799.40,
            "notes": "ניסיון תיקון קטן עם עמלת מינימום יקרה בבנק",
        },
        {
            "id": "demo-tx-11",
            "date": "2026-11-12",
            "type": "SELL",
            "ticker": "BITX",
            "qty": 35,
            "price": 33.2,
            "currency": "USD",
            "fee": 20.0,
            "fxRateActual": 3.2180,
            "cashflowILS": 3674.96,
            "notes": "סגירת סיבוב שני בעמלה גבוהה",
        },
        # Tactical Winner (held 22 days)
        {
            "id": "demo-tx-12",
            "date": "2026-10-18",
            "type": "BUY",
            "ticker": "IBIT",
            "qty": 90,
            "price": 54.0,
            "currency": "USD",
            "fee": 16.0,
            "fxRateActual": 3.1800,
            "cashflowILS": 15505.68,
            "notes": "תוספת מומנטום IBIT",
        },
        {
            "id": "demo-tx-13",
            "date": "2026-11-09",
            "type": "SELL",
            "ticker": "IBIT",
            "qty": 90,
            "price": 63.5,
            "currency": "USD",
            "fee": 16.0,
            "fxRateActual": 3.2350,
            "cashflowILS": 18436.26,
            "notes": "מימוש רווח ב-IBIT",
        },
        # US ETF Dividend net of 25% W-8BEN withholding
        {
            "id": "demo-tx-14",
            "date": "2026-09-30",
            "type": "DIVIDEND",
            "ticker": "SPY",
            "qty": 112,
            "price": 1.32,
            "currency": "USD",
            "fee": 36.96,
            "fxRateActual": 3.1120,
            "cashflowILS": 345.06,
            "notes": "דיבידנד רבעוני SPY לאחר ניכוי 25% מס ארה״ב במקור",
        },
    ]

    base["snapshots"] = [
        # 2026-01-01 Start ($100,000 USD @ 3.1900 = 319,000 ILS)
        {"id": "demo-sn-1", "date": "2026-01-01", "ticker": "SPY", "qty": 80, "marketPriceUSD": 550.0, "fxRate": 3.1900, "totalILS": 140360.0},
        {"id": "demo-sn-2", "date": "2026-01-01", "ticker": "QQQ", "qty": 80, "marketPriceUSD": 475.0, "fxRate": 3.1900, "totalILS": 121220.0},
        {"id": "demo-sn-3", "date": "2026-01-01", "ticker": "IBIT", "qty": 360, "marketPriceUSD": 50.0, "fxRate": 3.1900, "totalILS": 57420.0},
        # 2026-03-31 Q1
        {"id": "demo-sn-4", "date": "2026-03-31", "ticker": "PORTFOLIO", "qty": 1, "marketPriceUSD": 103200.0, "fxRate": 3.0450, "totalILS": 314244.0},
        # 2026-06-30 Q2 (EOD post 56,220 ILS deposit @ 2.8110 BOI)
        {"id": "demo-sn-5", "date": "2026-06-30", "ticker": "PORTFOLIO", "qty": 1, "marketPriceUSD": 125400.0, "fxRate": 2.8110, "totalILS": 352499.40},
        # 2026-09-30 Q3
        {"id": "demo-sn-6", "date": "2026-09-30", "ticker": "PORTFOLIO", "qty": 1, "marketPriceUSD": 129800.0, "fxRate": 3.1120, "totalILS": 403937.60},
        # 2026-12-24 YTD End (Position breakdown for Target vs Actual Allocation chart!)
        {"id": "demo-sn-7", "date": "2026-12-24", "ticker": "SPY", "qty": 112, "marketPriceUSD": 608.0, "fxRate": 3.3090, "totalILS": 225330.05},
        {"id": "demo-sn-8", "date": "2026-12-24", "ticker": "QQQ", "qty": 80, "marketPriceUSD": 532.0, "fxRate": 3.3090, "totalILS": 140831.04},
        {"id": "demo-sn-9", "date": "2026-12-24", "ticker": "IBIT", "qty": 360, "marketPriceUSD": 66.5, "fxRate": 3.3090, "totalILS": 79217.46},
    ]

    # Bank Leumi YTD Summary screen (includes realistic ~640 ILS custody/FX valuation difference for reconciliation diff table!)
    base["bank_summary"] = {
        "bankStartDate": "2026-01-01",
        "bankEndDate": "2026-12-24",
        "bankV0_ILS": 319000.00,
        "bankNetFlow_ILS": 56220.00,
        "bankProfit_ILS": 69518.55,
        "bankV1_ILS": 444738.55,
        "bankTwrILS": 18.62,
        "is100PctUSD": True,
        "fxSource": "boi",
        "fxStart": 3.1900,
        "fxEnd": 3.3090,
    }
    return base


def load_active_state() -> Dict[str, Any]:
    """Return the active state (isolated Demo Sandbox if demo_mode is active, else Real OS User Data)."""
    global _DEMO_SESSION_CACHE
    with _STORE_LOCK:
        if _DEMO_SESSION_CACHE is not None:
            return _DEMO_SESSION_CACHE

        path = get_state_file_path()
        raw = read_json_safe(path, default_empty_real_state)
        if not isinstance(raw, dict):
            raw = default_empty_real_state()
        defaults = default_empty_real_state()
        for k, v in defaults.items():
            if k not in raw:
                raw[k] = v
        raw["demo_mode"] = False
        return raw


def save_active_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """Persist Real User Data to disk, or update isolated Demo Sandbox in memory if demo_mode is True."""
    global _DEMO_SESSION_CACHE
    with _STORE_LOCK:
        if state.get("demo_mode") or _DEMO_SESSION_CACHE is not None:
            state["demo_mode"] = True
            _DEMO_SESSION_CACHE = state
            return _DEMO_SESSION_CACHE

        clean = dict(state)
        clean["demo_mode"] = False
        atomic_write_json(get_state_file_path(), clean)
        return clean


def set_demo_mode(enabled: bool) -> Dict[str, Any]:
    """Toggle between isolated synthetic 2026 Demo Mode and the user's real local portfolio."""
    global _DEMO_SESSION_CACHE
    with _STORE_LOCK:
        if enabled:
            _DEMO_SESSION_CACHE = build_demo_2026_state()
            return _DEMO_SESSION_CACHE
        _DEMO_SESSION_CACHE = None
        return load_active_state()


def clear_real_data() -> Dict[str, Any]:
    """Reset real user portfolio records back to empty onboarding state (exiting demo mode as well)."""
    global _DEMO_SESSION_CACHE
    with _STORE_LOCK:
        _DEMO_SESSION_CACHE = None
        fresh = default_empty_real_state()
        atomic_write_json(get_state_file_path(), fresh)
        return fresh


def export_backup_json() -> Dict[str, Any]:
    """Export current real user state (or active demo state if in demo) with backup timestamp."""
    st = dict(load_active_state())
    st["exported_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return st


def import_backup_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and restore a JSON backup into real local storage."""
    global _DEMO_SESSION_CACHE
    if not isinstance(payload, dict):
        raise ValueError("קובץ הגיבוי אינו בפורמט JSON תקין.")
    if not any(k in payload for k in ("transactions", "bank_summary", "snapshots", "fx_rates")):
        raise ValueError("קובץ ה-JSON אינו מכיל מבנה נתוני תיק מוכר.")

    with _STORE_LOCK:
        _DEMO_SESSION_CACHE = None
        merged = default_empty_real_state()
        for key in ("bank_summary", "transactions", "snapshots", "fx_rates", "mapping_presets", "settings"):
            if key in payload and payload[key] is not None:
                merged[key] = payload[key]
        merged["demo_mode"] = False
        atomic_write_json(get_state_file_path(), merged)
        return merged


# ==============================================================================
# TABULAR PARSER: CSV (UTF-8 / CP1255), .XLSX (OPENPYXL / STDLIB), & HTML-.XLS
# ==============================================================================
ACTION_TYPE_MAP: Dict[str, str] = {
    "buy": "BUY",
    "purchase": "BUY",
    "קניה": "BUY",
    "קנייה": "BUY",
    "רכישה": "BUY",
    "קניית נייר": "BUY",
    "sell": "SELL",
    "sale": "SELL",
    "מכירה": "SELL",
    "פדיון": "SELL",
    "מכירת נייר": "SELL",
    "dividend": "DIVIDEND",
    "div": "DIVIDEND",
    "דיבידנד": "DIVIDEND",
    "חלוקת רווחים": "DIVIDEND",
    "זקיפת דיבידנד": "DIVIDEND",
    "deposit": "DEPOSIT",
    "transfer in": "DEPOSIT",
    "הפקדה": "DEPOSIT",
    "העברה לחשבון": "DEPOSIT",
    "הפקדת מזומן": "DEPOSIT",
    "זיכוי העברה": "DEPOSIT",
    "withdraw": "WITHDRAW",
    "withdrawal": "WITHDRAW",
    "transfer out": "WITHDRAW",
    "משיכה": "WITHDRAW",
    "משיכת מזומן": "WITHDRAW",
    "העברה מהחשבון": "WITHDRAW",
    "חיוב העברה": "WITHDRAW",
    "fee": "FEE",
    "commission": "FEE",
    "tax": "FEE",
    "עמלה": "FEE",
    "דמי משמרת": "FEE",
    "דמי ניהול": "FEE",
    "חיוב עמלה": "FEE",
    "fx": "FX_CONVERT",
    "fx_convert": "FX_CONVERT",
    "conversion": "FX_CONVERT",
    "המרה": "FX_CONVERT",
    "המרת מט״ח": "FX_CONVERT",
    'המרת מט"ח': "FX_CONVERT",
    "רכישת מט״ח": "FX_CONVERT",
    'רכישת מט"ח': "FX_CONVERT",
    "מכירת מט״ח": "FX_CONVERT",
    'מכירת מט"ח': "FX_CONVERT",
}


def normalize_action_type(raw_val: Any) -> str:
    """Map Hebrew / English bank action labels to canonical transaction types."""
    s = str(raw_val or "").strip().lower()
    if not s:
        return "BUY"
    if s in ACTION_TYPE_MAP:
        return ACTION_TYPE_MAP[s]
    for key, canonical in ACTION_TYPE_MAP.items():
        if key in s:
            return canonical
    return "BUY"


def compute_tx_dedup_hash(tx: Dict[str, Any]) -> str:
    """Deterministic SHA-256 fingerprint on (date, type, ticker, qty, price, cashflowILS)."""
    d_iso = format_iso_date(tx.get("date"))
    t_type = str(tx.get("type") or "").strip().upper()
    sym = str(tx.get("ticker") or "").strip().upper()
    qty = safe_num(tx.get("qty"), 0.0)
    price = safe_num(tx.get("price"), 0.0)
    cf_ils = safe_num(tx.get("cashflowILS"), 0.0)
    canonical = f"{d_iso}|{t_type}|{sym}|{qty:.6f}|{price:.4f}|{cf_ils:.2f}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


class _HTMLTableExtractor(HTMLParser):
    """Lightweight stdlib parser for Bank Leumi HTML-disguised .xls exports."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: List[List[List[str]]] = []
        self._in_table = 0
        self._curr_table: List[List[str]] = []
        self._curr_row: Optional[List[str]] = None
        self._curr_cell: Optional[List[str]] = None

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "table":
            self._in_table += 1
            if self._in_table == 1:
                self._curr_table = []
        elif t == "tr" and self._in_table >= 1:
            self._curr_row = []
        elif t in ("td", "th") and self._curr_row is not None:
            self._curr_cell = []
        elif t == "br" and self._curr_cell is not None:
            self._curr_cell.append(" ")

    def handle_data(self, data: str) -> None:
        if self._curr_cell is not None:
            self._curr_cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._curr_cell is not None and self._curr_row is not None:
            cell_txt = re.sub(r"\s+", " ", "".join(self._curr_cell)).strip()
            self._curr_row.append(cell_txt)
            self._curr_cell = None
        elif t == "tr" and self._curr_row is not None:
            if any(c.strip() for c in self._curr_row):
                self._curr_table.append(self._curr_row)
            self._curr_row = None
        elif t == "table" and self._in_table >= 1:
            if self._in_table == 1 and self._curr_table:
                self.tables.append(self._curr_table)
                self._curr_table = []
            self._in_table -= 1


def _decode_bytes_with_encoding(raw_bytes: bytes, encoding_pref: str = "auto") -> Tuple[str, str]:
    """Decode uploaded text/CSV/HTML bytes honoring UTF-8, Windows-1255 (CP1255), or UTF-16."""
    pref = (encoding_pref or "auto").strip().lower()

    # Always honor UTF-16 BOM if present (some Excel HTML/Unicode text exports use UTF-16LE)
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw_bytes.decode("utf-16", errors="replace"), "utf-16"
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return raw_bytes.decode("utf-8-sig", errors="replace"), "utf-8"

    if pref in ("windows-1255", "cp1255", "1255"):
        return raw_bytes.decode("cp1255", errors="replace"), "windows-1255"
    if pref in ("utf-8", "utf8"):
        try:
            return raw_bytes.decode("utf-8-sig"), "utf-8"
        except UnicodeDecodeError:
            return raw_bytes.decode("cp1255", errors="replace"), "windows-1255"

    # Auto-detect: try strict UTF-8 first, then Windows-1255 for legacy Hebrew bank files
    try:
        return raw_bytes.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw_bytes.decode("cp1255", errors="replace"), "windows-1255"


def _parse_xlsx_bytes(raw_bytes: bytes) -> List[List[str]]:
    """Parse .xlsx workbook using openpyxl (with stdlib OOXML zipfile fallback)."""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
        ws = wb.active
        rows: List[List[str]] = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else (v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v).strip()) for v in row]
            if any(c for c in cells):
                rows.append(cells)
        wb.close()
        return rows
    except ImportError:
        pass

    # Pure-stdlib OOXML fallback if openpyxl is absent in a minimal test runner
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in s_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    texts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared.append("".join(texts))

        sheet_names = sorted([n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")])
        if not sheet_names:
            return []
        w_root = ET.fromstring(zf.read(sheet_names[0]))
        rows_out: List[List[str]] = []
        for r_el in w_root.iter():
            if r_el.tag.endswith("}row") or r_el.tag == "row":
                row_vals: List[str] = []
                for c_el in r_el:
                    if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                        continue
                    c_type = c_el.attrib.get("t", "")
                    val_txt = ""
                    for child in c_el:
                        if child.tag.endswith("}v") or child.tag == "v":
                            raw_v = child.text or ""
                            if c_type == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                                val_txt = shared[int(raw_v)]
                            else:
                                val_txt = raw_v
                        elif child.tag.endswith("}is") or child.tag == "is":
                            val_txt = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                    row_vals.append(val_txt.strip())
                if any(row_vals):
                    rows_out.append(row_vals)
        return rows_out


def _parse_xml_spreadsheet_2003(xml_text: str) -> List[List[str]]:
    """Parse Excel 2003 XML SpreadsheetML (.xls disguised as XML)."""
    root = ET.fromstring(xml_text)
    rows: List[List[str]] = []
    for r_el in root.iter():
        if r_el.tag.endswith("}Row") or r_el.tag == "Row":
            cells: List[str] = []
            for c_el in r_el:
                if c_el.tag.endswith("}Cell") or c_el.tag == "Cell":
                    data_texts = [d.text or "" for d in c_el.iter() if d.tag.endswith("}Data") or d.tag == "Data"]
                    cells.append("".join(data_texts).strip())
            if any(cells):
                rows.append(cells)
    return rows


def _detect_header_row_index(rows: List[List[str]]) -> int:
    """
    Israeli bank exports often include 1–8 lines of account/date preamble above the table header.
    Locate the first row that looks like a genuine multi-column header.
    """
    header_keywords = (
        "תאריך", "date", "סוג", "פעולה", "action", "type", "נייר", "סימול", "ticker", "symbol",
        "כמות", "qty", "quantity", "שער", "מחיר", "price", "עמלה", "fee", "תמורה", "סכום", "amount",
    )
    best_idx = 0
    best_score = -1
    for idx, row in enumerate(rows[:18]):
        non_empty = [c.strip() for c in row if c.strip()]
        if len(non_empty) < 2:
            continue
        joined = " ".join(non_empty).lower()
        kw_hits = sum(1 for kw in header_keywords if kw in joined)
        score = kw_hits * 10 + min(len(non_empty), 12)
        if score > best_score and kw_hits >= 1:
            best_score = score
            best_idx = idx
    return best_idx


def auto_suggest_column_mapping(headers: List[str]) -> Dict[str, str]:
    """Heuristically match Hebrew/English column headers to canonical transaction fields."""
    rules: List[Tuple[str, Tuple[str, ...]]] = [
        ("date", ("תאריך ביצוע", "תאריך ערך", "תאריך", "date", "trade date")),
        ("type", ("סוג פעולה", "מהות פעולה", "פעולה", "סוג תנועה", "type", "action", "side")),
        ("ticker", ("סימול", "שם נייר", "נייר ערך", "נייר", "מספר נייר", "ticker", "symbol", "security")),
        ("qty", ("כמות", "יחידות", "ע.נ", "qty", "quantity", "shares", "units")),
        ("price", ("שער ביצוע", "מחיר ביצוע", "מחיר", "שער נייר", "price", "execution price")),
        ("currency", ("מטבע", "מטבע נייר", "currency", "ccy", "curr")),
        ("fee", ("עמלה", "דמי סליקה", "עמלת קניה/מכירה", "fee", "commission", "fees")),
        ("fxRateActual", ("שער מט״ח", 'שער מט"ח', "שער המרה", "שער דולר", "fx rate", "fx", "exchange rate")),
        ("cashflowILS", ("תמורה בש״ח", 'תמורה בש"ח', "סכום בש״ח", 'סכום בש"ח', "תמורה שקלית", "סכום נטו", "cashflow ils", "amount ils", "total ils")),
        ("notes", ("פרטים", "הערות", "אסמכתא", "תיאור", "notes", "description", "memo")),
    ]
    mapping: Dict[str, str] = {}
    used_headers = set()
    for field, patterns in rules:
        for pat in patterns:
            matched_h = None
            for h in headers:
                h_clean = h.strip().lower()
                if h not in used_headers and (h_clean == pat or pat in h_clean):
                    matched_h = h
                    break
            if matched_h:
                mapping[field] = matched_h
                used_headers.add(matched_h)
                break
    return mapping


def parse_uploaded_table(
    filename: str,
    raw_bytes: bytes,
    encoding_pref: str = "auto",
) -> Dict[str, Any]:
    """
    Parse CSV, .xlsx, or Bank Leumi HTML/XML-disguised .xls into clean headers + data rows.
    """
    if not raw_bytes:
        raise ValueError("הקובץ שהועלה ריק.")

    fname_lower = (filename or "").strip().lower()
    detected_format = "csv"
    detected_encoding = "utf-8"

    # 1. Modern Excel .xlsx (ZIP magic bytes PK\x03\x04)
    if raw_bytes[:4] == b"PK\x03\x04" or fname_lower.endswith(".xlsx"):
        if raw_bytes[:4] != b"PK\x03\x04":
            raise ValueError("קובץ ה-.xlsx אינו תקין (לא זוהה מבנה ZIP/OOXML).")
        all_rows = _parse_xlsx_bytes(raw_bytes)
        detected_format = "xlsx"
        detected_encoding = "binary-xlsx"

    # 2. Legacy Binary BIFF8 OLE2 .xls (D0 CF 11 E0 A1 B1 1A E1)
    elif raw_bytes[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError(
            "הקובץ שהועלה הוא קובץ Excel בינארי ישן (.xls מסוג BIFF8). "
            "אנא פתח אותו ב-Excel ובחר 'שמור בשם' (Save As) לפורמט Excel מודרני (.xlsx) או CSV (UTF-8), ולאחר מכן ייבא שוב."
        )

    else:
        # Decode text first (supports HTML-disguised .xls, XML 2003 .xls, and UTF-8 / Windows-1255 CSV!)
        text, detected_encoding = _decode_bytes_with_encoding(raw_bytes, encoding_pref=encoding_pref)
        head_probe = text.lstrip()[:600].lower()

        # Check for meta charset=windows-1255 inside HTML-disguised .xls when auto-decoding
        if encoding_pref == "auto" and "1255" in head_probe and detected_encoding == "utf-8":
            # UTF-8 succeeded so bytes were already valid UTF-8; keep decoded text
            pass

        if any(tag in head_probe for tag in ("<html", "<!doctype html", "<table", "<tr", "<meta")):
            extractor = _HTMLTableExtractor()
            extractor.feed(text)
            if not extractor.tables:
                raise ValueError("זוהה קובץ .xls מבוסס HTML של הבנק, אך לא נמצאה בו טבלת נתונים.")
            # Pick the table with the greatest total cells (skipping tiny account header boxes)
            all_rows = max(extractor.tables, key=lambda tbl: sum(len(r) for r in tbl))
            detected_format = "html-xls"
        elif "<workbook" in head_probe or "<ss:workbook" in head_probe or ("<?xml" in head_probe and "row" in head_probe):
            all_rows = _parse_xml_spreadsheet_2003(text)
            detected_format = "xml-xls"
        else:
            # Standard CSV / TSV
            sample = "\n".join(text.splitlines()[:15])
            delimiter = ","
            best_cnt = sample.count(",")
            for cand_delim in (";", "\t"):
                cnt = sample.count(cand_delim)
                if cnt > best_cnt:
                    best_cnt = cnt
                    delimiter = cand_delim
            reader = csv.reader(io.StringIO(text), delimiter=delimiter)
            all_rows = [[cell.strip() for cell in r] for r in reader if any(cell.strip() for cell in r)]
            detected_format = "csv"

    if not all_rows:
        raise ValueError("לא נמצאו שורות נתונים בקובץ.")

    hdr_idx = _detect_header_row_index(all_rows)
    raw_headers = all_rows[hdr_idx]
    headers: List[str] = []
    seen_h: Dict[str, int] = {}
    for col_i, h in enumerate(raw_headers):
        base_h = h.strip() or f"עמודה_{col_i + 1}"
        if base_h in seen_h:
            seen_h[base_h] += 1
            base_h = f"{base_h}_{seen_h[base_h]}"
        else:
            seen_h[base_h] = 1
        headers.append(base_h)

    data_rows_dicts: List[Dict[str, str]] = []
    for r in all_rows[hdr_idx + 1 :]:
        if not any(c.strip() for c in r):
            continue
        row_dict = {headers[i]: (r[i].strip() if i < len(r) else "") for i in range(len(headers))}
        data_rows_dicts.append(row_dict)

    suggested = auto_suggest_column_mapping(headers)
    return {
        "filename": filename,
        "detected_format": detected_format,
        "detected_encoding": detected_encoding,
        "header_row_index": hdr_idx,
        "headers": headers,
        "total_rows": len(data_rows_dicts),
        "preview_rows": data_rows_dicts[:10],
        "all_rows": data_rows_dicts,
        "suggested_mapping": suggested,
    }


def map_and_deduplicate_rows(
    raw_rows: List[Dict[str, Any]],
    column_mapping: Dict[str, str],
    existing_transactions: List[Dict[str, Any]],
    default_currency: str = "USD",
) -> Dict[str, Any]:
    """
    Transform mapped tabular rows into canonical transactions and partition into
    new_transactions vs duplicate_transactions using deterministic SHA-256 hashes.
    """
    existing_hashes = {
        tx.get("dedupHash") or compute_tx_dedup_hash(tx) for tx in (existing_transactions or [])
    }
    seen_in_batch = set()

    new_txs: List[Dict[str, Any]] = []
    dup_txs: List[Dict[str, Any]] = []
    skipped_rows = 0

    def _cell(row: Dict[str, Any], field: str) -> str:
        col = (column_mapping or {}).get(field) or ""
        return str(row.get(col, "")).strip() if col else ""

    ts_ms = int(time.time() * 1000)
    for idx, row in enumerate(raw_rows or []):
        d_iso = format_iso_date(_cell(row, "date"))
        if not d_iso:
            skipped_rows += 1
            continue

        raw_type = _cell(row, "type")
        tx_type = normalize_action_type(raw_type) if raw_type else "BUY"
        ticker = _cell(row, "ticker").upper()
        qty = abs(safe_num(_cell(row, "qty"), 0.0))
        price = abs(safe_num(_cell(row, "price"), 0.0))
        fee = abs(safe_num(_cell(row, "fee"), 0.0))
        fx_actual = safe_num(_cell(row, "fxRateActual"), 0.0)
        cf_ils = safe_num(_cell(row, "cashflowILS"), 0.0)
        raw_ccy = _cell(row, "currency").upper()
        if "₪" in raw_ccy or "שח" in raw_ccy or "ש״ח" in raw_ccy or "ILS" in raw_ccy or "NIS" in raw_ccy:
            ccy = "ILS"
        elif "$" in raw_ccy or "USD" in raw_ccy or "דולר" in raw_ccy:
            ccy = "USD"
        else:
            ccy = "ILS" if tx_type in ("DEPOSIT", "WITHDRAW") and abs(cf_ils) > 0 and price == 0 else default_currency

        if tx_type in ("DEPOSIT", "WITHDRAW") and price == 0 and abs(cf_ils) > 0:
            price = abs(cf_ils)
            qty = 1.0
            ccy = "ILS"

        notes = _cell(row, "notes")

        candidate = {
            "id": f"tx-{ts_ms}-{idx + 1}",
            "date": d_iso,
            "type": tx_type,
            "ticker": ticker,
            "qty": round(qty, 6),
            "price": round(price, 4),
            "currency": ccy,
            "fee": round(fee, 2),
            "fxRateActual": round(fx_actual, 4) if fx_actual > 0 else None,
            "cashflowILS": round(cf_ils, 2) if abs(cf_ils) > 0 else None,
            "notes": notes,
        }
        h = compute_tx_dedup_hash(candidate)
        candidate["dedupHash"] = h

        if h in existing_hashes or h in seen_in_batch:
            dup_txs.append(candidate)
        else:
            seen_in_batch.add(h)
            new_txs.append(candidate)

    return {
        "new_transactions": new_txs,
        "duplicate_transactions": dup_txs,
        "skipped_rows": skipped_rows,
    }
