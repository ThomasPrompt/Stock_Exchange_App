#!/usr/bin/env python3
"""
Lightweight & Focused Market Scanner (Mid & Big Cap Momentum Leaders)
Optimized for zero API waste & Live Market Regime Intelligence:
- Live Market Regime Engine: Real-time SPY, QQQ, VIX & Institutional Distribution Days count
- 2-Stage Filter: Fast batch scan -> Deep technical & VCP/VDU evaluation
- Time-of-Day Adjusted RVOL during active US market sessions
- Local persistent cache (4-hour TTL for scanner, 30-min TTL for live market regime)
"""

import os
import json
import time
import urllib.request
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from app_paths import atomic_write_json, get_cache_file_path, get_ssl_context, read_json_safe

CACHE_FILE = get_cache_file_path("scanner_cache.json")
NEWS_CACHE_FILE = get_cache_file_path("news_cache.json")

# Focused Universe: Top liquid US Mid & Large Cap Momentum Leaders
FOCUSED_UNIVERSE = [
    # Megacap & Tech Pillars
    "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA",
    # Semiconductors & AI Hardware
    "AMD", "AVGO", "ARM", "SMCI", "TSM", "ASML", "QCOM", "MU", "AMAT", "LRCX", "MRVL",
    # Enterprise Cloud, Software & Cyber
    "PLTR", "CRWD", "PANW", "NET", "NOW", "SNOW", "DDOG", "MDB", "SHOP", "APP",
    # High-Growth Momentum & Financial Tech
    "COIN", "UBER", "HOOD", "AFRM", "MELI", "SE", "AXON", "DECK",
    # Healthcare & Power/Energy Winners
    "LLY", "NVO", "ISRG", "VRT", "CEG", "CCJ", "GE", "CAT"
]

GRANNY_SHOTS_CORE = ["NVDA", "AAPL", "AMZN", "GOOGL", "META", "MSFT", "AVGO", "CRWD"]

# Baseline fallback cues if offline
TOM_LEE_MARKET_CUES = {
    "guru_name": "משטר שוק חי (SPY / QQQ / VIX) & תזת טום לי (Fundstrat)",
    "market_stance": "BULLISH (שוורי חזק)",
    "stance_color": "green",
    "sp500_year_end_target": "מעקב מדדים חי",
    "key_thesis": "הרחבת הראלי אל עבר מניות מומנטום וטכנולוגיה, תוך מעקב רציף אחר ממוצעי 50/200 ב-S&P 500 וימי הפצה מוסדיים.",
    "granny_shots_picks": GRANNY_SHOTS_CORE,
    "minervini_exposure_level": "60% - 80% Long (שוק במגמה עולה)",
    "qulla_sentiment": "High Alpha Wave (פוקוס על פריצות מבסיסים צפופים)",
    "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M")
}

_MARKET_REGIME_CACHE = {"data": None, "timestamp": 0}


def get_us_market_session_fraction(last_bar_date) -> float:
    """
    Returns the fraction (0.12 to 1.0) of the US regular trading session (9:30-16:00 ET)
    elapsed if last_bar_date is today and the market is currently open.
    Prevents false 'low RVOL' readings during the first hours of trading.
    """
    try:
        ny_tz = ZoneInfo("America/New_York")
        now_ny = datetime.now(ny_tz)
        if hasattr(last_bar_date, "date"):
            bar_d = last_bar_date.date()
        else:
            bar_d = pd.to_datetime(last_bar_date).date()

        if bar_d != now_ny.date() or now_ny.weekday() >= 5:
            return 1.0

        market_open = now_ny.replace(hour=9, minute=30, second=0, microsecond=0)
        market_close = now_ny.replace(hour=16, minute=0, second=0, microsecond=0)

        if now_ny <= market_open or now_ny >= market_close:
            return 1.0

        elapsed_mins = (now_ny - market_open).total_seconds() / 60.0
        total_mins = 390.0  # 6.5 hours
        # Volume follows a U-shape intraday; early minutes have higher relative activity
        raw_frac = max(elapsed_mins / total_mins, 0.08)
        # Mild non-linear adjustment for opening bell volume concentration
        adjusted_frac = min(max(raw_frac ** 0.85, 0.12), 1.0)
        return float(adjusted_frac)
    except Exception:
        return 1.0


