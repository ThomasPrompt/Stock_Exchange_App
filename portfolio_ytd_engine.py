"""
Portfolio YTD Performance, Bank Reconciliation & FIFO Trade Journal Engine
==========================================================================
100% pure, deterministic, local-only financial calculation module (zero UI,
network, or database coupling) tailored to an Israeli investor holding a
USD-denominated portfolio reported in ILS by an Israeli bank.

Capabilities:
1. Mode A — Bank Summary Quick Reconciliation & Exact USD TWR Telescoping Recovery
2. External Net Cash Flow (ILS & USD, strictly excluding internal trades/dividends)
3. Money-Weighted Return (XIRR via Newton-Raphson + Bisection fallback) & Period MWR
4. Time-Weighted Return (Chain-Linked Sub-Periods with Modified Dietz fallback)
5. Exact Multiplicative FX Attribution (Single-Tranche & Multi-Tranche DCA)
6. Per-Ticker FIFO Closed-Trade Matcher (fee proration, FX reversal, missing-lot guard)
7. Deterministic "3 Data-Driven Lessons" Diagnostic Engine & Anonymized Markdown Brief
"""

from __future__ import annotations

from datetime import date, datetime
import math
from typing import Any, Dict, Iterable, List, Optional, Tuple


# Default editable seed FX rates (USD/ILS)
DEFAULT_FX_SEEDS: Dict[str, Dict[str, float]] = {
    "2025-12-31": {"boi": 3.1900, "market_close": 3.1856},
    "2026-01-01": {"boi": 3.1900, "market_close": 3.1856},
    "2026-03-31": {"boi": 3.0450, "market_close": 3.0410},
    "2026-06-30": {"boi": 2.8110, "market_close": 2.8080},
    "2026-09-30": {"boi": 3.1120, "market_close": 3.1090},
    "2026-12-24": {"boi": 3.3090, "market_close": 3.2994},
    "2026-12-31": {"boi": 3.3090, "market_close": 3.2994},
}


def parse_flexible_date(val: Any) -> Optional[date]:
    """Parse ISO (YYYY-MM-DD) or Israeli/European (DD/MM/YYYY, DD.MM.YY, DD-MM-YYYY) dates."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    raw = str(val).strip()
    if not raw:
        return None
    token = raw.split("T")[0].split(" ")[0].strip()

    for sep in ("-", "/", "."):
        if sep in token:
            parts = token.split(sep)
            if len(parts) == 3 and all(p.isdigit() for p in parts):
                p0, p1, p2 = int(parts[0]), int(parts[1]), int(parts[2])
                try:
                    # ISO: YYYY-MM-DD or YYYY/MM/DD
                    if len(parts[0]) == 4:
                        return date(p0, p1, p2)
                    # Israeli / European: DD/MM/YYYY or DD/MM/YY
                    yr = (2000 + p2) if p2 < 100 else p2
                    return date(yr, p1, p0)
                except ValueError:
                    continue
    return None


def format_iso_date(val: Any) -> str:
    dt = parse_flexible_date(val)
    return dt.strftime("%Y-%m-%d") if dt else ""


def safe_num(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    s = str(val).strip()
    if not s:
        return default
    # Handle accounting parentheses e.g. "(1,234.50)" and currency symbols
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    for ch in ("₪", "$", ",", "%", " ", "\u200e", "\u200f", "ILS", "USD", "ש״ח"):
        s = s.replace(ch, "")
    if s.endswith("-"):
        neg = True
        s = s[:-1]
    try:
        out = float(s)
        if math.isnan(out) or math.isinf(out):
            return default
        return -abs(out) if neg else out
    except ValueError:
        return default


def build_fx_lookup_map(
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
    source: str = "boi",
) -> List[Tuple[date, float, Optional[float]]]:
    """
    Build a sorted list of (date, reference_rate, actual_bank_rate) combining seed rates
    with user-provided FX rows.
    """
    src_key = "market_close" if source == "market_close" else "boi"
    merged: Dict[date, Tuple[float, Optional[float]]] = {}

    for d_str, rates in DEFAULT_FX_SEEDS.items():
        dt = parse_flexible_date(d_str)
        if dt:
            merged[dt] = (float(rates.get(src_key, rates["boi"])), None)

    for row in fx_rows or []:
        dt = parse_flexible_date(row.get("date"))
        if not dt:
            continue
        boi_r = safe_num(row.get("boiRate") or row.get("rate"), 0.0)
        mkt_r = safe_num(row.get("marketCloseRate"), 0.0)
        bank_r = safe_num(row.get("bankRate"), 0.0)
        chosen = mkt_r if (src_key == "market_close" and mkt_r > 0) else (boi_r if boi_r > 0 else mkt_r)
        if chosen > 0:
            merged[dt] = (chosen, bank_r if bank_r > 0 else None)

    return [(d, vals[0], vals[1]) for d, vals in sorted(merged.items(), key=lambda x: x[0])]


def lookup_fx_rate(
    target_date: Any,
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
    source: str = "boi",
    fallback: float = 3.25,
) -> float:
    """Lookup USD/ILS rate on target_date with nearest-prior-date fallback."""
    dt = parse_flexible_date(target_date)
    series = build_fx_lookup_map(fx_rows, source=source)
    if not series:
        return fallback
    if dt is None:
        return series[-1][1]

    prior_rate = series[0][1]
    for row_dt, rate, _ in series:
        if row_dt <= dt:
            prior_rate = rate
        else:
            break
    return prior_rate if prior_rate > 0 else fallback


# ==============================================================================
# 1. MODE A — BANK SUMMARY QUICK RECONCILIATION & TWR TELESCOPING RECOVERY
# ==============================================================================
def reconcile_bank_summary(
    bank_summary: Dict[str, Any],
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
    csv_summary: Optional[Dict[str, float]] = None,
    has_ils_assets_in_ledger: bool = False,
) -> Dict[str, Any]:
    """
    Mode A: Validate Israeli bank YTD summary identity, recover exact USD TWR via
    sub-period FX telescoping cancellation, and diff against CSV-computed figures.
    """
    start_str = format_iso_date(bank_summary.get("bankStartDate")) or "2026-01-01"
    end_str = format_iso_date(bank_summary.get("bankEndDate")) or "2026-12-24"
    start_dt = parse_flexible_date(start_str) or date(2026, 1, 1)
    end_dt = parse_flexible_date(end_str) or date(2026, 12, 24)
    period_days = max((end_dt - start_dt).days, 1)
    is_sub_year = period_days < 360

    v0_ils = safe_num(bank_summary.get("bankV0_ILS"), 0.0)
    net_flow_ils = safe_num(bank_summary.get("bankNetFlow_ILS"), 0.0)
    profit_ils = safe_num(bank_summary.get("bankProfit_ILS"), 0.0)
    v1_ils = safe_num(bank_summary.get("bankV1_ILS"), 0.0)
    twr_ils_pct_input = safe_num(bank_summary.get("bankTwrILS"), 0.0)
    is_100_pct_usd = bool(bank_summary.get("is100PctUSD", True))
    fx_source = str(bank_summary.get("fxSource") or "boi").strip().lower()

    has_bank_input = any(
        abs(x) > 1e-9 for x in (v0_ils, net_flow_ils, profit_ils, v1_ils, twr_ils_pct_input)
    )

    # Resolve FX start & end rates
    manual_fx_start = safe_num(bank_summary.get("fxStart"), 0.0)
    manual_fx_end = safe_num(bank_summary.get("fxEnd"), 0.0)
    if fx_source == "manual":
        fx_start = manual_fx_start if manual_fx_start > 0 else 3.1900
        fx_end = manual_fx_end if manual_fx_end > 0 else 3.3090
    elif fx_source == "market_close":
        fx_start = manual_fx_start if manual_fx_start > 0 else lookup_fx_rate(start_dt, fx_rows, "market_close", 3.1856)
        fx_end = manual_fx_end if manual_fx_end > 0 else lookup_fx_rate(end_dt, fx_rows, "market_close", 3.2994)
    else:
        fx_source = "boi"
        fx_start = manual_fx_start if manual_fx_start > 0 else lookup_fx_rate(start_dt, fx_rows, "boi", 3.1900)
        fx_end = manual_fx_end if manual_fx_end > 0 else lookup_fx_rate(end_dt, fx_rows, "boi", 3.3090)

    # 1. Identity Sanity Check: V1 - (V0 + NetFlow + Profit)
    expected_v1_ils = v0_ils + net_flow_ils + profit_ils
    identity_delta_ils = round(v1_ils - expected_v1_ils, 2)
    identity_holds = abs(identity_delta_ils) <= 1.0

    identity_warning_he = None
    if has_bank_input and not identity_holds:
        identity_warning_he = (
            f"זוהתה אי-התאמה של {identity_delta_ils:+,.2f} ₪ בזהות המאזנית של הבנק "
            f"(V1 ≠ V0 + תזרים + רווח). לרוב הדבר נובע מכך שסעיף 'תזרים ניירות ערך' בבנק כולל העברות פנימיות / "
            f"דיבידנדים במזומן או אינו כולל יתרות עו״ש שקליות/דולריות מחוץ לפיקדון ני״ע."
        )

    # 2. Exact TWR Telescoping Recovery (USD)
    r_fx = ((fx_end / fx_start) - 1.0) if fx_start > 0 else 0.0
    r_twr_ils = twr_ils_pct_input / 100.0
    derived_twr_usd = (((1.0 + r_twr_ils) / (1.0 + r_fx)) - 1.0) if (1.0 + r_fx) > 0 else 0.0

    # Optional secondary annualized returns
    ann_factor = 365.0 / float(period_days)
    ann_twr_ils = ((1.0 + r_twr_ils) ** ann_factor - 1.0) if (1.0 + r_twr_ils) > 0 else -1.0
    ann_twr_usd = ((1.0 + derived_twr_usd) ** ann_factor - 1.0) if (1.0 + derived_twr_usd) > 0 else -1.0

    usd_only_warning_he = None
    if not is_100_pct_usd or has_ils_assets_in_ledger:
        usd_only_warning_he = (
            "שים לב: שחזור TWR דולרי מדויק מתוך TWR שקלי של הבנק מתקיים מתמטית אך ורק כאשר התיק מוחזק "
            "100% בנכסים דולריים. בשילוב ניירות שקליים, נדרש חישוב מלא מנתוני העסקאות (מצב B)."
        )

    # 3. Side-by-side Reconciliation Diff Table vs CSV Ledger
    reconciliation_rows: List[Dict[str, Any]] = []
    reconciliation_causes_he: List[str] = []
    has_csv_comparison = bool(csv_summary and csv_summary.get("has_data"))

    if has_csv_comparison and has_bank_input:
        specs = [
            ("v0_ils", "שווי לתחילת תקופה (V0)", v0_ils, safe_num(csv_summary.get("v0_ils"))),
            ("net_flow_ils", "תזרים ניירות ערך נטו", net_flow_ils, safe_num(csv_summary.get("net_flow_ils"))),
            ("profit_ils", "רווח / הפסד בשקלים", profit_ils, safe_num(csv_summary.get("profit_ils"))),
            ("v1_ils", "שווי לסוף תקופה (V1)", v1_ils, safe_num(csv_summary.get("v1_ils"))),
        ]
        any_gap = False
        for key, label_he, bank_val, csv_val in specs:
            diff_val = round(bank_val - csv_val, 2)
            is_gap = abs(diff_val) > 5.0
            if is_gap:
                any_gap = True
            reconciliation_rows.append(
                {
                    "key": key,
                    "label_he": label_he,
                    "bank_ils": round(bank_val, 2),
                    "csv_ils": round(csv_val, 2),
                    "diff_ils": diff_val,
                    "has_gap": is_gap,
                }
            )

        if any_gap:
            reconciliation_causes_he = [
                "מרווחי המרת מט״ח: פער בין שער ההמרה בפועל בחשבון העו״ש לבין השער היציג של בנק ישראל.",
                "ניכוי מס דיבידנד במקור בארה״ב (לרוב 25% עם טופס W-8BEN) שנרשם בבנק כנטו מול ברוטו.",
                "דמי משמרת / דמי ניהול פיקדון ני״ע שנגבו ישירות מחשבון העו״ש מחוץ לתנועות ניירות הערך.",
                "הבדלי עיתוי שיערוך: שער מט״ח רציף בסגירת מסחר וול-סטריט מול השער היציג האחרון שפורסם.",
            ]

    return {
        "has_bank_input": has_bank_input,
        "bankStartDate": start_str,
        "bankEndDate": end_str,
        "period_days": period_days,
        "is_sub_year": is_sub_year,
        "is100PctUSD": is_100_pct_usd,
        "fxSource": fx_source,
        "fxStart": round(fx_start, 4),
        "fxEnd": round(fx_end, 4),
        "bankV0_ILS": round(v0_ils, 2),
        "bankNetFlow_ILS": round(net_flow_ils, 2),
        "bankProfit_ILS": round(profit_ils, 2),
        "bankV1_ILS": round(v1_ils, 2),
        "expectedV1_ILS": round(expected_v1_ils, 2),
        "identity_delta_ils": identity_delta_ils,
        "identity_holds": identity_holds,
        "identity_warning_he": identity_warning_he,
        "r_fx": r_fx,
        "r_fx_pct": round(r_fx * 100.0, 4),
        "bank_twr_ils": r_twr_ils,
        "bank_twr_ils_pct": round(r_twr_ils * 100.0, 4),
        "derived_twr_usd": derived_twr_usd,
        "derived_twr_usd_pct": round(derived_twr_usd * 100.0, 4),
        "annualized_twr_ils_pct": round(ann_twr_ils * 100.0, 2),
        "annualized_twr_usd_pct": round(ann_twr_usd * 100.0, 2),
        "accuracy_badge_he": "מדויק לתיק 100% דולרי (בכפוף למרווחי המרת מט״ח מול השער היציג)",
        "usd_only_warning_he": usd_only_warning_he,
        "has_csv_comparison": has_csv_comparison,
        "reconciliation_rows": reconciliation_rows,
        "reconciliation_causes_he": reconciliation_causes_he,
    }


# ==============================================================================
# 2. NET EXTERNAL CASH FLOW (STRICTLY DEPOSIT - WITHDRAW)
# ==============================================================================
def resolve_tx_amounts(
    tx: Dict[str, Any],
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
    default_spread_pct: float = 0.0,
) -> Dict[str, float]:
    """Resolve consistent ILS, USD, fee, and FX spread figures for any canonical transaction."""
    tx_date = tx.get("date")
    boi_fx = lookup_fx_rate(tx_date, fx_rows, source="boi", fallback=3.25)
    actual_fx = safe_num(tx.get("fxRateActual"), 0.0)
    fx = actual_fx if actual_fx > 0 else boi_fx

    currency = str(tx.get("currency") or "USD").strip().upper()
    qty = abs(safe_num(tx.get("qty"), 0.0))
    price = abs(safe_num(tx.get("price"), 0.0))
    fee_raw = abs(safe_num(tx.get("fee"), 0.0))
    cash_ils_explicit = safe_num(tx.get("cashflowILS"), 0.0)

    if currency == "ILS":
        gross_ils = abs(cash_ils_explicit) if abs(cash_ils_explicit) > 0 else (qty * price if qty * price > 0 else price)
        fee_ils = fee_raw
        fee_usd = (fee_ils / fx) if fx > 0 else 0.0
        gross_usd = (gross_ils / fx) if fx > 0 else 0.0
    else:
        gross_usd = (qty * price) if (qty > 0 and price > 0) else (
            abs(cash_ils_explicit) / fx if (abs(cash_ils_explicit) > 0 and fx > 0) else price
        )
        fee_usd = fee_raw
        fee_ils = fee_usd * fx
        gross_ils = abs(cash_ils_explicit) if abs(cash_ils_explicit) > 0 else (gross_usd * fx)

    # Estimate FX conversion spread cost in ILS when actual bank FX differs from BOI rate
    spread_ils = 0.0
    tx_type = str(tx.get("type") or "").upper()
    if actual_fx > 0 and boi_fx > 0 and tx_type in ("DEPOSIT", "WITHDRAW", "FX_CONVERT", "BUY", "SELL"):
        spread_ils = abs(actual_fx - boi_fx) * gross_usd
    elif tx_type in ("DEPOSIT", "WITHDRAW", "FX_CONVERT") and default_spread_pct > 0 and currency == "ILS":
        spread_ils = gross_ils * (default_spread_pct / 100.0)

    return {
        "fx": fx,
        "boi_fx": boi_fx,
        "gross_usd": gross_usd,
        "gross_ils": gross_ils,
        "fee_usd": fee_usd,
        "fee_ils": fee_ils,
        "spread_ils": spread_ils,
    }


def compute_net_cashflow(
    transactions: Iterable[Dict[str, Any]],
    start_date: Optional[Any] = None,
    end_date: Optional[Any] = None,
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Compute Net External Cash Flow = Sum(DEPOSIT) - Sum(WITHDRAW) in ILS & USD.
    Strictly excludes internal BUY, SELL, DIVIDEND, FEE, and FX_CONVERT rows.
    """
    s_dt = parse_flexible_date(start_date)
    e_dt = parse_flexible_date(end_date)

    dep_ils = 0.0
    wdr_ils = 0.0
    dep_usd = 0.0
    wdr_usd = 0.0
    flows: List[Dict[str, Any]] = []

    for tx in transactions or []:
        t_type = str(tx.get("type") or "").strip().upper()
        if t_type not in ("DEPOSIT", "WITHDRAW"):
            continue
        dt = parse_flexible_date(tx.get("date"))
        if not dt:
            continue
        if s_dt and dt < s_dt:
            continue
        if e_dt and dt > e_dt:
            continue

        amt = resolve_tx_amounts(tx, fx_rows=fx_rows)
        val_ils = amt["gross_ils"]
        val_usd = amt["gross_usd"]

        if t_type == "DEPOSIT":
            dep_ils += val_ils
            dep_usd += val_usd
            sign = 1.0
        else:
            wdr_ils += val_ils
            wdr_usd += val_usd
            sign = -1.0

        flows.append(
            {
                "date": dt.strftime("%Y-%m-%d"),
                "date_obj": dt,
                "type": t_type,
                "signed_ils": sign * val_ils,
                "signed_usd": sign * val_usd,
                "fx": amt["fx"],
            }
        )

    flows.sort(key=lambda x: x["date_obj"])
    return {
        "deposits_ils": round(dep_ils, 2),
        "withdrawals_ils": round(wdr_ils, 2),
        "net_cashflow_ils": round(dep_ils - wdr_ils, 2),
        "deposits_usd": round(dep_usd, 2),
        "withdrawals_usd": round(wdr_usd, 2),
        "net_cashflow_usd": round(dep_usd - wdr_usd, 2),
        "flow_events": flows,
    }