def _count_distribution_days(df: pd.DataFrame, window: int = 25) -> int:
    """
    William O'Neil / Minervini Institutional Distribution Day count:
    Number of sessions in the last 25 trading days where the index closed down >= 0.2%
    on volume higher than the prior session.
    """
    if df is None or len(df) < window + 2:
        return 0
    sub = df.iloc[-(window + 1):]
    closes = sub["Close"].values
    vols = sub["Volume"].values
    dist_days = 0
    for i in range(1, len(sub)):
        ret_pct = (closes[i] / closes[i - 1] - 1.0) * 100.0
        if ret_pct <= -0.20 and vols[i] > vols[i - 1]:
            dist_days += 1
    return dist_days


def _detect_follow_through_day(spy_hist: pd.DataFrame, qqq_hist: pd.DataFrame) -> dict:
    """William O'Neil Follow-Through Day (FTD) bottom confirmation detector on SPY/QQQ."""
    try:
        sub = spy_hist.iloc[-45:] if len(spy_hist) >= 45 else spy_hist
        closes = sub["Close"].values.astype(float)
        lows = sub["Low"].values.astype(float)
        vols = sub["Volume"].values.astype(float)
        dates = [idx.strftime("%Y-%m-%d") for idx in sub.index]

        min_idx = int(np.argmin(lows[:-1])) if len(lows) > 3 else 0
        swing_low = lows[min_idx]
        rally_day = 0
        ftd_found = None

        for i in range(min_idx + 1, len(closes)):
            if lows[i] < swing_low * 0.998:
                swing_low = lows[i]
                rally_day = 0
                ftd_found = None
                continue
            ret_pct = ((closes[i] / closes[i - 1]) - 1.0) * 100.0
            if rally_day == 0:
                if closes[i] >= closes[i - 1]:
                    rally_day = 1
            else:
                rally_day += 1
                if rally_day >= 4 and ret_pct >= 1.25 and vols[i] > vols[i - 1]:
                    ftd_found = {
                        "date": dates[i],
                        "day_num": rally_day,
                        "gain_pct": round(ret_pct, 2),
                        "ftd_low": lows[i],
                    }

        curr_p = closes[-1]
        sma50 = float(spy_hist["Close"].rolling(50).mean().iloc[-1])

        if ftd_found and curr_p >= ftd_found["ftd_low"]:
            return {
                "state": "FTD_CONFIRMED",
                "badge": f"🟢 FTD מאושר ({ftd_found['date']} | +{ftd_found['gain_pct']}%)",
                "color": "green",
                "detail": (
                    f"אור ירוק של וויליאם או'ניל: זוהה יום Follow-Through Day (יום {ftd_found['day_num']} לניסיון הראלי) "
                    f"בעלייה של +{ftd_found['gain_pct']}% ומחזור עולה. המגמה תקפה כל עוד השוק מעל ${ftd_found['ftd_low']:.2f}."
                ),
            }
        if curr_p > sma50:
            return {
                "state": "UPTREND_ACTIVE",
                "badge": "🟢 מגמה עולה פעילה (מעל 50 SMA)",
                "color": "green",
                "detail": "המדד נסחר במגמה עולה מאושרת מעל ממוצע 50 ללא צורך באיתות תחתית חדש.",
            }
        if 1 <= rally_day <= 3:
            return {
                "state": "RALLY_ATTEMPT",
                "badge": f"🟡 ניסיון ראלי: יום {rally_day}/4 (ממתין ל-FTD)",
                "color": "amber",
                "detail": f"השוק ביום {rally_day} לניסיון התאוששות מהשפל (${swing_low:.2f}). לפי או'ניל ממתינים ליום 4+ עם זינוק >=1.25% במחזור גבוה.",
            }
        return {
            "state": "NO_FTD",
            "badge": "🔴 טרם התקבל אישור FTD לתחתית",
            "color": "red",
            "detail": f"המדד בתיקון מתחת לממוצע 50 (יום ראלי {rally_day}). הימנע מכניסות אגרסיביות עד להופעת Follow-Through Day.",
        }
    except Exception:
        return {
            "state": "UPTREND_ACTIVE",
            "badge": "🟢 מעקב FTD פעיל",
            "color": "green",
            "detail": "מעקב תחתית/מגמה לפי שיטת וויליאם או'ניל.",
        }