# ==============================================================================
# 3. XIRR (NEWTON-RAPHSON + BISECTION FALLBACK) & TWR (CHAIN-LINKED / DIETZ)
# ==============================================================================
def solve_xirr(cashflows: Iterable[Tuple[Any, float]]) -> Optional[float]:
    """
    Compute annualized XIRR for dated cash flows (investor perspective:
    starting value & deposits negative; withdrawals & ending value positive).
    Returns annualized rate as a decimal (e.g., 0.125 for +12.5%), or None if undefined.
    """
    by_date: Dict[date, float] = {}
    for d_raw, amount in cashflows or []:
        dt = parse_flexible_date(d_raw)
        val = safe_num(amount, 0.0)
        if dt is None or abs(val) < 1e-9:
            continue
        by_date[dt] = by_date.get(dt, 0.0) + val

    if len(by_date) < 2:
        return None

    items = sorted(by_date.items(), key=lambda kv: kv[0])
    vals = [v for _, v in items]
    if not (any(v < 0 for v in vals) and any(v > 0 for v in vals)):
        return None

    d0 = items[0][0]
    total_days = (items[-1][0] - d0).days
    if total_days <= 0:
        return None

    years = [((d - d0).days / 365.0) for d, _ in items]

    def npv(rate: float) -> float:
        if rate <= -1.0:
            return float("inf")
        base = 1.0 + rate
        total = 0.0
        for cf, t in zip(vals, years):
            if t == 0.0:
                total += cf
            else:
                total += cf / (base ** t)
        return total

    def d_npv(rate: float) -> float:
        base = 1.0 + rate
        total = 0.0
        for cf, t in zip(vals, years):
            if t != 0.0:
                total -= (t * cf) / (base ** (t + 1.0))
        return total

    sum_pos = sum(v for v in vals if v > 0)
    sum_neg = abs(sum(v for v in vals if v < 0))
    span_yr = max(total_days / 365.0, 1.0 / 365.0)
    try:
        raw_guess = (sum_pos / max(sum_neg, 1e-9)) ** (1.0 / min(max(span_yr, 0.1), 10.0)) - 1.0
    except Exception:
        raw_guess = 0.08
    guess = min(max(raw_guess, -0.85), 5.0)

    # Phase 1: Newton-Raphson
    r = guess
    scale = max(sum_neg, sum_pos, 1.0)
    tol = 1e-8 * scale
    for _ in range(60):
        f_val = npv(r)
        if abs(f_val) <= tol:
            return float(r)
        df_val = d_npv(r)
        if abs(df_val) < 1e-14:
            break
        step = f_val / df_val
        r_next = r - step
        if r_next <= -0.99999:
            r_next = (r - 0.99999) / 2.0
        elif r_next > 1000.0:
            r_next = min(r * 2.0 + 1.0, 1000.0)
        if abs(r_next - r) < 1e-11 and abs(npv(r_next)) <= tol * 10:
            return float(r_next)
        r = r_next

    # Phase 2: Bracketed Bisection Fallback across wide return grid
    grid = [
        -0.9995, -0.99, -0.95, -0.9, -0.75, -0.5, -0.25, -0.1,
        0.0, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 15.0, 50.0, 250.0, 1000.0,
    ]
    lo: Optional[float] = None
    hi: Optional[float] = None
    prev_pt = grid[0]
    f_prev = npv(prev_pt)
    if abs(f_prev) <= tol:
        return float(prev_pt)
    for pt in grid[1:]:
        f_curr = npv(pt)
        if abs(f_curr) <= tol:
            return float(pt)
        if (f_prev < 0.0 < f_curr) or (f_prev > 0.0 > f_curr):
            lo, hi = prev_pt, pt
            break
        prev_pt = pt
        f_prev = f_curr
    else:
        return None

    f_lo = npv(lo)
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        f_mid = npv(mid)
        if abs(f_mid) <= tol or (hi - lo) < 1e-11:
            return float(mid)
        if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
            lo = mid
            f_lo = f_mid
        else:
            hi = mid
    return float(0.5 * (lo + hi))