def _detect_market_top_risk(spy_hist: pd.DataFrame, qqq_hist: pd.DataFrame, avg_dist_days: int, vix_val: float) -> dict:
    """Evaluates institutional market top risk (0-100) using Distribution Days, Growth Divergence, VIX & Stalling."""
    try:
        risk_score = 0
        factors = []

        # 1. Distribution Day Cluster (0-42 pts)
        d5_dist = _count_distribution_days(spy_hist, 5)
        dist_pts = min(avg_dist_days * 7, 35) + (7 if d5_dist >= 2 else 0)
        risk_score += dist_pts
        if avg_dist_days >= 5:
            factors.append(f"צבר גבוה של {avg_dist_days} ימי הפצה מוסדיים")
        elif d5_dist >= 2:
            factors.append(f"{d5_dist} ימי הפצה ב-5 הימים האחרונים")

        # 2. QQQ vs SPY Leadership & 50 SMA Check (0-25 pts)
        if not qqq_hist.empty and len(qqq_hist) >= 50:
            qqq_c = qqq_hist["Close"]
            spy_c = spy_hist["Close"]
            qqq_sma50 = float(qqq_c.rolling(50).mean().iloc[-1])
            qqq_ret20 = float(qqq_c.iloc[-1] / qqq_c.iloc[-20] - 1.0) * 100.0
            spy_ret20 = float(spy_c.iloc[-1] / spy_c.iloc[-20] - 1.0) * 100.0
            if float(qqq_c.iloc[-1]) < qqq_sma50:
                risk_score += 18
                factors.append("מדד הטכנולוגיה QQQ מתחת לממוצע 50")
            if (qqq_ret20 - spy_ret20) < -1.5:
                risk_score += 7
                factors.append(f"חולשה יחסית בנאסד״ק מול S&P 500 ({qqq_ret20 - spy_ret20:.1f}%)")

        # 3. VIX Volatility Pressure (0-20 pts)
        if vix_val >= 24.0:
            risk_score += 20
            factors.append(f"מדד פחד VIX גבוה ({vix_val})")
        elif vix_val >= 19.0:
            risk_score += 10
            factors.append(f"עלייה בתנודתיות VIX ({vix_val})")

        # 4. Heavy-Volume Stalling / Churning Bars in Last 15 Sessions (0-13 pts)
        sub15 = spy_hist.iloc[-16:]
        vol_avg20 = float(spy_hist["Volume"].iloc[-25:-1].mean())
        stall_days = 0
        for i in range(1, len(sub15)):
            row = sub15.iloc[i]
            prev_c = float(sub15["Close"].iloc[i - 1])
            ret = abs((float(row["Close"]) / prev_c - 1.0) * 100.0)
            rng = max(float(row["High"]) - float(row["Low"]), 0.01)
            close_pos = (float(row["Close"]) - float(row["Low"])) / rng
            if float(row["Volume"]) > vol_avg20 * 1.05 and ret <= 0.30 and close_pos <= 0.45:
                stall_days += 1
        if stall_days >= 2:
            risk_score += min(stall_days * 5, 13)
            factors.append(f"{stall_days} ימי בלימה מוסדית במחזור גבוה (Stalling)")

        risk_score = int(np.clip(risk_score, 5, 98))
        if risk_score >= 65:
            badge = f"🔴 התראת פסגת שוק גבוהה ({risk_score}/100)"
            color = "red"
            note = "סימני פיזור מוסדי מובהקים: " + (", ".join(factors) if factors else "צמצם חשיפה והדק סטופים")
        elif risk_score >= 38:
            badge = f"🟡 סיכון פסגה בינוני ({risk_score}/100)"
            color = "amber"
            note = (", ".join(factors) if factors else "לחץ הפצה מתון — הקפד על סלקטיביות ולא לרדוף")
        else:
            badge = f"🟢 סיכון פסגה נמוך ({risk_score}/100)"
            color = "green"
            note = "אין סימני התפוררות מוסדית או צבר ימי הפצה מסוכן"

        return {
            "risk_score": risk_score,
            "badge": badge,
            "color": color,
            "detail": note,
        }
    except Exception:
        return {
            "risk_score": 25,
            "badge": "🟢 סיכון פסגה נמוך (25/100)",
            "color": "green",
            "detail": "מבנה שוק תקין",
        }


def get_live_market_cues(force: bool = False) -> dict:
    """
    Computes real-time institutional market regime telemetry from SPY, QQQ, and ^VIX.
    Dynamically adjusts Minervini exposure recommendations, Qullamaggie alpha posture,
    and market stance instead of relying on static text.
    """
    global _MARKET_REGIME_CACHE
    now = time.time()
    if not force and _MARKET_REGIME_CACHE["data"] is not None and (now - _MARKET_REGIME_CACHE["timestamp"] < 1800):
        return _MARKET_REGIME_CACHE["data"]

    cues = dict(TOM_LEE_MARKET_CUES)
    try:
        spy_hist = yf.Ticker("SPY").history(period="1y")
        qqq_hist = yf.Ticker("QQQ").history(period="1y")
        vix_hist = yf.Ticker("^VIX").history(period="1mo")

        if spy_hist.empty or len(spy_hist) < 200:
            return cues

        spy_p = float(spy_hist["Close"].iloc[-1])
        spy_sma50 = float(spy_hist["Close"].rolling(50).mean().iloc[-1])
        spy_sma150 = float(spy_hist["Close"].rolling(150).mean().iloc[-1])
        spy_sma200 = float(spy_hist["Close"].rolling(200).mean().iloc[-1])
        spy_ema20 = float(spy_hist["Close"].ewm(span=20, adjust=False).mean().iloc[-1])
        spy_high52 = float(spy_hist["High"].max())
        spy_dd_pct = round(((spy_high52 - spy_p) / spy_high52) * 100, 1)
        spy_dist_days = _count_distribution_days(spy_hist, 25)

        qqq_above_50 = True
        qqq_dist_days = spy_dist_days
        if not qqq_hist.empty and len(qqq_hist) >= 50:
            qqq_p = float(qqq_hist["Close"].iloc[-1])
            qqq_sma50 = float(qqq_hist["Close"].rolling(50).mean().iloc[-1])
            qqq_above_50 = qqq_p >= qqq_sma50
            qqq_dist_days = _count_distribution_days(qqq_hist, 25)

        vix_val = 16.0
        if not vix_hist.empty:
            vix_val = round(float(vix_hist["Close"].iloc[-1]), 1)

        avg_dist_days = max(spy_dist_days, qqq_dist_days)

        # Regime Classification
        if spy_p > spy_sma50 and spy_sma50 > spy_sma200 and qqq_above_50 and vix_val < 22.0 and avg_dist_days <= 5:
            if spy_p > spy_ema20 and vix_val < 18.0:
                stance = "BULLISH (משטר שוורי חזק - ירוק מלא)"
                stance_color = "green"
                exposure = "80% - 100% Long (שוק במגמה עולה מאושרת)"
                qulla_mode = f"High Alpha Wave (VIX: {vix_val} | פריצות בסיס עובדות)"
                regime_score_mod = +0.3
            else:
                stance = "BULLISH / SELECTIVE (מגמה חיובית - סלקטיביות)"
                stance_color = "green"
                exposure = "60% - 80% Long (קידום סטופים לפוזיציות)"
                qulla_mode = f"Selective Breakouts (VIX: {vix_val} | {avg_dist_days} ימי הפצה)"
                regime_score_mod = 0.0
        elif spy_p > spy_sma200 and (spy_p >= spy_sma150 or vix_val < 26.0):
            stance = "CAUTIOUS (תנודתיות / לחץ הפצה - משנה זהירות)"
            stance_color = "amber"
            exposure = "30% - 50% Long (הקטנת גודל פוזיציה ב-50%)"
            qulla_mode = f"Wait for A+ EP / Tight VCP (VIX: {vix_val} | {avg_dist_days} ימי הפצה)"
            regime_score_mod = -0.5
        else:
            stance = "DEFENSIVE / BEARISH (שוק בתיקון - הגנה על הון)"
            stance_color = "red"
            exposure = "0% - 20% Long (מזומן הוא פוזיציה - הימנעות מלונגים)"
            qulla_mode = f"Risk-Off / Cash Protection (VIX: {vix_val} גבוה!)"
            regime_score_mod = -1.2

        ftd_status = _detect_follow_through_day(spy_hist, qqq_hist)
        market_top = _detect_market_top_risk(spy_hist, qqq_hist, avg_dist_days, vix_val)

        cues = {
            "guru_name": "מודיעין משטר שוק חי (SPY / QQQ / VIX) & אסטרטגיית טום לי",
            "market_stance": stance,
            "stance_color": stance_color,
            "sp500_year_end_target": f"SPY ${spy_p:.2f} (-{spy_dd_pct}% משיא | VIX {vix_val})",
            "key_thesis": (
                f"ניתוח שוק חי: מדד S&P 500 (SPY) נסחר ב-${spy_p:.2f} "
                f"({'מעל' if spy_p > spy_sma50 else 'מתחת'} לממוצע 50 ב-${spy_sma50:.1f} ו-{'מעל' if spy_p > spy_sma200 else 'מתחת'} לממוצע 200 ב-${spy_sma200:.1f}). "
                f"נספרו {avg_dist_days} ימי הפצה מוסדיים ב-25 הימים האחרונים, ומדד הפחד (VIX) עומד על {vix_val}. "
                f"סטטוס FTD (או'ניל): {ftd_status['detail']} | גלאי פסגת שוק: {market_top['detail']}."
            ),
            "granny_shots_picks": GRANNY_SHOTS_CORE,
            "minervini_exposure_level": exposure,
            "qulla_sentiment": qulla_mode,
            "regime_score_modifier": regime_score_mod,
            "spy_price": round(spy_p, 2),
            "vix": vix_val,
            "distribution_days": avg_dist_days,
            "ftd_status": ftd_status,
            "market_top_detector": market_top,
            "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M")
        }
        _MARKET_REGIME_CACHE["data"] = cues
        _MARKET_REGIME_CACHE["timestamp"] = now
    except Exception as e:
        print(f"Warning: Live market regime calculation fallback: {e}")

    return cues