def compute_period_mwr_from_xirr(xirr: Optional[float], period_days: int) -> Optional[float]:
    """Convert annualized XIRR into actual cumulative period MWR over period_days."""
    if xirr is None or period_days <= 0 or (1.0 + xirr) <= 0:
        return None
    return (1.0 + xirr) ** (float(period_days) / 365.0) - 1.0


def compute_twr(
    start_date: Any,
    end_date: Any,
    v0: float,
    v1: float,
    dated_flows: Iterable[Tuple[Any, float]],
    valuation_points: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Compute Time-Weighted Return (TWR):
    - Uses exact sub-period Chain-Linking when pre/post valuation snapshots exist on flow dates.
    - Falls back cleanly to Modified Dietz when intermediate same-day snapshots are absent.

    Convention for dated_flows: external investor deposits are POSITIVE (+deposit into portfolio),
    withdrawals are NEGATIVE (-withdrawal from portfolio).
    Convention for valuation_points: {YYYY-MM-DD: portfolio_value_END_OF_DAY_post_flow}.
    """
    s_dt = parse_flexible_date(start_date)
    e_dt = parse_flexible_date(end_date)
    if not s_dt or not e_dt or e_dt < s_dt:
        return {"twr": 0.0, "twr_pct": 0.0, "method": "EMPTY", "badge_he": "אין נתוני תקופה"}

    total_days = max((e_dt - s_dt).days, 1)

    flows_by_date: Dict[date, float] = {}
    for d_raw, cf in dated_flows or []:
        dt = parse_flexible_date(d_raw)
        val = safe_num(cf, 0.0)
        if not dt or abs(val) < 1e-9:
            continue
        if s_dt < dt <= e_dt:
            flows_by_date[dt] = flows_by_date.get(dt, 0.0) + val
        elif dt == s_dt:
            # Same-day opening deposit adds directly to starting capital base
            v0 += val

    if v0 <= 0 and not flows_by_date:
        return {"twr": 0.0, "twr_pct": 0.0, "method": "EMPTY", "badge_he": "חסר שווי פתיחה"}

    # No mid-period flows -> exact single-period return
    if not flows_by_date and v0 > 0:
        r = (v1 / v0) - 1.0
        return {
            "twr": r,
            "twr_pct": round(r * 100.0, 4),
            "method": "CHAIN_LINKED",
            "badge_he": "TWR מדויק (ללא הפקדות ביניים)",
        }

    # Check if every mid-period flow date has an EOD snapshot in valuation_points
    snaps: Dict[date, float] = {}
    for k, val in (valuation_points or {}).items():
        kd = parse_flexible_date(k)
        if kd:
            snaps[kd] = safe_num(val, 0.0)

    flow_dates = sorted(flows_by_date.keys())
    can_chain = v0 > 0 and all((fd in snaps and snaps[fd] > 0) for fd in flow_dates if fd < e_dt)

    if can_chain:
        compound = 1.0
        prev_post_val = v0
        valid_chain = True
        for fd in flow_dates:
            cf = flows_by_date[fd]
            eod_post_flow = v1 if fd == e_dt else snaps[fd]
            pre_flow_val = eod_post_flow - cf
            if prev_post_val <= 0 or pre_flow_val < 0:
                valid_chain = False
                break
            sub_r = (pre_flow_val / prev_post_val) - 1.0
            compound *= 1.0 + sub_r
            prev_post_val = eod_post_flow

        if valid_chain and flow_dates[-1] < e_dt:
            if prev_post_val > 0:
                compound *= v1 / prev_post_val
            else:
                valid_chain = False

        if valid_chain:
            r_twr = compound - 1.0
            return {
                "twr": r_twr,
                "twr_pct": round(r_twr * 100.0, 4),
                "method": "CHAIN_LINKED",
                "badge_he": "Chain-Linked TWR (שרשור תתי-תקופות מדויק)",
            }

    # Fallback: Modified Dietz
    net_cf = sum(flows_by_date.values())
    weighted_cf = 0.0
    for fd, cf in flows_by_date.items():
        days_elapsed = (fd - s_dt).days
        weight = max(min(float(total_days - days_elapsed) / float(total_days), 1.0), 0.0)
        weighted_cf += weight * cf

    denom = v0 + weighted_cf
    if denom <= 1e-9:
        return {
            "twr": 0.0,
            "twr_pct": 0.0,
            "method": "MODIFIED_DIETZ",
            "badge_he": "Modified Dietz (הון ממוצע אפסי)",
        }

    r_dietz = (v1 - v0 - net_cf) / denom
    return {
        "twr": r_dietz,
        "twr_pct": round(r_dietz * 100.0, 4),
        "method": "MODIFIED_DIETZ",
        "badge_he": "Modified Dietz (קירוב TWR ללא צילומי שווי ביניים)",
    }


# ==============================================================================
# 4. MULTIPLICATIVE FX ATTRIBUTION (SINGLE-TRANCHE & MULTI-TRANCHE DCA)
# ==============================================================================
def compute_single_tranche_fx_attribution(
    v0_ils: float,
    fx0: float,
    fx1: float,
    r_usd: float,
) -> Dict[str, float]:
    """
    Exact multiplicative FX attribution for capital V0_ILS over [FX0 -> FX1] with USD return R_USD:
      R_ILS = (1 + R_USD) * (1 + R_FX) - 1
      pureAssetILS = V0_ILS * R_USD
      pureFxILS    = V0_ILS * R_FX
      crossILS     = V0_ILS * R_USD * R_FX
      Invariant: pureAssetILS + pureFxILS + crossILS === totalGainILS (within 0.01 ILS).
    """
    v0_ils = safe_num(v0_ils, 0.0)
    fx0 = safe_num(fx0, 0.0)
    fx1 = safe_num(fx1, 0.0)
    r_usd = safe_num(r_usd, 0.0)

    if fx0 <= 0 or fx1 <= 0:
        return {
            "v0_ils": round(v0_ils, 2),
            "r_usd": r_usd,
            "r_fx": 0.0,
            "r_ils": r_usd,
            "pureAssetILS": round(v0_ils * r_usd, 2),
            "pureFxILS": 0.0,
            "crossILS": 0.0,
            "totalGainILS": round(v0_ils * r_usd, 2),
            "v1_ils": round(v0_ils * (1.0 + r_usd), 2),
        }

    r_fx = (fx1 / fx0) - 1.0
    r_ils = (1.0 + r_usd) * (1.0 + r_fx) - 1.0

    pure_asset = v0_ils * r_usd
    pure_fx = v0_ils * r_fx
    cross = v0_ils * r_usd * r_fx
    total_gain = pure_asset + pure_fx + cross

    return {
        "v0_ils": round(v0_ils, 2),
        "fx0": round(fx0, 4),
        "fx1": round(fx1, 4),
        "r_usd": r_usd,
        "r_usd_pct": round(r_usd * 100.0, 4),
        "r_fx": r_fx,
        "r_fx_pct": round(r_fx * 100.0, 4),
        "r_ils": r_ils,
        "r_ils_pct": round(r_ils * 100.0, 4),
        "pureAssetILS": round(pure_asset, 2),
        "pureFxILS": round(pure_fx, 2),
        "crossILS": round(cross, 2),
        "totalGainILS": round(total_gain, 2),
        "v1_ils": round(v0_ils + total_gain, 2),
    }


def compute_portfolio_fx_attribution(
    v0_usd: float,
    fx0: float,
    v1_usd: float,
    fx1: float,
    flow_events: Optional[Iterable[Dict[str, Any]]] = None,
    xirr_ils: Optional[float] = None,
    xirr_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Generalized multi-tranche ILS monetary decomposition handling mid-year DCA deposits/withdrawals
    at varying USD/ILS rates so:
      pureAssetILS + pureFxILS + crossILS === totalGainILS (within <= 0.01 ILS).

    Mathematics:
      Initial capital + each external flow tranche k has USD principal U_k entering at FX_k (ILS cost C_k = U_k * FX_k).
      At period end (FX1), total contributed USD principal is U_total = V0_USD + sum(U_k),
      and total USD gain is G_USD = V1_USD - U_total.
      Allocating USD return across tranches (or exact sum):
        - Pure FX effect on contributed principal: sum_k U_k * (FX1 - FX_k) = sum_k C_k * ((FX1 / FX_k) - 1)
        - Pure USD asset gain valued at entry weighted FX_entry_avg (where FX_entry_avg = sum(C_k) / U_total):
            pureAssetILS = G_USD * FX_entry_avg
        - Cross effect (FX change from FX_entry_avg to FX1 on USD asset gain G_USD):
            crossILS = G_USD * (FX1 - FX_entry_avg)
      Verify exact identity:
        pureAssetILS + pureFxILS + crossILS
          = G_USD * FX_entry_avg + [U_total * FX1 - sum(C_k)] + G_USD * (FX1 - FX_entry_avg)
          = (U_total + G_USD) * FX1 - sum(C_k)
          = V1_USD * FX1 - (V0_ILS + NetFlow_ILS)
          === V1_ILS - V0_ILS - NetFlow_ILS === totalGainILS!
      And when there are zero mid-year flows (U_total = V0_USD, FX_entry_avg = FX0, G_USD = V0_USD * R_USD):
        pureAssetILS = V0_ILS * R_USD
        pureFxILS    = V0_ILS * R_FX
        crossILS     = V0_ILS * R_USD * R_FX
      Reducing 100% identically to the single-tranche textbook formula!
    """
    v0_usd = safe_num(v0_usd, 0.0)
    v1_usd = safe_num(v1_usd, 0.0)
    fx0 = safe_num(fx0, 3.19) if safe_num(fx0, 0.0) > 0 else 3.19
    fx1 = safe_num(fx1, 3.309) if safe_num(fx1, 0.0) > 0 else 3.309

    v0_ils = v0_usd * fx0
    v1_ils = v1_usd * fx1

    net_flow_usd = 0.0
    net_flow_ils = 0.0
    pure_fx_flows_ils = 0.0

    for ev in flow_events or []:
        u_k = safe_num(ev.get("signed_usd"), 0.0)
        c_k = safe_num(ev.get("signed_ils"), 0.0)
        net_flow_usd += u_k
        net_flow_ils += c_k
        pure_fx_flows_ils += u_k * fx1 - c_k

    u_total = v0_usd + net_flow_usd
    c_total = v0_ils + net_flow_ils
    g_usd = v1_usd - u_total

    r_fx_period = (fx1 / fx0) - 1.0
    pure_fx_initial = v0_usd * (fx1 - fx0)
    pure_fx_ils = pure_fx_initial + pure_fx_flows_ils

    if abs(u_total) > 1e-9:
        fx_entry_avg = c_total / u_total
    else:
        fx_entry_avg = fx0

    pure_asset_ils = g_usd * fx_entry_avg
    cross_ils = g_usd * (fx1 - fx_entry_avg)
    total_gain_ils = v1_ils - c_total

    residual_fx_xirr: Optional[float] = None
    if xirr_ils is not None and xirr_usd is not None and (1.0 + xirr_usd) > 1e-9:
        residual_fx_xirr = ((1.0 + xirr_ils) / (1.0 + xirr_usd)) - 1.0

    p_asset_r = round(pure_asset_ils, 2)
    p_fx_r = round(pure_fx_ils, 2)
    tot_gain_r = round(total_gain_ils, 2)
    # Absorb sub-agora rounding into crossILS so pureAssetILS + pureFxILS + crossILS === totalGainILS
    cross_r = round(tot_gain_r - p_asset_r - p_fx_r, 2)

    return {
        "fx0": round(fx0, 4),
        "fx1": round(fx1, 4),
        "r_fx_period": r_fx_period,
        "r_fx_period_pct": round(r_fx_period * 100.0, 4),
        "pureAssetILS": p_asset_r,
        "pureFxILS": p_fx_r,
        "pureFxInitialILS": round(pure_fx_initial, 2),
        "pureFxFlowsILS": round(pure_fx_flows_ils, 2),
        "crossILS": cross_r,
        "totalGainILS": tot_gain_r,
        "totalGainUSD": round(g_usd, 2),
        "invariant_diff_ils": round((p_asset_r + p_fx_r + cross_r) - tot_gain_r, 2),
        "residual_fx_xirr": residual_fx_xirr,
        "residual_fx_xirr_pct": round(residual_fx_xirr * 100.0, 4) if residual_fx_xirr is not None else None,
    }


# ==============================================================================
# 5. PER-TICKER FIFO CLOSED-TRADE MATCHER & JOURNAL METRICS
# ==============================================================================
def match_closed_trades_fifo(
    transactions: Iterable[Dict[str, Any]],
    fx_rows: Optional[Iterable[Dict[str, Any]]] = None,
    default_spread_pct: float = 0.0,
    filter_start_date: Optional[Any] = None,
    filter_end_date: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Match BUY and SELL transactions per ticker using strict FIFO queues:
    - Prorates buy and sell commissions across partial fills.
    - Computes exact USD & ILS cost, proceeds, P&L, FX impact, and fxReversal flag.
    - Never crashes when a SELL has no matching BUY lot — flags 'חסרה שכבת קנייה פותחת'.
    - Returns closed trades, remaining open FIFO lots, and aggregate journal KPIs.
    """
    s_filter = parse_flexible_date(filter_start_date)
    e_filter = parse_flexible_date(filter_end_date)

    # Sort all transactions chronologically; on same day process BUY before SELL
    type_priority = {"DEPOSIT": 0, "FX_CONVERT": 1, "BUY": 2, "DIVIDEND": 3, "SELL": 4, "FEE": 5, "WITHDRAW": 6}
    indexed_txs: List[Tuple[date, int, int, Dict[str, Any]]] = []
    for idx, tx in enumerate(transactions or []):
        dt = parse_flexible_date(tx.get("date"))
        if not dt:
            continue
        if e_filter and dt > e_filter:
            continue
        t_type = str(tx.get("type") or "").strip().upper()
        indexed_txs.append((dt, type_priority.get(t_type, 9), idx, tx))

    indexed_txs.sort(key=lambda item: (item[0], item[1], item[2]))

    lots_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
    closed_trades: List[Dict[str, Any]] = []
    extra_fees_ils = 0.0
    total_fx_spread_ils = 0.0
    trade_seq = 0

    for dt, _, _, tx in indexed_txs:
        t_type = str(tx.get("type") or "").strip().upper()
        ticker = str(tx.get("ticker") or "").strip().upper()
        amt = resolve_tx_amounts(tx, fx_rows=fx_rows, default_spread_pct=default_spread_pct)

        in_window = (s_filter is None or dt >= s_filter) and (e_filter is None or dt <= e_filter)
        if in_window:
            total_fx_spread_ils += amt["spread_ils"]
            if t_type == "FEE":
                extra_fees_ils += amt["fee_ils"] if amt["fee_ils"] > 0 else amt["gross_ils"]

        if t_type == "BUY" and ticker:
            qty = abs(safe_num(tx.get("qty"), 0.0))
            if qty <= 1e-9:
                continue
            unit_price_usd = amt["gross_usd"] / qty
            fee_usd_per_unit = amt["fee_usd"] / qty
            lots_by_ticker.setdefault(ticker, []).append(
                {
                    "lot_id": str(tx.get("id") or f"lot-{ticker}-{dt}"),
                    "date": dt,
                    "ticker": ticker,
                    "qty_remaining": qty,
                    "qty_orig": qty,
                    "price_usd": unit_price_usd,
                    "fee_usd_per_unit": fee_usd_per_unit,
                    "fx_rate": amt["fx"],
                }
            )

        elif t_type == "SELL" and ticker:
            sell_qty = abs(safe_num(tx.get("qty"), 0.0))
            if sell_qty <= 1e-9:
                continue
            sell_unit_price_usd = amt["gross_usd"] / sell_qty
            sell_fee_total_usd = amt["fee_usd"]
            sell_fx = amt["fx"]
            queue = lots_by_ticker.setdefault(ticker, [])
            rem_to_match = sell_qty

            while rem_to_match > 1e-9 and queue:
                lot = queue[0]
                matched_qty = min(rem_to_match, lot["qty_remaining"])
                lot["qty_remaining"] -= matched_qty
                rem_to_match -= matched_qty
                if lot["qty_remaining"] <= 1e-9:
                    queue.pop(0)

                if not in_window:
                    continue

                trade_seq += 1
                buy_fee_usd = matched_qty * lot["fee_usd_per_unit"]
                sell_fee_usd = (matched_qty / sell_qty) * sell_fee_total_usd

                cost_usd = (matched_qty * lot["price_usd"]) + buy_fee_usd
                proceeds_usd = (matched_qty * sell_unit_price_usd) - sell_fee_usd
                pnl_usd = proceeds_usd - cost_usd

                open_fx = lot["fx_rate"]
                cost_ils = cost_usd * open_fx
                proceeds_ils = proceeds_usd * sell_fx
                pnl_ils = proceeds_ils - cost_ils

                fees_usd = buy_fee_usd + sell_fee_usd
                fees_ils = (buy_fee_usd * open_fx) + (sell_fee_usd * sell_fx)
                fx_impact_ils = pnl_ils - (pnl_usd * open_fx)
                fx_reversal = bool(
                    (pnl_usd > 0.01 and pnl_ils < -0.01) or (pnl_usd < -0.01 and pnl_ils > 0.01)
                )
                reversal_type = None
                if pnl_usd > 0.01 and pnl_ils < -0.01:
                    reversal_type = "USD_GAIN_ILS_LOSS"
                elif pnl_usd < -0.01 and pnl_ils > 0.01:
                    reversal_type = "USD_LOSS_ILS_GAIN"

                holding_days = max((dt - lot["date"]).days, 0)
                ret_usd_pct = ((proceeds_usd / cost_usd) - 1.0) * 100.0 if cost_usd > 0 else 0.0
                ret_ils_pct = ((proceeds_ils / cost_ils) - 1.0) * 100.0 if cost_ils > 0 else 0.0

                closed_trades.append(
                    {
                        "id": f"ct-{trade_seq}",
                        "sellTxId": str(tx.get("id") or ""),
                        "openLotId": lot["lot_id"],
                        "ticker": ticker,
                        "openDate": lot["date"].strftime("%Y-%m-%d"),
                        "closeDate": dt.strftime("%Y-%m-%d"),
                        "holdingDays": holding_days,
                        "qty": round(matched_qty, 6),
                        "openPriceUSD": round(lot["price_usd"], 4),
                        "closePriceUSD": round(sell_unit_price_usd, 4),
                        "openFx": round(open_fx, 4),
                        "closeFx": round(sell_fx, 4),
                        "costUSD": round(cost_usd, 2),
                        "proceedsUSD": round(proceeds_usd, 2),
                        "pnlUSD": round(pnl_usd, 2),
                        "returnUSD_pct": round(ret_usd_pct, 2),
                        "costILS": round(cost_ils, 2),
                        "proceedsILS": round(proceeds_ils, 2),
                        "pnlILS": round(pnl_ils, 2),
                        "returnILS_pct": round(ret_ils_pct, 2),
                        "feesUSD": round(fees_usd, 2),
                        "feesILS": round(fees_ils, 2),
                        "fxImpactILS": round(fx_impact_ils, 2),
                        "fxReversal": fx_reversal,
                        "fxReversalType": reversal_type,
                        "missingOpeningLot": False,
                        "warningHe": None,
                    }
                )

            if rem_to_match > 1e-9 and in_window:
                trade_seq += 1
                unmatched_sell_fee_usd = (rem_to_match / sell_qty) * sell_fee_total_usd
                proceeds_usd = (rem_to_match * sell_unit_price_usd) - unmatched_sell_fee_usd
                proceeds_ils = proceeds_usd * sell_fx
                closed_trades.append(
                    {
                        "id": f"ct-unmatched-{trade_seq}",
                        "sellTxId": str(tx.get("id") or ""),
                        "openLotId": None,
                        "ticker": ticker,
                        "openDate": "",
                        "closeDate": dt.strftime("%Y-%m-%d"),
                        "holdingDays": 0,
                        "qty": round(rem_to_match, 6),
                        "openPriceUSD": 0.0,
                        "closePriceUSD": round(sell_unit_price_usd, 4),
                        "openFx": 0.0,
                        "closeFx": round(sell_fx, 4),
                        "costUSD": 0.0,
                        "proceedsUSD": round(proceeds_usd, 2),
                        "pnlUSD": 0.0,
                        "returnUSD_pct": 0.0,
                        "costILS": 0.0,
                        "proceedsILS": round(proceeds_ils, 2),
                        "pnlILS": 0.0,
                        "returnILS_pct": 0.0,
                        "feesUSD": round(unmatched_sell_fee_usd, 2),
                        "feesILS": round(unmatched_sell_fee_usd * sell_fx, 2),
                        "fxImpactILS": 0.0,
                        "fxReversal": False,
                        "fxReversalType": None,
                        "missingOpeningLot": True,
                        "warningHe": "חסרה שכבת קנייה פותחת",
                    }
                )

    open_positions_summary: List[Dict[str, Any]] = []
    for sym, q_lots in sorted(lots_by_ticker.items()):
        rem_qty = sum(l["qty_remaining"] for l in q_lots)
        if rem_qty <= 1e-9:
            continue
        cost_usd = sum(l["qty_remaining"] * (l["price_usd"] + l["fee_usd_per_unit"]) for l in q_lots)
        cost_ils = sum(l["qty_remaining"] * (l["price_usd"] + l["fee_usd_per_unit"]) * l["fx_rate"] for l in q_lots)
        open_positions_summary.append(
            {
                "ticker": sym,
                "qty": round(rem_qty, 6),
                "avgCostUSD": round(cost_usd / rem_qty, 4),
                "totalCostUSD": round(cost_usd, 2),
                "totalCostILS": round(cost_ils, 2),
            }
        )

    metrics = compute_journal_metrics(
        closed_trades,
        extra_fees_ils=extra_fees_ils,
        estimated_fx_spread_ils=total_fx_spread_ils,
    )

    return {
        "closed_trades": closed_trades,
        "open_lots": open_positions_summary,
        "metrics": metrics,
    }


def compute_journal_metrics(
    closed_trades: Iterable[Dict[str, Any]],
    extra_fees_ils: float = 0.0,
    estimated_fx_spread_ils: float = 0.0,
) -> Dict[str, Any]:
    """Compute aggregate closed-trade KPIs safely handling 0 trades and 0-loss Profit Factor."""
    all_rows = list(closed_trades or [])
    matched = [t for t in all_rows if not t.get("missingOpeningLot")]
    unmatched_count = sum(1 for t in all_rows if t.get("missingOpeningLot"))

    count = len(matched)
    trade_fees_ils = sum(safe_num(t.get("feesILS")) for t in all_rows) + safe_num(extra_fees_ils)
    spread_ils = safe_num(estimated_fx_spread_ils)
    total_fees_and_spread_ils = trade_fees_ils + spread_ils

    if count == 0:
        return {
            "total_trades": 0,
            "unmatched_sells_count": unmatched_count,
            "wins_count": 0,
            "losses_count": 0,
            "win_rate_pct": 0.0,
            "win_rate_usd_pct": 0.0,
            "avg_win_ils": 0.0,
            "avg_loss_ils": 0.0,
            "avg_win_usd": 0.0,
            "avg_loss_usd": 0.0,
            "risk_reward_ratio": None,
            "risk_reward_display": "--",
            "profit_factor": None,
            "profit_factor_display": "--",
            "expectancy_ils": 0.0,
            "expectancy_usd": 0.0,
            "net_pnl_ils": 0.0,
            "net_pnl_usd": 0.0,
            "gross_wins_ils": 0.0,
            "gross_losses_ils": 0.0,
            "total_fees_ils": round(trade_fees_ils, 2),
            "estimated_fx_spread_ils": round(spread_ils, 2),
            "total_fees_and_spread_ils": round(total_fees_and_spread_ils, 2),
            "fee_drag_pct": 0.0,
            "fx_reversals_count": 0,
        }

    wins_ils = [t for t in matched if t["pnlILS"] > 0]
    losses_ils = [t for t in matched if t["pnlILS"] < 0]
    wins_usd = [t for t in matched if t["pnlUSD"] > 0]
    losses_usd = [t for t in matched if t["pnlUSD"] < 0]

    win_rate_pct = (len(wins_ils) / count) * 100.0
    win_rate_usd_pct = (len(wins_usd) / count) * 100.0

    sum_wins_ils = sum(t["pnlILS"] for t in wins_ils)
    sum_losses_ils = abs(sum(t["pnlILS"] for t in losses_ils))
    gross_wins_before_fees_ils = sum(t["pnlILS"] + t["feesILS"] for t in matched if (t["pnlILS"] + t["feesILS"]) > 0)

    avg_win_ils = (sum_wins_ils / len(wins_ils)) if wins_ils else 0.0
    avg_loss_ils = (sum_losses_ils / len(losses_ils)) if losses_ils else 0.0

    sum_wins_usd = sum(t["pnlUSD"] for t in wins_usd)
    sum_losses_usd = abs(sum(t["pnlUSD"] for t in losses_usd))
    avg_win_usd = (sum_wins_usd / len(wins_usd)) if wins_usd else 0.0
    avg_loss_usd = (sum_losses_usd / len(losses_usd)) if losses_usd else 0.0

    if avg_loss_ils > 1e-9:
        rr_ratio: Optional[float] = round(avg_win_ils / avg_loss_ils, 2)
        rr_disp = f"{rr_ratio:.2f}"
    elif avg_win_ils > 0:
        rr_ratio = None
        rr_disp = "∞"
    else:
        rr_ratio = 0.0
        rr_disp = "0.00"

    if sum_losses_ils > 1e-9:
        pf: Optional[float] = round(sum_wins_ils / sum_losses_ils, 2)
        pf_disp = f"{pf:.2f}"
    elif sum_wins_ils > 0:
        pf = None
        pf_disp = "∞ (ללא הפסדים)"
    else:
        pf = 0.0
        pf_disp = "0.00"

    net_pnl_ils = sum(t["pnlILS"] for t in matched)
    net_pnl_usd = sum(t["pnlUSD"] for t in matched)
    expectancy_ils = net_pnl_ils / count
    expectancy_usd = net_pnl_usd / count

    denom_gross = max(gross_wins_before_fees_ils, sum_wins_ils)
    fee_drag_pct = ((total_fees_and_spread_ils / denom_gross) * 100.0) if denom_gross > 1e-9 else 0.0
    fx_reversals_count = sum(1 for t in matched if t.get("fxReversal"))

    return {
        "total_trades": count,
        "unmatched_sells_count": unmatched_count,
        "wins_count": len(wins_ils),
        "losses_count": len(losses_ils),
        "win_rate_pct": round(win_rate_pct, 1),
        "win_rate_usd_pct": round(win_rate_usd_pct, 1),
        "avg_win_ils": round(avg_win_ils, 2),
        "avg_loss_ils": round(avg_loss_ils, 2),
        "avg_win_usd": round(avg_win_usd, 2),
        "avg_loss_usd": round(avg_loss_usd, 2),
        "risk_reward_ratio": rr_ratio,
        "risk_reward_display": rr_disp,
        "profit_factor": pf,
        "profit_factor_display": pf_disp,
        "expectancy_ils": round(expectancy_ils, 2),
        "expectancy_usd": round(expectancy_usd, 2),
        "net_pnl_ils": round(net_pnl_ils, 2),
        "net_pnl_usd": round(net_pnl_usd, 2),
        "gross_wins_ils": round(sum_wins_ils, 2),
        "gross_losses_ils": round(sum_losses_ils, 2),
        "total_fees_ils": round(trade_fees_ils, 2),
        "estimated_fx_spread_ils": round(spread_ils, 2),
        "total_fees_and_spread_ils": round(total_fees_and_spread_ils, 2),
        "fee_drag_pct": round(fee_drag_pct, 2),
        "fx_reversals_count": fx_reversals_count,
    }


# ==============================================================================
# 6. DETERMINISTIC "3 DATA-DRIVEN LESSONS" ENGINE & ANONYMIZED AI EXPORT
# ==============================================================================
def generate_top_3_lessons(
    closed_trades: Iterable[Dict[str, Any]],
    journal_metrics: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Rule-based diagnostic engine (100% deterministic, zero LLM calls) evaluating 5
    portfolio friction & behavioral patterns, ranking the top 3 highest-impact lessons
    by ILS impact with exact numbers and linked trade IDs.
    """
    all_rows = list(closed_trades or [])
    matched = [t for t in all_rows if not t.get("missingOpeningLot")]
    candidates: List[Dict[str, Any]] = []

    if not matched:
        return []

    total_fees_spread = safe_num(journal_metrics.get("total_fees_and_spread_ils"), 0.0)
    fee_drag_pct = safe_num(journal_metrics.get("fee_drag_pct"), 0.0)

    # Rule 1: Fee & FX Conversion Spread Drag
    small_fee_heavy = [
        t for t in matched
        if t["costILS"] > 0 and ((t["feesILS"] / t["costILS"]) * 100.0 >= 1.2 or t["costUSD"] < 1500.0)
    ]
    if fee_drag_pct >= 10.0 or len(small_fee_heavy) >= 1 and total_fees_spread >= 150.0:
        linked_ids = [t["id"] for t in (small_fee_heavy or matched)]
        impact = max(total_fees_spread, 1.0)
        candidates.append(
            {
                "rule_code": "FEE_AND_SPREAD_DRAG",
                "severity": "amber" if fee_drag_pct < 18.0 else "red",
                "impact_ils": round(impact, 2),
                "badge_he": f"שחיקת עמלות ומט״ח: {fee_drag_pct:.1f}%",
                "title_he": "שחיקת עמלות בנק ומרווחי המרת מט״ח בעסקאות קטנות",
                "body_he": (
                    f"סך העמלות ומרווחי ההמרה המשוערים הסתכמו ב-{total_fees_spread:,.0f} ₪ "
                    f"({fee_drag_pct:.1f}% מסך הרווח הגולמי של העסקאות המנצחות). "
                    + (
                        f"זוהו {len(small_fee_heavy)} עסקאות שבהן גודל הפוזיציה הקטן הגדיל את משקל העמלה. "
                        if small_fee_heavy
                        else ""
                    )
                    + "איחוד הפקדות וריכוז פקודות יקטינו משמעותית את השחיקה מול הבנק."
                ),
                "trade_ids": linked_ids,
            }
        )

    # Rule 2: Holding Duration Asymmetry (Disposition Effect / Cutting Winners Early)
    winners = [t for t in matched if t["pnlILS"] > 0]
    losers = [t for t in matched if t["pnlILS"] < 0]
    if winners and losers:
        avg_win_days = sum(t["holdingDays"] for t in winners) / len(winners)
        avg_loss_days = sum(t["holdingDays"] for t in losers) / len(losers)
        if avg_loss_days >= max(avg_win_days * 1.45, avg_win_days + 6.0):
            long_losers = sorted(losers, key=lambda x: x["holdingDays"], reverse=True)
            loss_sum = abs(sum(t["pnlILS"] for t in long_losers))
            candidates.append(
                {
                    "rule_code": "HOLDING_DURATION_ASYMMETRY",
                    "severity": "amber",
                    "impact_ils": round(loss_sum * 0.75, 2),
                    "badge_he": f"{avg_loss_days:.0f} ימים בהפסד מול {avg_win_days:.0f} ברווח",
                    "title_he": "אפקט הדיספוזיציה: החזקת מפסידות זמן ארוך יותר ממנצחות",
                    "body_he": (
                        f"זמן ההחזקה הממוצע בעסקאות מפסידות עמד על {avg_loss_days:.1f} ימים, לעומת "
                        f"{avg_win_days:.1f} ימים בלבד בעסקאות מרוויחות. קיצור זמן השהייה בעסקאות שנשברו "
                        f"והארכת זמן הרכיבה במגמה ישפרו את יחס הסיכוי/סיכון ({journal_metrics.get('risk_reward_display')})."
                    ),
                    "trade_ids": [t["id"] for t in long_losers],
                }
            )
        elif avg_win_days <= 5.0 and len(winners) >= 2:
            quick_wins = [t for t in winners if t["holdingDays"] <= 5]
            candidates.append(
                {
                    "rule_code": "PREMATURE_WINNER_EXIT",
                    "severity": "cyan",
                    "impact_ils": round(sum(t["feesILS"] for t in quick_wins) * 3.0 + 250.0, 2),
                    "badge_he": f"ממוצע החזקת מנצחת: {avg_win_days:.1f} ימים",
                    "title_he": "מימוש מהיר מדי של עסקאות מנצחות",
                    "body_he": (
                        f"מימשת {len(quick_wins)} עסקאות מרוויחות תוך פחות מ-5 ימים (ממוצע {avg_win_days:.1f} ימים), "
                        f"דבר המגדיל את תחלופת התיק, העמלות ואירועי המס."
                    ),
                    "trade_ids": [t["id"] for t in quick_wins],
                }
            )

    # Rule 3: FX Reversal Impact (USD Gain -> ILS Loss or vice versa)
    reversed_trades = [t for t in matched if t.get("fxReversal")]
    if reversed_trades:
        fx_swing_ils = sum(abs(t["fxImpactILS"]) for t in reversed_trades)
        usd_up_ils_down = [t for t in reversed_trades if t.get("fxReversalType") == "USD_GAIN_ILS_LOSS"]
        candidates.append(
            {
                "rule_code": "FX_REVERSAL_IMPACT",
                "severity": "purple",
                "impact_ils": round(max(fx_swing_ils, 300.0), 2),
                "badge_he": f"{len(reversed_trades)} היפוכי מט״ח ({fx_swing_ils:,.0f} ₪)",
                "title_he": "היפוך תוצאה בין דולר לשקל עקב תנודות שער USD/ILS",
                "body_he": (
                    f"ב-{len(reversed_trades)} עסקאות נרשם היפוך סימן בין הרווח הדולרי לרווח השקלי "
                    f"(השפעת שער מצטברת של {fx_swing_ils:,.0f} ₪"
                    + (
                        f", מהן {len(usd_up_ils_down)} עסקאות שהרוויחו בדולר אך נסגרו בהפסד שקלי עקב התחזקות השקל"
                        if usd_up_ils_down
                        else ""
                    )
                    + "). הפרדת ביצועי הנכס בדולר מאפקט השקל חיונית להערכת איכות הבחירה."
                ),
                "trade_ids": [t["id"] for t in reversed_trades],
            }
        )

    # Rule 4: Outlier Loss Concentration
    if losers:
        sorted_losers = sorted(losers, key=lambda x: x["pnlILS"])
        worst_two = sorted_losers[: min(2, len(sorted_losers))]
        worst_loss_abs = abs(sum(t["pnlILS"] for t in worst_two))
        gross_wins = safe_num(journal_metrics.get("gross_wins_ils"), 0.0)
        total_losses = safe_num(journal_metrics.get("gross_losses_ils"), 0.0)
        erased_pct = ((worst_loss_abs / gross_wins) * 100.0) if gross_wins > 0 else 100.0
        loss_share_pct = ((worst_loss_abs / total_losses) * 100.0) if total_losses > 0 else 0.0

        if (gross_wins > 0 and erased_pct >= 30.0) or (len(losers) >= 3 and loss_share_pct >= 65.0):
            tickers_str = ", ".join(sorted({t["ticker"] for t in worst_two}))
            candidates.append(
                {
                    "rule_code": "OUTLIER_LOSS_CONCENTRATION",
                    "severity": "red",
                    "impact_ils": round(worst_loss_abs, 2),
                    "badge_he": f"{len(worst_two)} עסקאות מחקו {erased_pct:.0f}% מהרווחים",
                    "title_he": f"ריכוז נזק חריג במספר מצומצם של עסקאות ({tickers_str})",
                    "body_he": (
                        f"{len(worst_two)} העסקאות המפסידות הגרועות ביותר הסבו הפסד של -{worst_loss_abs:,.0f} ₪ "
                        + (
                            f"ומחקו {erased_pct:.1f}% מסך הרווח של כל העסקאות המנצחות. "
                            if gross_wins > 0
                            else ". "
                        )
                        + "הגדרת תקרת הפסד קשיחה לעסקה בודדת תשמור על עקומת ההון."
                    ),
                    "trade_ids": [t["id"] for t in worst_two],
                }
            )

    # Rule 5: Ticker / Excessive Turnover Drag
    by_ticker: Dict[str, List[Dict[str, Any]]] = {}
    for t in matched:
        by_ticker.setdefault(t["ticker"], []).append(t)

    worst_churn_sym = None
    worst_churn_impact = 0.0
    worst_churn_trades: List[Dict[str, Any]] = []
    for sym, sym_trades in by_ticker.items():
        if len(sym_trades) >= 2:
            sym_net_ils = sum(t["pnlILS"] for t in sym_trades)
            sym_fees_ils = sum(t["feesILS"] for t in sym_trades)
            if sym_net_ils < 0 or (len(sym_trades) >= 3 and sym_fees_ils >= max(sym_net_ils * 0.25, 120.0)):
                impact_val = abs(min(sym_net_ils, 0.0)) + sym_fees_ils
                if impact_val > worst_churn_impact:
                    worst_churn_impact = impact_val
                    worst_churn_sym = sym
                    worst_churn_trades = sym_trades

    if worst_churn_sym:
        sym_net = sum(t["pnlILS"] for t in worst_churn_trades)
        sym_fees = sum(t["feesILS"] for t in worst_churn_trades)
        candidates.append(
            {
                "rule_code": "TICKER_TURNOVER_DRAG",
                "severity": "amber",
                "impact_ils": round(worst_churn_impact, 2),
                "badge_he": f"{worst_churn_sym}: {len(worst_churn_trades)} סיבובים ({sym_net:+,.0f} ₪)",
                "title_he": f"תחלופת יתר ותוחלת שלילית בסיבובי מסחר על {worst_churn_sym}",
                "body_he": (
                    f"ביצעת {len(worst_churn_trades)} סיבובי קנייה-מכירה בנייר {worst_churn_sym} בתוצאה מצטברת של "
                    f"{sym_net:+,.0f} ₪ (כולל {sym_fees:,.0f} ₪ עמלות ישירות). השווה פעילות זו מול החזקת ליבה פסיבית (Buy & Hold)."
                ),
                "trade_ids": [t["id"] for t in worst_churn_trades],
            }
        )

    # Sort deterministically by impact_ils descending and pick top 3
    candidates.sort(key=lambda c: (-c["impact_ils"], c["rule_code"]))
    top3 = candidates[:3]

    # Fill up to 3 cards with data-driven positive/structural observations if fewer than 3 pitfalls fired
    if len(top3) < 3:
        best_winner = max(matched, key=lambda t: t["pnlILS"])
        if best_winner["pnlILS"] > 0 and not any(c["rule_code"] == "TOP_WINNER_CONTRIBUTION" for c in top3):
            top3.append(
                {
                    "rule_code": "TOP_WINNER_CONTRIBUTION",
                    "severity": "green",
                    "impact_ils": round(best_winner["pnlILS"], 2),
                    "badge_he": f"מובילת רווח: {best_winner['ticker']} (+{best_winner['pnlILS']:,.0f} ₪)",
                    "title_he": f"תרומה חיובית מובילה מהחזקה ב-{best_winner['ticker']}",
                    "body_he": (
                        f"העסקה המובילה ב-{best_winner['ticker']} ({best_winner['holdingDays']} ימי החזקה) הניבה "
                        f"+{best_winner['pnlILS']:,.0f} ₪ (+${best_winner['pnlUSD']:,.0f} בדולר, {best_winner['returnUSD_pct']:+.1f}%)."
                    ),
                    "trade_ids": [best_winner["id"]],
                }
            )

    if len(top3) < 3:
        unmatched = [t for t in all_rows if t.get("missingOpeningLot")]
        if unmatched:
            top3.append(
                {
                    "rule_code": "MISSING_OPENING_LOTS",
                    "severity": "amber",
                    "impact_ils": round(sum(t["proceedsILS"] for t in unmatched) * 0.05, 2),
                    "badge_he": f"{len(unmatched)} מכירות ללא שכבת פתיחה",
                    "title_he": "השלמת שכבות קנייה היסטוריות לחישוב רווח מדויק",
                    "body_he": (
                        f"נמצאו {len(unmatched)} פקודות מכירה מתקופות קודמות ללא שכבת קנייה פותחת ביומן. "
                        f"הוסף שכבת פתיחה בלשונית הנתונים כדי לכלול אותן בחישוב הרווח והתוחלת."
                    ),
                    "trade_ids": [t["id"] for t in unmatched],
                }
            )

    return top3[:3]


def build_anonymized_markdown_summary(report: Dict[str, Any]) -> str:
    """
    Generate a strictly anonymized Hebrew Markdown summary (zero account IDs,
    names, or personal free-text notes) suitable for optional external AI review.
    """
    period = report.get("period", {})
    bank = report.get("bank_reconciliation", {})
    kpis = report.get("kpis", {})
    fx_attr = report.get("fx_attribution", {})
    jm = report.get("journal", {}).get("metrics", {})
    trades = report.get("journal", {}).get("closed_trades", [])
    lessons = report.get("lessons", [])

    lines: List[str] = [
        "# סיכום ביצועי תיק מואנם (100% USD מדווח ב-ILS) — בקשת ניתוח עומק",
        "",
        f"- **תקופת בדיקה:** `{period.get('start_date', '--')}` עד `{period.get('end_date', '--')}` ({period.get('days', 0)} ימים)",
        "- **פרטיות:** מסמך זה הופק מקומית ללא מספרי חשבון, שמות או הערות אישיות.",
        "",
        "## 1. מדדי תשואה ונטרול מט״ח (USD מול ILS)",
        f"- **תשואת TWR דולרית משוחזרת (מול סיכום בנק):** `{bank.get('derived_twr_usd_pct', 0):+.2f}%` (מול TWR שקלי בבנק: `{bank.get('bank_twr_ils_pct', 0):+.2f}%`, שינוי USD/ILS: `{bank.get('r_fx_pct', 0):+.2f}%`)",
        f"- **תשואת תיק מחושבת מנתונים (TWR):** USD `{kpis.get('twr_usd_pct', 0):+.2f}%` | ILS `{kpis.get('twr_ils_pct', 0):+.2f}%` ({kpis.get('twr_method_badge', '')})",
        f"- **תשואת כסף משוקללת (MWR תקופתי / XIRR שנתי):** USD `{kpis.get('period_mwr_usd_pct', '--')}%` (XIRR `{kpis.get('xirr_usd_pct', '--')}%`) | ILS `{kpis.get('period_mwr_ils_pct', '--')}%` (XIRR `{kpis.get('xirr_ils_pct', '--')}%`)",
        f"- **פירוק רווח שקלי כולל ({fx_attr.get('totalGainILS', 0):+,.2f} ₪):**",
        f"  - רווח טהור מהנכסים בדולר: `{fx_attr.get('pureAssetILS', 0):+,.2f} ₪`",
        f"  - אפקט שער דולר/שקל טהור: `{fx_attr.get('pureFxILS', 0):+,.2f} ₪`",
        f"  - אפקט צולב (שער על הרווח): `{fx_attr.get('crossILS', 0):+,.2f} ₪`",
        "",
        "## 2. מדדי יומן טריידים סגורים (FIFO)",
        f"- **סה״כ טריידים סגורים:** `{jm.get('total_trades', 0)}` | **אחוז הצלחה (ILS):** `{jm.get('win_rate_pct', 0):.1f}%` (ב-USD: `{jm.get('win_rate_usd_pct', 0):.1f}%`)",
        f"- **רווח ממוצע / הפסד ממוצע:** `+{jm.get('avg_win_ils', 0):,.0f} ₪` / `-{jm.get('avg_loss_ils', 0):,.0f} ₪` (יחס R/R: `{jm.get('risk_reward_display', '--')}`)",
        f"- **Profit Factor:** `{jm.get('profit_factor_display', '--')}` | **תוחלת לטרייד:** `{jm.get('expectancy_ils', 0):+,.0f} ₪` (`${jm.get('expectancy_usd', 0):+,.0f}`)",
        f"- **עמלות + מרווח המרת מט״ח משוער:** `{jm.get('total_fees_and_spread_ils', 0):,.0f} ₪` (שחיקה מרווח גולמי: `{jm.get('fee_drag_pct', 0):.1f}%`)",
        "",
    ]

    if bank.get("reconciliation_rows"):
        lines.append("## 3. פיוס נתוני סיכום בנק מול חישוב CSV")
        lines.append("| סעיף | נתון בנק (₪) | חישוב מערכת (₪) | פער פיוס (₪) |")
        lines.append("| :--- | ---: | ---: | ---: |")
        for r in bank["reconciliation_rows"]:
            lines.append(
                f"| {r['label_he']} | {r['bank_ils']:,.2f} | {r['csv_ils']:,.2f} | {r['diff_ils']:+,.2f} |"
            )
        lines.append("")

    if lessons:
        lines.append("## 4. שלושת הלקחים הכמותיים שזוהו אוטומטית")
        for idx, les in enumerate(lessons, 1):
            lines.append(f"{idx}. **{les['title_he']}** ({les['badge_he']}): {les['body_he']}")
        lines.append("")

    if trades:
        lines.append("## 5. טבלת טריידים סגורים (ללא פרטים מזהים)")
        lines.append("| נייר | פתיחה | סגירה | ימים | רווח USD | רווח ILS | השפעת מט״ח (₪) | עמלות (₪) | היפוך מט״ח |")
        lines.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |")
        for t in trades[:40]:
            if t.get("missingOpeningLot"):
                continue
            rev = "כן" if t.get("fxReversal") else "לא"
            lines.append(
                f"| {t['ticker']} | {t['openDate']} | {t['closeDate']} | {t['holdingDays']} | "
                f"${t['pnlUSD']:+,.2f} | {t['pnlILS']:+,.2f} ₪ | {t['fxImpactILS']:+,.2f} ₪ | "
                f"{t['feesILS']:,.2f} ₪ | {rev} |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "**הנחיה ליועץ AI:** אנא נתח את הפער בין הביצוע הדולרי לביצוע השקלי, בחן את יעילות ניהול העמלות והמט״ח, והצע 3 צעדים אופרטיביים לשיפור תוחלת התיק בשנה הקרובה.",
        ]
    )
    return "\n".join(lines)


# ==============================================================================
# 7. MASTER REPORT ORCHESTRATOR FOR THE ACTIVE PERIOD
# ==============================================================================
def evaluate_portfolio_ytd_report(
    state: Dict[str, Any],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build the complete dashboard payload for a given state (real or demo) and date range.
    """
    bank_cfg = state.get("bank_summary") or {}
    settings = state.get("settings") or {}
    transactions = state.get("transactions") or []
    snapshots = state.get("snapshots") or []
    fx_rows = state.get("fx_rates") or []

    s_str = format_iso_date(start_date) or format_iso_date(bank_cfg.get("bankStartDate")) or "2026-01-01"
    e_str = format_iso_date(end_date) or format_iso_date(bank_cfg.get("bankEndDate")) or "2026-12-24"
    s_dt = parse_flexible_date(s_str) or date(2026, 1, 1)
    e_dt = parse_flexible_date(e_str) or date(2026, 12, 24)
    if e_dt < s_dt:
        e_dt = s_dt
        e_str = s_str
    period_days = max((e_dt - s_dt).days, 1)

    fx_source = str(bank_cfg.get("fxSource") or settings.get("fxSource") or "boi").lower()
    default_spread_pct = safe_num(settings.get("defaultBankFxSpreadPct"), 0.0)

    fx0 = lookup_fx_rate(s_dt, fx_rows, source=fx_source, fallback=3.1900)
    fx1 = lookup_fx_rate(e_dt, fx_rows, source=fx_source, fallback=3.3090)

    # Aggregate snapshots by date
    snaps_by_date: Dict[str, Dict[str, Any]] = {}
    for sn in snapshots:
        d_iso = format_iso_date(sn.get("date"))
        if not d_iso:
            continue
        sn_fx = safe_num(sn.get("fxRate"), 0.0) or lookup_fx_rate(d_iso, fx_rows, source=fx_source, fallback=fx1)
        tot_ils = safe_num(sn.get("totalILS"), 0.0)
        tot_usd = safe_num(sn.get("totalUSD"), 0.0)
        qty = safe_num(sn.get("qty"), 0.0)
        price_usd = safe_num(sn.get("marketPriceUSD"), 0.0)
        ticker = str(sn.get("ticker") or "").strip().upper()

        if qty > 0 and price_usd > 0:
            row_usd = qty * price_usd
            row_ils = tot_ils if tot_ils > 0 else (row_usd * sn_fx)
        elif tot_usd > 0:
            row_usd = tot_usd
            row_ils = tot_ils if tot_ils > 0 else (row_usd * sn_fx)
        else:
            row_ils = tot_ils
            row_usd = (row_ils / sn_fx) if sn_fx > 0 else 0.0

        bucket = snaps_by_date.setdefault(
            d_iso, {"date": d_iso, "value_usd": 0.0, "value_ils": 0.0, "fx_rate": sn_fx, "positions": {}}
        )
        bucket["value_usd"] += row_usd
        bucket["value_ils"] += row_ils
        bucket["fx_rate"] = sn_fx
        if ticker and ticker != "PORTFOLIO":
            pos = bucket["positions"].setdefault(ticker, {"ticker": ticker, "value_usd": 0.0, "value_ils": 0.0})
            pos["value_usd"] += row_usd
            pos["value_ils"] += row_ils

    sorted_snap_dates = sorted(snaps_by_date.keys())

    # Determine starting & ending portfolio valuations from snapshots (if present)
    start_snap = None
    for d_iso in sorted_snap_dates:
        if d_iso <= s_str:
            start_snap = snaps_by_date[d_iso]
        else:
            break

    end_snap = None
    for d_iso in sorted_snap_dates:
        if s_str <= d_iso <= e_str:
            end_snap = snaps_by_date[d_iso]

    cashflow_res = compute_net_cashflow(transactions, start_date=s_dt, end_date=e_dt, fx_rows=fx_rows)
    fifo_res = match_closed_trades_fifo(
        transactions,
        fx_rows=fx_rows,
        default_spread_pct=default_spread_pct,
        filter_start_date=s_dt,
        filter_end_date=e_dt,
    )

    has_ledger_data = bool(transactions or snapshots)
    has_ils_assets = any(
        str(tx.get("currency") or "USD").upper() == "ILS" and str(tx.get("type") or "").upper() in ("BUY", "SELL")
        for tx in transactions
    )

    if start_snap:
        v0_ils = start_snap["value_ils"]
        v0_usd = start_snap["value_usd"]
        fx0_eff = start_snap["fx_rate"] or fx0
    else:
        v0_ils = 0.0
        v0_usd = 0.0
        fx0_eff = fx0

    if end_snap and (not start_snap or end_snap["date"] > start_snap["date"] or len(sorted_snap_dates) == 1):
        v1_ils = end_snap["value_ils"]
        v1_usd = end_snap["value_usd"]
        fx1_eff = end_snap["fx_rate"] or fx1
    elif fifo_res["open_lots"]:
        # Estimate from remaining open lots cost basis if no closing snapshot was entered yet
        v1_usd = sum(p["totalCostUSD"] for p in fifo_res["open_lots"])
        v1_ils = v1_usd * fx1
        fx1_eff = fx1
    else:
        v1_ils = safe_num(bank_cfg.get("bankV1_ILS"), 0.0) if not has_ledger_data else 0.0
        v1_usd = (v1_ils / fx1) if fx1 > 0 else 0.0
        fx1_eff = fx1

    # Dividend & Standalone Fee adjustments for CSV reconciliation summary
    div_net_ils = 0.0
    for tx in transactions:
        if str(tx.get("type") or "").upper() == "DIVIDEND":
            dt = parse_flexible_date(tx.get("date"))
            if dt and s_dt <= dt <= e_dt:
                a = resolve_tx_amounts(tx, fx_rows=fx_rows)
                div_net_ils += max(a["gross_ils"] - a["fee_ils"], 0.0)

    csv_profit_ils = v1_ils - v0_ils - cashflow_res["net_cashflow_ils"]
    csv_summary = {
        "has_data": has_ledger_data and (v0_ils > 0 or v1_ils > 0 or abs(cashflow_res["net_cashflow_ils"]) > 0),
        "v0_ils": round(v0_ils, 2),
        "net_flow_ils": round(cashflow_res["net_cashflow_ils"], 2),
        "profit_ils": round(csv_profit_ils, 2),
        "v1_ils": round(v1_ils, 2),
        "dividends_ils": round(div_net_ils, 2),
    }

    bank_rec = reconcile_bank_summary(
        {**bank_cfg, "bankStartDate": s_str, "bankEndDate": e_str},
        fx_rows=fx_rows,
        csv_summary=csv_summary,
        has_ils_assets_in_ledger=has_ils_assets,
    )

    # XIRR & TWR on Ledger Data (ILS & USD)
    xirr_flows_ils: List[Tuple[date, float]] = []
    xirr_flows_usd: List[Tuple[date, float]] = []
    if v0_ils > 0:
        xirr_flows_ils.append((s_dt, -v0_ils))
        xirr_flows_usd.append((s_dt, -v0_usd))
    for ev in cashflow_res["flow_events"]:
        # Deposit (+signed) is cash out of pocket (- for XIRR); Withdraw (-signed) is + for XIRR
        xirr_flows_ils.append((ev["date_obj"], -ev["signed_ils"]))
        xirr_flows_usd.append((ev["date_obj"], -ev["signed_usd"]))
    if v1_ils > 0:
        xirr_flows_ils.append((e_dt, v1_ils))
        xirr_flows_usd.append((e_dt, v1_usd))

    xirr_ils = solve_xirr(xirr_flows_ils) if has_ledger_data else None
    xirr_usd = solve_xirr(xirr_flows_usd) if has_ledger_data else None
    mwr_period_ils = compute_period_mwr_from_xirr(xirr_ils, period_days)
    mwr_period_usd = compute_period_mwr_from_xirr(xirr_usd, period_days)

    val_pts_ils = {d: b["value_ils"] for d, b in snaps_by_date.items()}
    val_pts_usd = {d: b["value_usd"] for d, b in snaps_by_date.items()}
    dated_flows_ils = [(ev["date_obj"], ev["signed_ils"]) for ev in cashflow_res["flow_events"]]
    dated_flows_usd = [(ev["date_obj"], ev["signed_usd"]) for ev in cashflow_res["flow_events"]]

    if has_ledger_data and (v0_ils > 0 or dated_flows_ils) and v1_ils > 0:
        twr_ils_res = compute_twr(s_dt, e_dt, v0_ils, v1_ils, dated_flows_ils, val_pts_ils)
        twr_usd_res = compute_twr(s_dt, e_dt, v0_usd, v1_usd, dated_flows_usd, val_pts_usd)
    else:
        twr_ils_res = {
            "twr": bank_rec["bank_twr_ils"],
            "twr_pct": bank_rec["bank_twr_ils_pct"],
            "method": "BANK_SUMMARY" if bank_rec["has_bank_input"] else "EMPTY",
            "badge_he": "מסיכום הבנק (מצב A)" if bank_rec["has_bank_input"] else "ממתין לנתונים",
        }
        twr_usd_res = {
            "twr": bank_rec["derived_twr_usd"],
            "twr_pct": bank_rec["derived_twr_usd_pct"],
            "method": "BANK_TELESCOPING" if bank_rec["has_bank_input"] else "EMPTY",
            "badge_he": "משוחזר מסיכום הבנק (מצב A)" if bank_rec["has_bank_input"] else "ממתין לנתונים",
        }

    # FX Attribution: use full multi-tranche ledger if available, else Mode A Bank Summary!
    if has_ledger_data and (v0_usd > 0 or cashflow_res["flow_events"]) and v1_usd > 0:
        fx_attr = compute_portfolio_fx_attribution(
            v0_usd=v0_usd,
            fx0=fx0_eff,
            v1_usd=v1_usd,
            fx1=fx1_eff,
            flow_events=cashflow_res["flow_events"],
            xirr_ils=xirr_ils,
            xirr_usd=xirr_usd,
        )
    elif bank_rec["has_bank_input"] and bank_rec["bankV0_ILS"] > 0:
        single_fx = compute_single_tranche_fx_attribution(
            v0_ils=bank_rec["bankV0_ILS"],
            fx0=bank_rec["fxStart"],
            fx1=bank_rec["fxEnd"],
            r_usd=bank_rec["derived_twr_usd"],
        )
        fx_attr = {
            **single_fx,
            "r_fx_period_pct": single_fx["r_fx_pct"],
            "invariant_diff_ils": 0.0,
            "residual_fx_xirr_pct": None,
        }
    else:
        fx_attr = {
            "fx0": round(fx0, 4),
            "fx1": round(fx1, 4),
            "r_fx_period_pct": round(((fx1 / fx0) - 1.0) * 100.0, 2) if fx0 > 0 else 0.0,
            "pureAssetILS": 0.0,
            "pureFxILS": 0.0,
            "crossILS": 0.0,
            "totalGainILS": 0.0,
            "totalGainUSD": 0.0,
            "invariant_diff_ils": 0.0,
            "residual_fx_xirr_pct": None,
        }

    # Time-series for "Portfolio Value vs Cumulative Invested Capital (V0 + Net Deposits)" chart
    timeseries: List[Dict[str, Any]] = []
    base_cap_ils = v0_ils if has_ledger_data else bank_rec["bankV0_ILS"]
    if sorted_snap_dates:
        for d_iso in sorted_snap_dates:
            if d_iso < s_str or d_iso > e_str:
                continue
            d_obj = parse_flexible_date(d_iso)
            cum_dep = sum(
                ev["signed_ils"] for ev in cashflow_res["flow_events"] if d_obj and ev["date_obj"] <= d_obj
            )
            timeseries.append(
                {
                    "date": d_iso,
                    "portfolio_ils": round(snaps_by_date[d_iso]["value_ils"], 2),
                    "invested_basis_ils": round(base_cap_ils + cum_dep, 2),
                }
            )
    elif bank_rec["has_bank_input"]:
        timeseries = [
            {
                "date": s_str,
                "portfolio_ils": round(bank_rec["bankV0_ILS"], 2),
                "invested_basis_ils": round(bank_rec["bankV0_ILS"], 2),
            },
            {
                "date": e_str,
                "portfolio_ils": round(bank_rec["bankV1_ILS"], 2),
                "invested_basis_ils": round(bank_rec["bankV0_ILS"] + bank_rec["bankNetFlow_ILS"], 2),
            },
        ]

    # Target vs Actual Allocation Comparison
    targets = settings.get("targetAllocations") or [
        {"bucket": "S&P 500", "tickers": ["SPY", "VOO", "IVV", "CSPX"], "targetPct": 40.0},
        {"bucket": "QQQ / Nasdaq", "tickers": ["QQQ", "QQQM", "TQQQ"], "targetPct": 40.0},
        {"bucket": "Crypto ETF", "tickers": ["IBIT", "FBTC", "ETHA", "BITO"], "targetPct": 20.0},
    ]
    actual_pos_ils: Dict[str, float] = {}
    if end_snap and end_snap["positions"]:
        for sym, p in end_snap["positions"].items():
            actual_pos_ils[sym] = p["value_ils"]
    elif fifo_res["open_lots"]:
        for p in fifo_res["open_lots"]:
            actual_pos_ils[p["ticker"]] = p["totalCostUSD"] * fx1_eff

    total_alloc_ils = sum(actual_pos_ils.values())
    matched_syms = set()
    allocation_rows: List[Dict[str, Any]] = []
    for item in targets:
        b_name = str(item.get("bucket") or "קטגוריה")
        t_pct = safe_num(item.get("targetPct"), 0.0)
        raw_syms = item.get("tickers") or []
        if isinstance(raw_syms, str):
            syms = [s.strip().upper() for s in raw_syms.split(",") if s.strip()]
        else:
            syms = [str(s).strip().upper() for s in raw_syms if str(s).strip()]
        val_ils = sum(actual_pos_ils.get(s, 0.0) for s in syms)
        matched_syms.update(syms)
        act_pct = ((val_ils / total_alloc_ils) * 100.0) if total_alloc_ils > 0 else 0.0
        allocation_rows.append(
            {
                "bucket": b_name,
                "tickers": syms,
                "targetPct": round(t_pct, 1),
                "actualPct": round(act_pct, 1),
                "actualILS": round(val_ils, 2),
                "driftPct": round(act_pct - t_pct, 1),
            }
        )

    other_ils = sum(v for k, v in actual_pos_ils.items() if k not in matched_syms)
    if other_ils > 0.01:
        act_pct = ((other_ils / total_alloc_ils) * 100.0) if total_alloc_ils > 0 else 0.0
        other_syms = sorted([k for k in actual_pos_ils if k not in matched_syms])
        allocation_rows.append(
            {
                "bucket": f"אחר ({', '.join(other_syms[:3])})",
                "tickers": other_syms,
                "targetPct": 0.0,
                "actualPct": round(act_pct, 1),
                "actualILS": round(other_ils, 2),
                "driftPct": round(act_pct, 1),
            }
        )

    lessons = generate_top_3_lessons(fifo_res["closed_trades"], fifo_res["metrics"])

    # Informative Tax-Year Summary (Selected End-Date Year)
    tax_year = e_dt.year
    year_closed = [
        t
        for t in fifo_res["closed_trades"]
        if not t.get("missingOpeningLot") and str(t.get("closeDate", "")).startswith(f"{tax_year}-")
    ]
    realized_gains_ils = sum(t["pnlILS"] for t in year_closed if t["pnlILS"] > 0)
    realized_losses_ils = abs(sum(t["pnlILS"] for t in year_closed if t["pnlILS"] < 0))
    net_realized_ils = realized_gains_ils - realized_losses_ils
    est_25pct_tax_ils = max(net_realized_ils, 0.0) * 0.25

    display_v1_ils = v1_ils if (has_ledger_data and v1_ils > 0) else bank_rec["bankV1_ILS"]
    display_net_flow_ils = (
        cashflow_res["net_cashflow_ils"]
        if (has_ledger_data and (transactions or v0_ils > 0))
        else bank_rec["bankNetFlow_ILS"]
    )

    payload: Dict[str, Any] = {
        "is_demo": bool(state.get("demo_mode", False)),
        "is_empty": not (has_ledger_data or bank_rec["has_bank_input"]),
        "has_ledger_data": has_ledger_data,
        "period": {
            "start_date": s_str,
            "end_date": e_str,
            "days": period_days,
            "is_sub_year": period_days < 360,
        },
        "kpis": {
            "ending_value_ils": round(display_v1_ils, 2),
            "ending_value_usd": round(v1_usd if v1_usd > 0 else (display_v1_ils / fx1_eff if fx1_eff > 0 else 0.0), 2),
            "net_deposits_ils": round(display_net_flow_ils, 2),
            "net_deposits_usd": round(cashflow_res["net_cashflow_usd"], 2),
            "twr_ils_pct": round(twr_ils_res["twr_pct"], 2),
            "twr_usd_pct": round(twr_usd_res["twr_pct"], 2),
            "twr_method": twr_ils_res["method"],
            "twr_method_badge": twr_ils_res["badge_he"],
            "xirr_ils_pct": round(xirr_ils * 100.0, 2) if xirr_ils is not None else None,
            "xirr_usd_pct": round(xirr_usd * 100.0, 2) if xirr_usd is not None else None,
            "period_mwr_ils_pct": round(mwr_period_ils * 100.0, 2) if mwr_period_ils is not None else None,
            "period_mwr_usd_pct": round(mwr_period_usd * 100.0, 2) if mwr_period_usd is not None else None,
            "fx_contribution_ils": fx_attr["pureFxILS"] + fx_attr["crossILS"],
            "fx_rate_change_pct": fx_attr["r_fx_period_pct"],
            "closed_pnl_ils": fifo_res["metrics"]["net_pnl_ils"],
            "closed_pnl_usd": fifo_res["metrics"]["net_pnl_usd"],
            "total_fees_and_spread_ils": fifo_res["metrics"]["total_fees_and_spread_ils"],
            "fee_drag_pct": fifo_res["metrics"]["fee_drag_pct"],
        },
        "bank_reconciliation": bank_rec,
        "cashflow": {
            "deposits_ils": cashflow_res["deposits_ils"],
            "withdrawals_ils": cashflow_res["withdrawals_ils"],
            "net_cashflow_ils": cashflow_res["net_cashflow_ils"],
            "deposits_usd": cashflow_res["deposits_usd"],
            "withdrawals_usd": cashflow_res["withdrawals_usd"],
            "net_cashflow_usd": cashflow_res["net_cashflow_usd"],
        },
        "fx_attribution": fx_attr,
        "timeseries": timeseries,
        "allocation": {
            "total_tracked_ils": round(total_alloc_ils, 2),
            "rows": allocation_rows,
        },
        "journal": {
            "closed_trades": fifo_res["closed_trades"],
            "open_lots": fifo_res["open_lots"],
            "metrics": fifo_res["metrics"],
        },
        "lessons": lessons,
        "tax_summary": {
            "tax_year": tax_year,
            "closed_count": len(year_closed),
            "realized_gains_ils": round(realized_gains_ils, 2),
            "realized_losses_ils": round(realized_losses_ils, 2),
            "net_realized_ils": round(net_realized_ils, 2),
            "dividends_ils": round(div_net_ils, 2),
            "estimated_25pct_tax_ils": round(est_25pct_tax_ils, 2),
        },
    }
    payload["anonymized_markdown"] = build_anonymized_markdown_summary(payload)
    return payload