def _compute_pead_metrics(df: pd.DataFrame, rs_excess_3m: float, curr_price: float, sma_50: float, sma_150: float) -> dict:
    """5-Factor PEAD (Post-Earnings Announcement Drift / Episodic Pivot) scoring engine (0-100)."""
    try:
        win = min(len(df), 38)
        if win < 10:
            return {"is_pead_winner": False, "pead_score": 0, "pead_badge": None, "pead_summary": None}

        sub = df.iloc[-win:]
        opens = sub["Open"].values.astype(float)
        closes = sub["Close"].values.astype(float)
        lows = sub["Low"].values.astype(float)
        vols = sub["Volume"].values.astype(float)
        dates = [idx.strftime("%Y-%m-%d") for idx in sub.index]
        vol_sma50 = float(df["Volume"].rolling(50).mean().iloc[-1]) or float(np.mean(vols))

        best_idx = -1
        best_power = 0.0
        best_gap = 0.0
        best_ret = 0.0
        best_rvol = 1.0

        for i in range(1, len(sub)):
            prev_c = max(closes[i - 1], 0.01)
            gap_pct = ((opens[i] - prev_c) / prev_c) * 100.0
            ret_pct = ((closes[i] - prev_c) / prev_c) * 100.0
            bar_rvol = vols[i] / max(vol_sma50, 1.0)
            shock = max(gap_pct, ret_pct * 0.85)
            if shock >= 3.2 and bar_rvol >= 1.35 and closes[i] >= opens[i] * 0.985:
                power = shock * (bar_rvol ** 0.65)
                if power > best_power:
                    best_power = power
                    best_idx = i
                    best_gap = round(gap_pct, 1)
                    best_ret = round(ret_pct, 1)
                    best_rvol = round(bar_rvol, 2)

        if best_idx < 0:
            return {"is_pead_winner": False, "pead_score": 0, "pead_badge": None, "pead_summary": None}

        cat_close = closes[best_idx]
        cat_low = lows[best_idx]
        cat_date = dates[best_idx]
        shock_val = max(best_gap, best_ret)

        # 1. Catalyst Gap / Surge Factor (0-25 pts)
        f1 = 25 if shock_val >= 8.0 else (19 if shock_val >= 5.0 else 13)
        # 2. Volume Shock Factor (0-25 pts)
        f2 = 25 if best_rvol >= 2.3 else (19 if best_rvol >= 1.75 else 12)
        # 3. Post-Event Drift Holding Power (0-25 pts)
        if curr_price >= cat_close * 1.01:
            f3 = 25
        elif curr_price >= cat_close * 0.985:
            f3 = 18
        elif curr_price >= cat_low:
            f3 = 10
        else:
            f3 = 0  # Failed drift below catalyst day low
        # 4. Moving Average Trend Structure (0-15 pts)
        f4 = 15 if (curr_price > sma_50 and sma_50 > sma_150) else (8 if curr_price > sma_150 else 0)
        # 5. Relative Strength Factor (0-10 pts)
        f5 = 10 if rs_excess_3m >= 8.0 else (6 if rs_excess_3m > 0 else 2)

        pead_score = int(np.clip(f1 + f2 + f3 + f4 + f5, 0, 100))
        is_winner = bool(pead_score >= 68 and f3 >= 10)
        drift_since = round(((curr_price - cat_close) / cat_close) * 100.0, 1) if cat_close > 0 else 0.0

        return {
            "is_pead_winner": is_winner,
            "pead_score": pead_score,
            "pead_date": cat_date,
            "pead_shock_pct": round(shock_val, 1),
            "pead_rvol": best_rvol,
            "pead_drift_pct": drift_since,
            "pead_badge": f"🚀 PEAD {pead_score}/100 (+{best_ret:.1f}% ב-{best_rvol:.1f}x ווליום)" if is_winner else None,
            "pead_summary": (
                f"איתות PEAD מוסדי ({cat_date}): זינוק יומי של +{best_ret:.1f}% במחזור {best_rvol:.1f}x, "
                f"ושימור מומנטום של {drift_since:+.1f}% מאז יום הקטליזטור."
            ) if is_winner else None,
        }
    except Exception:
        return {"is_pead_winner": False, "pead_score": 0, "pead_badge": None, "pead_summary": None}


def get_cached_scanner_results():
    data = read_json_safe(CACHE_FILE, dict)
    if isinstance(data, dict) and (time.time() - data.get("timestamp", 0) < 14400):
        return data.get("results", [])
    return None


def save_scanner_cache(results):
    try:
        atomic_write_json(
            CACHE_FILE,
            {
                "timestamp": time.time(),
                "scan_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "results": results,
            },
        )
    except Exception as e:
        print(f"Error saving scanner cache: {e}")


def run_focused_scan(force=False):
    """
    Run efficient 2-stage market scan:
    Stage 1: Batch download 1y prices for universe + SPY benchmark
    Stage 2: Filter Stage 2 uptrends (Price > SMA 150, SMA 50 > SMA 150, within 22% of 52w high)
             with genuine VCP / Volume Dry-Up, ADR%, RS excess, and intraday-normalized RVOL.
    """
    if not force:
        cached = get_cached_scanner_results()
        if cached is not None:
            return cached

    print(f"Starting focused scan across {len(FOCUSED_UNIVERSE)} tickers...")

    all_symbols = list(dict.fromkeys(FOCUSED_UNIVERSE + ["SPY"]))
    try:
        data = yf.download(
            tickers=" ".join(all_symbols),
            period="1y",
            interval="1d",
            group_by="ticker",
            threads=True,
            progress=False
        )
    except Exception as ex:
        print(f"Batch download failed: {ex}")
        return []

    # Extract SPY 3m return for RS calculation
    spy_ret_63d = 0.0
    try:
        if "SPY" in data.columns.levels[0]:
            spy_df = data["SPY"].dropna()
            if len(spy_df) >= 63:
                spy_ret_63d = float(spy_df["Close"].iloc[-1] / spy_df["Close"].iloc[-63] - 1.0)
    except Exception:
        pass

    live_cues = get_live_market_cues()
    regime_mod = float(live_cues.get("regime_score_modifier", 0.0))

    candidates = []

    for sym in FOCUSED_UNIVERSE:
        try:
            if sym not in data.columns.levels[0]:
                continue
            df = data[sym].dropna()

            if len(df) < 150:
                continue

            close = df["Close"]
            high = df["High"]
            low = df["Low"]
            vol = df["Volume"]

            curr_price = float(close.iloc[-1])
            sma_150 = float(close.rolling(150).mean().iloc[-1])
            sma_150_prev20 = float(close.rolling(150).mean().iloc[-20]) if len(df) >= 170 else sma_150
            sma_150_slope = ((sma_150 - sma_150_prev20) / sma_150_prev20) * 100 if sma_150_prev20 > 0 else 0.0
            sma_50 = float(close.rolling(50).mean().iloc[-1])
            ema_20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
            high_52w = float(high.max())

            # Time-of-day normalized RVOL
            vol_sma20 = float(vol.iloc[-21:-1].mean()) if len(vol) > 21 else float(vol.rolling(20).mean().iloc[-1])
            session_frac = get_us_market_session_fraction(df.index[-1])
            projected_vol = float(vol.iloc[-1]) / session_frac
            rvol = projected_vol / vol_sma20 if vol_sma20 > 0 else 1.0

            # Volume Dry-Up (VDU) in consolidation
            vol_sma50 = float(vol.rolling(50).mean().iloc[-1])
            vol_recent5 = float(vol.iloc[-5:].mean())
            is_vdu = (vol_recent5 <= vol_sma50 * 0.85) if vol_sma50 > 0 else False

            # ADR% (Average Daily Range - Qullamaggie velocity filter)
            adr_pct = float(((high.iloc[-20:] / low.iloc[-20:] - 1.0) * 100.0).mean())

            # RS Excess vs SPY (63d)
            stock_ret_63d = float(close.iloc[-1] / close.iloc[-63] - 1.0) if len(close) >= 63 else 0.0
            rs_excess_3m = (stock_ret_63d - spy_ret_63d) * 100.0

            dist_from_sma150 = ((curr_price - sma_150) / sma_150) * 100
            dist_from_52w = ((high_52w - curr_price) / high_52w) * 100

            # Stage 2 Filter: Price > SMA 150, upward SMA 150, SMA 50 > SMA 150, within 22% of 52w High
            if curr_price > sma_150 and sma_150_slope >= -0.2 and dist_from_52w <= 22.0 and sma_50 > sma_150:
                s20 = (high.iloc[-20:].max() - low.iloc[-20:].min()) / low.iloc[-20:].min() * 100
                s10 = (high.iloc[-10:].max() - low.iloc[-10:].min()) / low.iloc[-10:].min() * 100
                s5 = (high.iloc[-5:].max() - low.iloc[-5:].min()) / low.iloc[-5:].min() * 100
                is_vcp = (s20 > s10) and (s10 >= s5 * 0.95) and (s5 <= 8.5) and (s20 <= 32.0)

                # Quantitative Multi-Factor Score (0-10)
                score = 5.8 + regime_mod
                if is_vcp:
                    score += 1.6
                if is_vdu:
                    score += 0.5  # Institutional supply dry-up bonus
                if dist_from_52w <= 7.0:
                    score += 0.8
                elif dist_from_52w <= 12.0:
                    score += 0.4
                if rvol >= 1.4 and curr_price >= float(high.iloc[-10:-1].max()):
                    score += 1.0  # Active volume breakout
                if rs_excess_3m >= 8.0:
                    score += 0.7
                elif rs_excess_3m > 0:
                    score += 0.3
                if adr_pct >= 3.0:
                    score += 0.3
                if dist_from_sma150 > 30.0:
                    score -= 0.7  # Overextended above SMA 150

                score = max(min(round(score, 1), 9.7), 3.0)

                if is_vcp and is_vdu:
                    pattern_name = "VCP הדוק + ייבוש מוכרים (VDU)"
                elif is_vcp:
                    pattern_name = "תבנית כיווץ תנודתיות (VCP)"
                elif dist_from_52w <= 6.5 and curr_price > ema_20:
                    pattern_name = "דגל שוורי / High-Tight Base"
                else:
                    pattern_name = "התבססות Stage 2 מעל ממוצע 150"

                tight_pivot = float(high.iloc[-10:].max())
                macro_pivot = float(high.iloc[-25:].max())
                close_15 = float(close.iloc[-15:].max())
                high_15 = float(high.iloc[-15:].max())
                wick_spread = ((high_15 - close_15) / close_15 * 100.0) if close_15 > 0 else 0.0
                rej_wicks = int(np.sum((high.iloc[-15:].values > close_15 * 1.002) & (close.iloc[-15:].values <= close_15 * 1.0005)))
                if close_15 > curr_price * 1.004 and wick_spread >= 1.15 and rej_wicks >= 2:
                    pivot_trigger = close_15
                elif tight_pivot > curr_price * 1.003:
                    pivot_trigger = tight_pivot
                else:
                    pivot_trigger = macro_pivot if macro_pivot > curr_price * 1.003 else max(high_15, curr_price)

                pead_info = _compute_pead_metrics(df, rs_excess_3m, curr_price, sma_50, sma_150)
                if pead_info.get("is_pead_winner"):
                    score = min(round(score + 0.3, 1), 9.8)

                candidates.append({
                    "symbol": sym,
                    "price": round(curr_price, 2),
                    "score": f"{score}/10",
                    "raw_score": score,
                    "action": "כניסה מומלצת (LONG)" if score >= 7.8 else "המתנה לפריצת Pivot",
                    "status_color": "🟢" if score >= 7.8 else "🟡",
                    "pattern": pattern_name,
                    "is_vcp": bool(is_vcp or is_vdu),
                    "dist_sma_150": round(dist_from_sma150, 1),
                    "dist_52w_high": round(dist_from_52w, 1),
                    "rvol": round(rvol, 2),
                    "adr_pct": round(adr_pct, 1),
                    "rs_excess_3m": round(rs_excess_3m, 1),
                    "pivot_trigger": round(pivot_trigger, 2),
                    "is_tom_lee_pick": sym in GRANNY_SHOTS_CORE,
                    **pead_info,
                })
        except Exception:
            continue

    candidates.sort(key=lambda x: x["raw_score"], reverse=True)
    save_scanner_cache(candidates)
    return candidates


def fetch_focused_news(ticker: str):
    """
    Fetch focused news via Google News RSS for the ticker (cached 6 hours)
    Filters out noise and extracts only top 4 actionable catalysts.
    """
    ticker = ticker.upper()
    now = time.time()

    news_cache = read_json_safe(NEWS_CACHE_FILE, dict)
    if not isinstance(news_cache, dict):
        news_cache = {}
    if ticker in news_cache and (now - news_cache[ticker].get("timestamp", 0) < 21600):
        return news_cache[ticker].get("articles", [])

    url = f"https://news.google.com/rss/search?q={ticker}+stock+when:3d&hl=en-US&gl=US&ceid=US:en"
    articles = []

    try:
        ctx = get_ssl_context()
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )
        with urllib.request.urlopen(req, timeout=5, context=ctx) as response:
            xml_data = response.read()
            root = ET.fromstring(xml_data)

            for item in root.findall(".//item")[:4]:
                title = item.find("title").text if item.find("title") is not None else ""
                link = item.find("link").text if item.find("link") is not None else ""
                pub_date = item.find("pubDate").text if item.find("pubDate") is not None else ""
                source_tag = item.find("source")
                source = source_tag.text if source_tag is not None else "Financial News"

                cat = "חדשות כלליות"
                t_lower = title.lower()
                if any(w in t_lower for w in ["earnings", "revenue", "q1", "q2", "q3", "q4", "guidance", "eps"]):
                    cat = "📊 דוחות / תחזיות"
                elif any(w in t_lower for w in ["upgrade", "target", "price target", "buy rating", "outperform"]):
                    cat = "🎯 שדרוג אנליסטים"
                elif any(w in t_lower for w in ["ai", "chip", "deal", "contract", "partnership", "launch"]):
                    cat = "⚡ קטליזטור עסקי / AI"
                elif any(w in t_lower for w in ["fda", "approval", "patent", "sec"]):
                    cat = "🧪 אישור רגולטורי"

                articles.append({
                    "title": title,
                    "link": link,
                    "source": source,
                    "date": pub_date[:16] if len(pub_date) >= 16 else pub_date,
                    "pubDate": pub_date[:16] if len(pub_date) >= 16 else pub_date,
                    "category": cat
                })
    except Exception as ex:
        print(f"Error fetching news for {ticker}: {ex}")

    if articles:
        news_cache[ticker] = {
            "timestamp": now,
            "articles": articles
        }
        try:
            atomic_write_json(NEWS_CACHE_FILE, news_cache)
        except Exception:
            pass

    return articles


if __name__ == "__main__":
    cues = get_live_market_cues(force=True)
    print(f"Live Market Regime: {cues['market_stance']} | Exposure: {cues['minervini_exposure_level']}")
    results = run_focused_scan(force=True)
    print(f"Scan complete! Found {len(results)} qualifying setups.")
    for r in results[:5]:
        print(f"{r['symbol']}: {r['score']} | {r['pattern']} | Price: ${r['price']} | Trigger: ${r['pivot_trigger']}")
