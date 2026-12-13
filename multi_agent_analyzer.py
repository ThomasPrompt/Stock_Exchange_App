#!/usr/bin/env python3
"""
Multi-Agent Equity Analysis Engine (Upgraded Institutional Edition)
Grounding Sources:
- 01_Fundamental_and_Forensic_Valuation_Framework.md
- 02_Technical_Momentum_and_Systematic_Execution_Framework.md
- 03_Master_Execution_Checklist.md
- Mark Minervini (Trade Like a Stock Market Wizard - SEPA, VCP & VDU)
- Thomas Bulkowski (Encyclopedia of Chart Patterns)
- Andrew Lo et al. & Brock et al.
- Micha Stocks (שיטת מיכוש - SMA 150)
- Kristjan Kullamägi (Qullamaggie - ADR%, Momentum Pole, 10/20 EMA, Episodic Pivots)
"""

import sys
import json
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta, date
from congress_tracker import get_congress_trades_for_ticker
from scanner import get_us_market_session_fraction, get_live_market_cues, fetch_focused_news
from capital_and_cashflow import compute_net_trade_economics
from hedge_fund_engine import (
    agent_red_team,
    build_investment_committee_memo,
    get_institutional_memory_recall,
    load_open_positions,
)

_SPY_CACHE = {"data": None, "timestamp": 0}


def get_spy_history():
    global _SPY_CACHE
    now = datetime.now().timestamp()
    if _SPY_CACHE["data"] is not None and (now - _SPY_CACHE["timestamp"]) < 1800:
        return _SPY_CACHE["data"]
    try:
        spy_hist = yf.Ticker("SPY").history(period="2y")
        if not spy_hist.empty:
            _SPY_CACHE["data"] = spy_hist
            _SPY_CACHE["timestamp"] = now
            return spy_hist
    except Exception as e:
        print(f"Warning: Failed to fetch SPY data: {e}")
        if _SPY_CACHE["data"] is not None:
            return _SPY_CACHE["data"]
    return pd.DataFrame()


def get_stock_data(ticker_symbol: str):
    ticker = yf.Ticker(ticker_symbol)

    # 2 years of daily data for accurate 200 SMA, 52w highs/lows, and 2Y walk-forward backtest
    hist = ticker.history(period="2y")
    if hist.empty or len(hist) < 200:
        raise ValueError(f"Not enough historical price data for {ticker_symbol}")

    spy = get_spy_history()

    info = ticker.info or {}
    financials = ticker.financials if hasattr(ticker, 'financials') else pd.DataFrame()
    cashflow = ticker.cashflow if hasattr(ticker, 'cashflow') else pd.DataFrame()
    balance_sheet = ticker.balance_sheet if hasattr(ticker, 'balance_sheet') else pd.DataFrame()

    # Extract Earnings Proximity
    earnings_days = None
    earnings_date_str = None
    try:
        cal = getattr(ticker, 'calendar', None)
        if cal and isinstance(cal, dict) and 'Earnings Date' in cal:
            eds = cal['Earnings Date']
            if eds and len(eds) > 0:
                ed = eds[0]
                if isinstance(ed, datetime):
                    ed = ed.date()
                today = date.today()
                earnings_days = (ed - today).days
                earnings_date_str = str(ed)
        elif info.get("earningsDate"):
            eds = info["earningsDate"]
            if isinstance(eds, (list, tuple)) and len(eds) > 0:
                ed_dt = datetime.fromtimestamp(eds[0]).date()
                earnings_days = (ed_dt - date.today()).days
                earnings_date_str = str(ed_dt)
    except Exception:
        pass

    news_articles = []
    try:
        news_articles = fetch_focused_news(ticker_symbol)
    except Exception:
        pass

    return {
        "ticker": ticker_symbol.upper(),
        "hist": hist,
        "spy": spy,
        "info": info,
        "financials": financials,
        "cashflow": cashflow,
        "balance_sheet": balance_sheet,
        "earnings_days": earnings_days,
        "earnings_date": earnings_date_str,
        "news": news_articles
    }


def calculate_technical_indicators(hist, spy):
    df = hist.copy()

    # Moving Averages
    df['SMA_50'] = df['Close'].rolling(window=50).mean()
    df['SMA_150'] = df['Close'].rolling(window=150).mean()
    df['SMA_200'] = df['Close'].rolling(window=200).mean()
    df['EMA_10'] = df['Close'].ewm(span=10, adjust=False).mean()
    df['EMA_20'] = df['Close'].ewm(span=20, adjust=False).mean()

    # Volume averages (using prior 20 completed sessions to avoid partial-day distortion)
    df['Vol_SMA_20'] = df['Volume'].shift(1).rolling(window=20).mean().fillna(df['Volume'].rolling(window=20).mean())
    df['Vol_SMA_50'] = df['Volume'].shift(1).rolling(window=50).mean().fillna(df['Volume'].rolling(window=50).mean())
    df['RVOL_RAW'] = df['Volume'] / df['Vol_SMA_20']

    # Intraday Time-of-Day Normalized RVOL for the latest bar
    session_frac = get_us_market_session_fraction(df.index[-1])
    df['RVOL'] = df['RVOL_RAW'].copy()
    if session_frac < 1.0 and len(df) > 0:
        df.iloc[-1, df.columns.get_loc('RVOL')] = float(df['RVOL_RAW'].iloc[-1]) / session_frac

    # ATR 14
    high_low = df['High'] - df['Low']
    high_close = (df['High'] - df['Close'].shift()).abs()
    low_close = (df['Low'] - df['Close'].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df['ATR_14'] = tr.rolling(window=14).mean()

    # ADR% (20-day Average Daily Range in percentage - Qullamaggie core metric)
    daily_range_pct = (df['High'] / df['Low'] - 1.0) * 100.0
    adr_20_pct = float(daily_range_pct.iloc[-20:].mean()) if len(daily_range_pct) >= 20 else float(daily_range_pct.mean())

    # 52-week High and Low
    past_252 = df.iloc[-252:] if len(df) >= 252 else df
    high_52w = float(past_252['High'].max())
    low_52w = float(past_252['Low'].min())

    # Multi-Horizon Relative Strength (RS) vs SPY (IBD-style weighted: 40% 3m, 20% 6m, 20% 9m, 20% 12m)
    def _ret(series, days):
        if series is None or series.empty or len(series) < days:
            return 0.0
        return float(series.iloc[-1] / series.iloc[-days] - 1.0)

    stock_r63 = _ret(df['Close'], 63)
    spy_r63 = _ret(spy['Close'], 63) if not spy.empty else 0.0
    stock_r126 = _ret(df['Close'], 126)
    spy_r126 = _ret(spy['Close'], 126) if not spy.empty else 0.0
    stock_r189 = _ret(df['Close'], 189)
    spy_r189 = _ret(spy['Close'], 189) if not spy.empty else 0.0
    stock_r252 = _ret(df['Close'], 252)
    spy_r252 = _ret(spy['Close'], 252) if not spy.empty else 0.0

    rs_excess_3m = (stock_r63 - spy_r63) * 100.0
    rs_excess_6m = (stock_r126 - spy_r126) * 100.0
    rs_excess_9m = (stock_r189 - spy_r189) * 100.0
    rs_excess_1y = (stock_r252 - spy_r252) * 100.0

    rs_weighted_excess = (0.40 * rs_excess_3m) + (0.20 * rs_excess_6m) + (0.20 * rs_excess_9m) + (0.20 * rs_excess_1y)
    # Map weighted excess return to an institutional 1-99 RS Rating
    rs_rating = int(np.clip(np.round(55 + rs_weighted_excess * 1.35), 1, 99))

    # True Peak-to-Trough Pullback Depth (never misclassifies an upward rally as a 'wide & loose' crash base!)
    def _true_pullback_depth_pct(sub_df):
        if sub_df is None or len(sub_df) < 2:
            return 0.0
        highs = sub_df['High'].values.astype(float)
        lows = sub_df['Low'].values.astype(float)
        running_peak = np.maximum.accumulate(highs)
        dds = np.where(running_peak > 0, (running_peak - lows) / running_peak * 100.0, 0.0)
        return float(np.max(dds)) if len(dds) > 0 else 0.0

    # Volatility Contraction Pattern (VCP) & Volume Dry-Up (VDU) detection
    recent_20 = df.iloc[-20:]
    recent_10 = df.iloc[-10:]
    recent_5 = df.iloc[-5:]
    swing_20 = _true_pullback_depth_pct(recent_20)
    swing_10 = _true_pullback_depth_pct(recent_10)
    swing_5 = _true_pullback_depth_pct(recent_5)

    is_vcp = (swing_20 > swing_10) and (swing_10 >= swing_5 * 0.90) and (swing_5 <= 8.5) and (swing_20 <= 33.0)

    # Recent 3-day peak institutional volume on up-days (so Day-2 follow-through after a 3x EP/breakout is credited!)
    recent_3_up_rvol = float(df['RVOL'].iloc[-1])
    if len(df) >= 4:
        sub_3 = df.iloc[-3:]
        prev_c3 = df['Close'].shift(1).iloc[-3:]
        for idx_3, row_3 in sub_3.iterrows():
            pc3 = float(prev_c3.loc[idx_3]) if not pd.isna(prev_c3.loc[idx_3]) else 0.0
            if pc3 > 0 and float(row_3['Close']) >= pc3:
                recent_3_up_rvol = max(recent_3_up_rvol, float(row_3['RVOL']))

    # Volume Dry-Up (VDU): Recent 5-day volume contracting below 85% of 50-day average, or at least one ultra-quiet day (<65% Vol_SMA_50)
    vol_sma_50_curr = float(df['Vol_SMA_50'].iloc[-1]) if df['Vol_SMA_50'].iloc[-1] > 0 else 1.0
    recent_5_avg_vol = float(recent_5['Volume'].mean())
    recent_5_min_vol = float(recent_5['Volume'].min())
    is_vdu = (recent_5_avg_vol <= vol_sma_50_curr * 0.85) or (recent_5_min_vol <= vol_sma_50_curr * 0.65)

    # Qullamaggie Momentum Pole (run-up over prior 1 to 3 months)
    window_65 = df.iloc[-65:] if len(df) >= 65 else df
    low_65d = float(window_65['Low'].iloc[:-5].min()) if len(window_65) > 10 else float(window_65['Low'].min())
    high_25d = float(df.iloc[-25:]['High'].max())
    prior_pole_gain_pct = float(((high_25d - low_65d) / low_65d) * 100.0) if low_65d > 0 else 0.0

    # Qullamaggie Episodic Pivot (EP) detection in last 15 trading sessions
    ep_detected = False
    ep_info = None
    if len(df) >= 20:
        sub_15 = df.iloc[-15:]
        prev_closes = df['Close'].shift(1).iloc[-15:]
        for idx_dt, row_b in sub_15.iterrows():
            pc = prev_closes.loc[idx_dt]
            if pc and pc > 0:
                day_gain_pct = ((row_b['Close'] - pc) / pc) * 100.0
                gap_pct = ((row_b['Open'] - pc) / pc) * 100.0
                day_rvol = row_b['Volume'] / row_b['Vol_SMA_20'] if row_b['Vol_SMA_20'] > 0 else 1.0
                if (day_gain_pct >= 6.5 or gap_pct >= 5.0) and day_rvol >= 1.8 and df['Close'].iloc[-1] >= row_b['Low']:
                    ep_detected = True
                    ep_info = {
                        "date": idx_dt.strftime("%Y-%m-%d"),
                        "gain_pct": round(float(day_gain_pct), 1),
                        "rvol": round(float(day_rvol), 2),
                        "ep_low": round(float(row_b['Low']), 2)
                    }

    # Structural tight swing low (for accurate stop-loss placement)
    tight_swing_low = float(df.iloc[-7:]['Low'].min())

    curr = df.iloc[-1]
    prev = df.iloc[-2]

    sma_200_slope = float((df['SMA_200'].iloc[-1] - df['SMA_200'].iloc[-20]) / df['SMA_200'].iloc[-20] * 100) if len(df) >= 220 else 0.0
    sma_150_slope = float((df['SMA_150'].iloc[-1] - df['SMA_150'].iloc[-20]) / df['SMA_150'].iloc[-20] * 100) if len(df) >= 170 else 0.0

    return {
        "price": float(curr['Close']),
        "today_open": float(curr['Open']),
        "today_high": float(curr['High']),
        "today_low": float(curr['Low']),
        "prev_close": float(prev['Close']),
        "sma_50": float(curr['SMA_50']),
        "sma_150": float(curr['SMA_150']),
        "sma_200": float(curr['SMA_200']),
        "ema_10": float(curr['EMA_10']),
        "ema_20": float(curr['EMA_20']),
        "volume": int(curr['Volume']),
        "vol_sma_20": float(curr['Vol_SMA_20']),
        "vol_sma_50": float(curr['Vol_SMA_50']),
        "rvol": float(curr['RVOL']),
        "rvol_raw": float(curr['RVOL_RAW']),
        "recent_breakout_rvol": round(float(recent_3_up_rvol), 2),
        "session_fraction": round(float(session_frac), 2),
        "atr_14": float(curr['ATR_14']),
        "adr_pct": round(adr_20_pct, 2),
        "high_52w": float(high_52w),
        "low_52w": float(low_52w),
        "pct_above_52w_low": float((curr['Close'] - low_52w) / low_52w * 100),
        "pct_below_52w_high": float((high_52w - curr['Close']) / high_52w * 100),
        "sma_200_slope_pct": float(sma_200_slope),
        "sma_150_slope_pct": float(sma_150_slope),
        "dist_from_sma_150_pct": float((curr['Close'] - curr['SMA_150']) / curr['SMA_150'] * 100),
        "dist_from_sma_50_pct": float((curr['Close'] - curr['SMA_50']) / curr['SMA_50'] * 100),
        "rs_excess_3m": float(rs_excess_3m),
        "rs_excess_1y": float(rs_excess_1y),
        "rs_weighted_excess": round(float(rs_weighted_excess), 1),
        "rs_rating": rs_rating,
        "swing_20": float(swing_20),
        "swing_10": float(swing_10),
        "swing_5": float(swing_5),
        "is_vcp": bool(is_vcp),
        "is_vdu": bool(is_vdu),
        "prior_pole_gain_pct": round(prior_pole_gain_pct, 1),
        "ep_detected": bool(ep_detected),
        "ep_info": ep_info,
        "tight_swing_low": round(tight_swing_low, 2)
    }


def _extract_statement_metric(df: pd.DataFrame, row_keys: list) -> float:
    """Safely extracts the most recent non-null numeric value from a yfinance financial statement DataFrame."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    for key in row_keys:
        if key in df.index:
            series = df.loc[key].dropna()
            if len(series) > 0:
                return float(series.iloc[0])
    return None


def _extract_yoy_growth_from_statement(df: pd.DataFrame, row_keys: list) -> float:
    """Computes YoY growth from the two most recent columns of a financial statement if info is missing."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    for key in row_keys:
        if key in df.index:
            series = df.loc[key].dropna()
            if len(series) >= 2 and float(series.iloc[1]) > 0:
                return float((series.iloc[0] - series.iloc[1]) / abs(series.iloc[1]))
    return None


def _extract_two_statement_metrics(df: pd.DataFrame, row_keys: list):
    """Returns (current_val, prev_val) from the two most recent non-null statement columns, or (None, None)."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None, None
    for key in row_keys:
        if key in df.index:
            series = df.loc[key].dropna()
            if len(series) >= 2:
                return float(series.iloc[0]), float(series.iloc[1])
    return None, None


# ==========================================
# AGENT 1: FUNDAMENTAL & FORENSIC SPECIALIST
# ==========================================
def agent_fundamental(data, tech):
    info = data.get("info", {})
    financials = data.get("financials")
    cashflow = data.get("cashflow")
    balance_sheet = data.get("balance_sheet")

    quote_type = info.get("quoteType", "").upper()
    long_name = info.get("longName", "")
    is_etf = quote_type in ["ETF", "MUTUALFUND"] or "ETF" in long_name or "Fund" in long_name or "Index" in long_name

    if is_etf:
        category = info.get("category", "סקטור טכנולוגיה / מדד")
        total_assets = info.get("totalAssets", None)
        trailing_pe = info.get("trailingPE", None)

        score = 8
        checks = [
            f"🛡️ מבנה קרן סל / מדד (ETF): {long_name or 'קרן סל סקטוריאלית'} – פיזור סיכון מובנה על פני סל חברות מובילות"
        ]
        if total_assets and total_assets > 1e9:
            checks.append(f"✅ היקף נכסים מוסדי ענק (AUM): ${total_assets/1e9:.2f}B (נזילות מוסדית גבוהה ביותר)")
        else:
            checks.append("✅ נזילות וסחירות מוסדית גבוהה (קרן סל מובילה ופעילה בוול-סטריט)")

        if trailing_pe:
            checks.append(f"📊 מכפיל רווח סקטוריאלי משוקלל: P/E = {trailing_pe:.1f}x")
        checks.append("ℹ️ הערת מתודולוגיה: בדיקות דוחות של חברה בודדת אינן רלוונטיות למדד; נמדד פיזור ונזילות מוסדית.")

        return {
            "agent": "סוכן ניתוח פונדמנטלי ואיכות פיננסית",
            "score": f"{score}/10",
            "raw_score": score,
            "recommendation": "BULLISH",
            "key_findings": checks,
            "summary": f"קרן סל איכותית ({category}) עם פיזור מוסדי רחב וחוסן מבני"
        }

    # Resilient Extraction with Statement Fallbacks
    rev_growth = info.get("revenueGrowth")
    if rev_growth is None:
        rev_growth = _extract_yoy_growth_from_statement(financials, ["Total Revenue", "Operating Revenue"])

    earnings_growth = info.get("earningsGrowth")
    if earnings_growth is None:
        earnings_growth = _extract_yoy_growth_from_statement(financials, ["Net Income", "Net Income Common Stockholders"])

    fcf = info.get("freeCashflow")
    if fcf is None:
        fcf = _extract_statement_metric(cashflow, ["Free Cash Flow"])
        if fcf is None:
            ocf = _extract_statement_metric(cashflow, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
            capex = _extract_statement_metric(cashflow, ["Capital Expenditure"])
            if ocf is not None:
                fcf = ocf + (capex if capex and capex < 0 else -(capex or 0))

    net_income = info.get("netIncomeToCommon")
    if net_income is None:
        net_income = _extract_statement_metric(financials, ["Net Income", "Net Income Common Stockholders"])

    ebitda = info.get("ebitda")
    if ebitda is None:
        ebitda = _extract_statement_metric(financials, ["EBITDA", "Normalized EBITDA"])

    total_debt = info.get("totalDebt")
    if total_debt is None:
        total_debt = _extract_statement_metric(balance_sheet, ["Total Debt", "Long Term Debt"])

    cash = info.get("totalCash")
    if cash is None:
        cash = _extract_statement_metric(balance_sheet, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"])

    curr_ratio = info.get("currentRatio")
    peg = info.get("pegRatio") or info.get("trailingPegRatio")
    fwd_pe = info.get("forwardPE")
    trail_pe = info.get("trailingPE")
    gross_margins = info.get("grossMargins")
    operating_margins = info.get("operatingMargins")
    roic = info.get("returnOnEquity") or info.get("returnOnAssets")

    score = 0
    checks = []

    # 1. Revenue & Earnings Growth (Minervini CAN SLIM / SEPA acceleration)
    if rev_growth is not None:
        if rev_growth >= 0.15 or (earnings_growth and earnings_growth >= 0.25):
            score += 2
            eg_str = f", צמיחת רווחים +{earnings_growth*100:.0f}%" if earnings_growth and earnings_growth > 0 else ""
            checks.append(f"✅ צמיחת הכנסות מואצת: +{rev_growth*100:.1f}% YoY{eg_str} (מעל רף 15% מוסדי)")
        elif rev_growth > 0:
            score += 1
            checks.append(f"⚠️ צמיחת הכנסות חיובית מתונה: +{rev_growth*100:.1f}% YoY")
        else:
            checks.append(f"❌ התכווצות הכנסות: {rev_growth*100:.1f}% YoY")
    else:
        score += 1
        checks.append("ℹ️ נתוני צמיחת הכנסות לא דווחו במלואם ב-API")

    # 2. Free Cash Flow Conversion (Forensic Quality: FCF / Net Income > 80%)
    if fcf is not None and net_income is not None and net_income > 0:
        fcf_conv = fcf / net_income
        if fcf_conv >= 0.8:
            score += 2
            checks.append(f"✅ איכות תזרים פורנזית: FCF/Net Income = {fcf_conv*100:.0f}% (מעל 80% מזומן אמיתי ללא ניפוח חשבונאי)")
        elif fcf_conv > 0.45:
            score += 1
            checks.append(f"⚠️ המרת תזרים סבירה: FCF/Net Income = {fcf_conv*100:.0f}%")
        else:
            checks.append(f"❌ דגל אזהרה חשבונאי (Accrual Risk): FCF/Net Income = {fcf_conv*100:.0f}% בלבד")
    elif fcf is not None and fcf > 0:
        score += 2
        checks.append(f"✅ תזרים מזומנים חופשי חיובי וחזק (FCF): ${fcf/1e9:.2f}B")
    else:
        checks.append("❌ תזרים מזומנים חופשי (FCF) שלילי או חלש")

    # 3. Capital Efficiency & Margins (ROIC / ROE > 15% or Gross Margin > 50%)
    if roic is not None and roic >= 0.15:
        score += 2
        checks.append(f"✅ יעילות הון וחפיר תחרותי: ROE/ROIC = {roic*100:.1f}% (מעל רף 15%)")
    elif operating_margins is not None and operating_margins >= 0.18:
        score += 2
        checks.append(f"✅ רווחיות תפעולית גבוהה: Operating Margin = {operating_margins*100:.1f}%")
    elif (roic is not None and roic > 0.08) or (gross_margins is not None and gross_margins >= 0.45):
        score += 1
        gm_str = f"רווח גולמי {gross_margins*100:.0f}%" if gross_margins else f"ROE {roic*100:.1f}%"
        checks.append(f"⚠️ יעילות הון מתונה ({gm_str})")
    else:
        checks.append("❌ תשואה נמוכה על ההון ושולי רווח צרים")

    # 4. Balance Sheet Resilience (Net Debt / EBITDA < 2x)
    net_debt = (total_debt or 0) - (cash or 0)
    if net_debt <= 0 and (cash or 0) > 0:
        score += 2
        checks.append(f"✅ מאזן מבצר (Net Cash): קופת מזומנים עולה על החוב ב-${abs(net_debt)/1e9:.2f}B")
    elif ebitda and ebitda > 0:
        debt_ebitda = net_debt / ebitda
        if debt_ebitda <= 2.0:
            score += 2
            checks.append(f"✅ איתנות פיננסית: חוב נטו / EBITDA = {debt_ebitda:.2f}x (בטוח <2.0x)")
        elif debt_ebitda <= 3.5:
            score += 1
            checks.append(f"⚠️ מינוף בינוני: חוב נטו / EBITDA = {debt_ebitda:.2f}x")
        else:
            checks.append(f"❌ מינוף גבוה: חוב נטו / EBITDA = {debt_ebitda:.2f}x")
    elif curr_ratio and curr_ratio >= 1.4:
        score += 2
        checks.append(f"✅ יחס שוטף בריא (נזילות): {curr_ratio:.2f}x")
    else:
        score += 1

    # 5. Valuation & Implied PEG (Resilient when Yahoo omits pegRatio)
    effective_peg = peg
    if effective_peg is None and fwd_pe and fwd_pe > 0:
        growth_pct = max((earnings_growth or 0) * 100, (rev_growth or 0) * 100)
        if growth_pct > 5:
            effective_peg = fwd_pe / growth_pct

    if effective_peg is not None and effective_peg > 0:
        if effective_peg <= 1.5:
            score += 2
            checks.append(f"✅ תמחור אטרקטיבי ביחס לצמיחה: PEG = {effective_peg:.2f} (<= 1.5)")
        elif effective_peg <= 2.4:
            score += 1
            checks.append(f"⚠️ תמחור צמיחה סביר: PEG = {effective_peg:.2f}")
        else:
            checks.append(f"⚠️ תמחור פרמיה מתוח: PEG = {effective_peg:.2f}")
    elif fwd_pe and 0 < fwd_pe <= 28:
        score += 2
        checks.append(f"✅ מכפיל רווח עתידי סביר: Forward P/E = {fwd_pe:.1f}x")
    elif gross_margins and gross_margins >= 0.55 and rev_growth and rev_growth >= 0.15:
        score += 1
        checks.append(f"ℹ️ תמחור מניית צמיחה מובילה (רווח גולמי {gross_margins*100:.0f}%)")

    # 6. Forensic Literature Checks (Altman Z-Score, Beneish Accruals Proxy, FCF Yield)
    mcap = info.get("marketCap")
    total_assets = _extract_statement_metric(balance_sheet, ["Total Assets"])
    total_liab = _extract_statement_metric(balance_sheet, ["Total Liabilities Net Minority Interest", "Total Liab", "Total Liabilities"])
    working_cap = _extract_statement_metric(balance_sheet, ["Working Capital"])
    if working_cap is None:
        ca = _extract_statement_metric(balance_sheet, ["Current Assets", "Total Current Assets"])
        cl = _extract_statement_metric(balance_sheet, ["Current Liabilities", "Total Current Liabilities"])
        if ca is not None and cl is not None:
            working_cap = ca - cl
    retained_earn = _extract_statement_metric(balance_sheet, ["Retained Earnings"]) or 0.0
    ebit_val = _extract_statement_metric(financials, ["EBIT", "Operating Income"])
    rev_curr, rev_prev = _extract_two_statement_metrics(financials, ["Total Revenue", "Operating Revenue"])
    rec_curr, rec_prev = _extract_two_statement_metrics(balance_sheet, ["Accounts Receivable", "Receivables", "Net Receivables"])
    ocf_val = _extract_statement_metric(cashflow, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])

    if total_assets and total_assets > 0 and total_liab and total_liab > 0 and ebit_val is not None and rev_curr is not None and mcap:
        wc_part = 1.2 * ((working_cap or 0.0) / total_assets)
        re_part = 1.4 * (retained_earn / total_assets)
        ebit_part = 3.3 * (ebit_val / total_assets)
        mcap_part = 0.6 * (mcap / total_liab)
        rev_part = 1.0 * (rev_curr / total_assets)
        z_score = round(wc_part + re_part + ebit_part + mcap_part + rev_part, 2)
        if z_score > 2.99:
            checks.append(f"🛡️ איתנות אשראי אלטמן (Altman Z-Score = {z_score:.2f} > 3.0) — אזור בטוח מפני חדלות פירעון")
        elif z_score >= 1.81:
            checks.append(f"⚠️ Altman Z-Score = {z_score:.2f} (אזור אפור 1.81-2.99 — מעקב חוב נדרש)")
        else:
            score -= 1
            checks.append(f"❌ דגל סיכון אלטמן (Altman Z-Score = {z_score:.2f} < 1.81) — סיכון מאזני/אשראי")

    dsri_flag = False
    dsri_val = None
    if rec_curr is not None and rec_prev is not None and rev_curr and rev_prev and rec_prev > 0 and rev_curr > 0 and rev_prev > 0:
        dsri_val = round((rec_curr / rev_curr) / (rec_prev / rev_prev), 2)
        if dsri_val >= 1.25:
            dsri_flag = True

    cfo_ni_ratio = (ocf_val / net_income) if (ocf_val is not None and net_income is not None and net_income > 0) else None
    if dsri_flag or (cfo_ni_ratio is not None and cfo_ni_ratio < 0.70):
        score -= 1
        detail = f"DSRI={dsri_val:.2f}x" if dsri_val is not None else f"CFO/NI={cfo_ni_ratio*100:.0f}%"
        checks.append(f"🚨 דגל פורנזי (Beneish Accruals Proxy, {detail}): גידול חריג בחייבים או פער מול תזרים מפעילות")
    elif dsri_val is not None:
        checks.append(f"✅ אימות איכות הכנסות (Beneish DSRI = {dsri_val:.2f}x <= 1.25x): אין סימני ניפוח חייבים")

    if fcf is not None and mcap and mcap > 0:
        fcf_yield_pct = round((fcf / mcap) * 100.0, 2)
        if fcf_yield_pct >= 3.5:
            score += 1
            checks.append(f"✅ תשואת תזרים חופשי (FCF Yield): +{fcf_yield_pct:.2f}% ביחס לשווי שוק")
        elif fcf_yield_pct > 0:
            checks.append(f"ℹ️ תשואת תזרים חופשי (FCF Yield): +{fcf_yield_pct:.2f}%")
        else:
            checks.append(f"⚠️ תשואת תזרים חופשי שלילית (FCF Yield): {fcf_yield_pct:.2f}%")

    score = int(np.clip(score, 1, 10))
    recommendation = "BULLISH" if score >= 7 else ("NEUTRAL" if score >= 4 else "BEARISH")

    return {
        "agent": "סוכן ניתוח פונדמנטלי ואיכות פיננסית",
        "score": f"{score}/10",
        "raw_score": score,
        "recommendation": recommendation,
        "key_findings": checks,
        "summary": "החברה עומדת ברף איכות פונדמנטלי מוסדי" if score >= 6 else "חולשה פונדמנטלית או תמחור מתוח"
    }


# ==========================================
# AGENT 2: MINERVINI SEPA & TREND TEMPLATE
# ==========================================
def agent_minervini(data, tech):
    p = tech["price"]
    s50 = tech["sma_50"]
    s150 = tech["sma_150"]
    s200 = tech["sma_200"]
    rs_rating = tech.get("rs_rating", 50)
    is_vdu = tech.get("is_vdu", False)

    rules = []
    pass_count = 0

    # 1. Price > SMA 150 and Price > SMA 200
    c1 = p > s150 and p > s200
    pass_count += 1 if c1 else 0
    rules.append(f"{'✅' if c1 else '❌'} 1. מחיר (${p:.2f}) מעל ממוצע 150 (${s150:.2f}) וממוצע 200 (${s200:.2f})")

    # 2. SMA 150 > SMA 200
    c2 = s150 > s200
    pass_count += 1 if c2 else 0
    rules.append(f"{'✅' if c2 else '❌'} 2. ממוצע 150 (${s150:.2f}) מעל ממוצע 200 (${s200:.2f})")

    # 3. SMA 200 sloping upward
    c3 = tech["sma_200_slope_pct"] >= 0.0
    pass_count += 1 if c3 else 0
    rules.append(f"{'✅' if c3 else '❌'} 3. ממוצע 200 במגמת עלייה ({tech['sma_200_slope_pct']:+.2f}% ב-20 ימי מסחר)")

    # 4. SMA 50 > SMA 150 and SMA 50 > SMA 200
    c4 = s50 > s150 and s50 > s200
    pass_count += 1 if c4 else 0
    rules.append(f"{'✅' if c4 else '❌'} 4. ממוצע 50 (${s50:.2f}) מעל ממוצעים 150 ו-200")

    # 5. Price at least 25-30% above 52w low
    c5 = tech["pct_above_52w_low"] >= 25.0
    pass_count += 1 if c5 else 0
    rules.append(f"{'✅' if c5 else '❌'} 5. מחיר גבוה ב-+{tech['pct_above_52w_low']:.1f}% משפל 52 שבועות (מינימום +25%)")

    # 6. Price within 25% of 52w high
    c6 = tech["pct_below_52w_high"] <= 25.0
    pass_count += 1 if c6 else 0
    rules.append(f"{'✅' if c6 else '❌'} 6. מחיר במרחק -{tech['pct_below_52w_high']:.1f}% משיא 52 שבועות (טווח עד 25%)")

    # 7. Weighted Relative Strength Rating (IBD / Minervini RS >= 70 ideal)
    c7 = rs_rating >= 65 or tech["rs_excess_3m"] > 0
    pass_count += 1 if c7 else 0
    if rs_rating >= 88:
        pass_count += 1.0
        rules.append(f"🔥 7. מנהיגת עוצמה יחסית קיצונית (RS Rating): {rs_rating}/99 (עודף 3 חודשים מול SPY: {tech['rs_excess_3m']:+.1f}%) — מנהיגות מובהקת!")
    else:
        rules.append(f"{'✅' if c7 else '❌'} 7. דירוג עוצמה יחסית משוקלל (RS Rating): {rs_rating}/99 (עודף 3 חודשים מול SPY: {tech['rs_excess_3m']:+.1f}%)")

    # 8. VCP + Volume Dry-Up (VDU) + Early Stage-2 Turnaround / Episodic Pivot recognition
    vcp_note = f"כיווץ משיכות-אחור (20d: {tech['swing_20']:.1f}% ⬅️ 10d: {tech['swing_10']:.1f}% ⬅️ 5d: {tech['swing_5']:.1f}%)"
    if tech["is_vcp"] and is_vdu:
        rules.append(f"🔥 תבנית VCP מושלמת + ייבוש מוכרים (Volume Dry-Up): {vcp_note}")
        pass_count += 1.5
    elif tech["is_vcp"]:
        rules.append(f"🎯 תבנית VCP הדוקה: {vcp_note}")
        pass_count += 1.0
    elif tech.get("ep_detected") and rs_rating >= 80:
        rules.append(f"🚀 מעבר מוקדם ל-Stage 2 עם Episodic Pivot (EP) ועוצמת RS {rs_rating}/99 | {vcp_note}")
        pass_count += 1.0
    elif is_vdu:
        rules.append(f"ℹ️ {vcp_note} | זוהתה דעיכת נפח מוכרים (VDU) בבסיס")
        pass_count += 0.5
    else:
        rules.append(f"ℹ️ {vcp_note}")

    score = int(np.clip(np.round((pass_count / 8.0) * 10), 1, 10))
    rec = "BULLISH (Stage 2 Uptrend)" if score >= 7 else ("NEUTRAL" if score >= 5 else "BEARISH (Disqualified)")

    return {
        "agent": "סוכן מארק מינרוויני (SEPA, VCP & RS Rating)",
        "score": f"{score}/10 (RS: {rs_rating}/99)",
        "raw_score": score,
        "recommendation": rec,
        "key_findings": rules,
        "summary": f"Stage 2 מאושר עם דירוג RS {rs_rating}/99" if score >= 7 else "אינו עומד במלוא תנאי ה-Trend Template"
    }


def _detect_kernel_patterns(hist, tech):
    """Lo, Mamaysky & Wang (MIT 2000) Gaussian Kernel Regression smoothing for Bulkowski chart patterns & 3-day/3% breakout confirmation."""
    closes = hist['Close'].dropna().values.astype(float)
    if len(closes) < 25:
        return {"pattern_code": "NONE", "pattern_name": None, "neckline": None, "breakout_confirmed": False, "confirmation_note": "אין מספיק היסטוריה להחלקה אקדמית"}

    win = min(len(closes), 60)
    y = closes[-win:]
    x = np.arange(win, dtype=float)
    h = 2.4
    # Nadaraya-Watson Gaussian Kernel Regression
    diff_mat = (x[:, None] - x[None, :]) / h
    weights = np.exp(-0.5 * (diff_mat ** 2))
    m_hat = (weights @ y) / weights.sum(axis=1)

    # Local extrema of smoothed series (excluding endpoints)
    d1 = np.diff(m_hat)
    minima_idx = [i for i in range(1, len(d1)) if d1[i - 1] < 0 <= d1[i]]
    maxima_idx = [i for i in range(1, len(d1)) if d1[i - 1] > 0 >= d1[i]]

    p = float(tech["price"])
    pole_gain = float(tech.get("prior_pole_gain_pct", 0.0))
    swing_20 = float(tech.get("swing_20", 15.0))
    dist_high = float(tech.get("pct_below_52w_high", 15.0))

    pattern_code = "NONE"
    pattern_name = None
    neckline = None

    # 1. Bulkowski Inverse Head & Shoulders (89% statistical success rate)
    if len(minima_idx) >= 3:
        i1, ih, i2 = minima_idx[-3], minima_idx[-2], minima_idx[-1]
        l1, head, l2 = m_hat[i1], m_hat[ih], m_hat[i2]
        if (i2 - i1) >= 8 and head < l1 * 0.985 and head < l2 * 0.985 and abs(l1 - l2) / max(l1, l2) <= 0.065:
            between_highs = [float(np.max(hist['High'].values[-win:][i1:i2+1]))]
            neckline = round(between_highs[0], 2)
            if p >= head * 1.03:
                pattern_code = "INV_HS"
                pattern_name = "תבנית ראש וכתפיים הפוך (Inverse H&S - 89% אמינות בולקובסקי)"

    # 2. Bulkowski Double Bottom / Adam & Eve (88% success rate)
    if pattern_code == "NONE" and len(minima_idx) >= 2:
        i1, i2 = minima_idx[-2], minima_idx[-1]
        l1, l2 = m_hat[i1], m_hat[i2]
        if (i2 - i1) >= 5 and abs(l1 - l2) / max(l1, 0.01) <= 0.048:
            mid_high = float(np.max(hist['High'].values[-win:][i1:i2+1]))
            if mid_high >= min(l1, l2) * 1.045:
                neckline = round(mid_high, 2)
                pattern_code = "DOUBLE_BOTTOM"
                pattern_name = "תחתית כפולה Adam & Eve (Double Bottom - 88% אמינות בולקובסקי)"

    # 3. High-Tight Flag (Bulkowski / Bulkowski +69% historical leader move)
    if pattern_code == "NONE" and pole_gain >= 30.0 and swing_20 <= 16.5 and dist_high <= 12.0:
        pattern_code = "HTF"
        pattern_name = f"דגל שוורי הדוק לאחר זינוק +{pole_gain:.0f}% (High-Tight Flag)"
        neckline = round(float(hist['High'].iloc[-15:].max()), 2)

    # Bulkowski 3-Day / 3% Breakout Confirmation Rule vs prior 20-day pivot (before last 3 sessions)
    breakout_confirmed = False
    confirmation_note = "טרם אושרה פריצת 3%/3-ימים"
    if len(hist) >= 25:
        prior_pivot = float(hist['High'].iloc[-24:-3].max())
        last_3_closes = closes[-3:]
        pct_above_pivot = ((p - prior_pivot) / prior_pivot) * 100.0 if prior_pivot > 0 else 0.0
        if p >= prior_pivot * 1.03:
            breakout_confirmed = True
            confirmation_note = f"✅ אישור פריצה מובהק (כלל בולקובסקי +3%): +{pct_above_pivot:.1f}% מעל שיא קודם (${prior_pivot:.2f})"
        elif bool(np.all(last_3_closes > prior_pivot)):
            breakout_confirmed = True
            confirmation_note = f"✅ אישור פריצה 3 ימים רצופים מעל שיא קודם (${prior_pivot:.2f})"
        elif p >= prior_pivot:
            confirmation_note = f"⚠️ בפריצה ראשונית מעל ${prior_pivot:.2f} (+{pct_above_pivot:.1f}%) — נדרשות עוד סגירות מעל הרמה (חוק 3 ימים / 3%)"

    return {
        "pattern_code": pattern_code,
        "pattern_name": pattern_name,
        "neckline": neckline,
        "breakout_confirmed": breakout_confirmed,
        "confirmation_note": confirmation_note,
    }


# ==========================================
# AGENT 3: BULKOWSKI STATISTICAL PATTERNS
# ==========================================
def agent_bulkowski(data, tech):
    p = tech["price"]
    rvol = tech["rvol"]
    rvol_raw = tech.get("rvol_raw", rvol)
    session_frac = tech.get("session_fraction", 1.0)
    base_depth = tech.get("swing_20", 15.0)
    is_vdu = tech.get("is_vdu", False)

    findings = []
    score = 5

    # 1. Intraday-adjusted RVOL check (also credits recent 3-day institutional breakout surge on Day-2 follow-through!)
    eff_rvol = max(rvol, float(tech.get("recent_breakout_rvol") or rvol))
    rvol_note = f" (מנורמל לשעת המסחר, נפח גולמי: {rvol_raw:.2f}x)" if session_frac < 0.98 else ""
    if rvol >= 1.5:
        score += 2
        findings.append(f"✅ נפח מסחר יחסי (RVOL): {rvol:.2f}x{rvol_note} (>1.5x אימות פריצה מוסדי מובהק)")
    elif eff_rvol >= 1.8:
        score += 2
        findings.append(f"✅ המשך פריצה מוסדית: נרשמה התפוצצות מחזור של {eff_rvol:.2f}x בימי הפריצה האחרונים (היום RVOL {rvol:.2f}x)")
    elif rvol >= 1.05:
        score += 1
        findings.append(f"⚠️ נפח מסחר יחסי (RVOL): {rvol:.2f}x{rvol_note} (ממוצע, דורש האצת ווליום בחציית ה-Pivot)")
    elif is_vdu and tech["pct_below_52w_high"] > 2.0:
        score += 1
        findings.append(f"✅ שקט מוסדי בידית (VDU - RVOL {rvol:.2f}x): חיובי בזמן התכנסות, אך חובה להמתין ל->1.5x ברגע הפריצה!")
    else:
        findings.append(f"❌ נפח מסחר חלש: {rvol:.2f}x{rvol_note} (פריצה במחזורים דלילים נכשלת ב-68% מהמקרים לפי בולקובסקי)")

    # 2. Base Depth & Geometry Quality (Uses true peak-to-trough pullback depth, NOT upward rally size!)
    if base_depth <= 18.0 and (tech["pct_below_52w_high"] <= 20.0 or tech.get("rs_rating", 50) >= 85):
        score += 2
        findings.append(f"🎯 גיאומטריית בסיס הדוקה ואיכותית: עומק משיכה אחור של {base_depth:.1f}% בלבד (מרחק {tech['pct_below_52w_high']:.1f}% מהשיא השנתי).")
    elif base_depth <= 28.0:
        score += 1
        findings.append(f"📈 מבנה התבססות תקין (Cup / Flag Base): עומק משיכה {base_depth:.1f}%, מרחק {tech['pct_below_52w_high']:.1f}% מהשיא.")
    elif base_depth > 35.0:
        score -= 2
        findings.append(f"🚨 אזהרת בסיס עמוק ורופף (Wide & Loose): תיקון חד של {base_depth:.1f}% (>35%) מעלה דרמטית את אחוזי הכישלון הסטטיסטיים!")
    else:
        findings.append(f"ℹ️ עומק משיכה בבסיס: {base_depth:.1f}% (מרחק {tech['pct_below_52w_high']:.1f}% מהשיא השנתי).")

    # 3. Gaussian Kernel Smoothing Pattern & Bulkowski 3-Day/3% Rule (MIT Lo/Mamaysky/Wang)
    kernel_info = _detect_kernel_patterns(data["hist"], tech)
    if kernel_info["pattern_name"]:
        score += 1
        findings.append(f"📐 זיהוי החלקת Kernel אקדמית (Lo et al. 2000): {kernel_info['pattern_name']}")
    if kernel_info["breakout_confirmed"]:
        score += 1
    findings.append(f"🔍 {kernel_info['confirmation_note']}")

    # 4. Statistical Measured Move Target (bounded by realistic healthy base geometry)
    healthy_move_pct = min(max(base_depth * 0.85, 14.0), 28.0) if base_depth <= 33.0 else 14.0
    target_mm = p * (1.0 + healthy_move_pct / 100.0)
    findings.append(f"📊 יעד תבנית מדוד (Bulkowski Measured Move +{healthy_move_pct:.1f}%): ${target_mm:.2f}")
    findings.append("⏱️ חלון התפתחות סטטיסטי ממוצע ליעד תבנית: 15-30 ימי מסחר")

    score = int(np.clip(score, 1, 10))
    rec = "BULLISH" if score >= 7 else ("NEUTRAL" if score >= 5 else "BEARISH")

    return {
        "agent": "סוכן תומס בולקובסקי ומחקר סטטיסטי (Lo / Brock)",
        "score": f"{score}/10",
        "raw_score": score,
        "recommendation": rec,
        "key_findings": findings,
        "summary": kernel_info["pattern_name"] or ("גיאומטריית בסיס ומחזור תואמים מודלים סטטיסטיים" if score >= 7 else "נדרש אימות מחזור פריצה או הידוק בסיס")
    }


# ==========================================
# AGENT 4: MICHO METHODOLOGY (שיטת מיכוש)
# ==========================================
def agent_micho(data, tech):
    p = tech["price"]
    s150 = tech["sma_150"]
    s200 = tech["sma_200"]
    s200_slope = tech.get("sma_200_slope_pct", 0.0)
    dist = tech["dist_from_sma_150_pct"]
    slope = tech["sma_150_slope_pct"]
    trailing_stop = round(max(float(tech.get("ema_20") or p * 0.93), float(tech.get("tight_swing_low") or p * 0.93)), 2)

    findings = []
    score = 0

    if p > s150:
        score += 4
        findings.append(f"✅ מחיר מעל עוגן 150: ${p:.2f} לעומת SMA 150 ב-${s150:.2f} (+{dist:.1f}%)")
    elif -3.0 <= dist <= 0.0 and p > s200 and s200_slope > 0:
        score += 3
        findings.append(f"⚠️ בדיקת עוגן משני (מיכוש למניות תנודתיות): מחיר ${p:.2f} נוגע ב-SMA 150 ({dist:.1f}%), אך עדיין נתמך מעל SMA 200 עולה (${s200:.2f}). יש להמתין לחזרה מעל SMA 150.")
        return {
            "agent": "סוכן שיטת מיכוש (Micha Stocks SMA 150)",
            "score": f"{score}/10",
            "raw_score": score,
            "recommendation": "NEUTRAL (SMA 200 BACKUP)",
            "key_findings": findings,
            "summary": "בבדיקת תמיכת SMA 200 משנית — ממתין לשיקום מעל 150"
        }
    else:
        findings.append(f"❌ פסילה מיידית: המחיר (${p:.2f}) מתחת לממוצע 150 (${s150:.2f}) ולעוגן 200 (${s200:.2f}) - איסור מוחלט על כניסה ללונג!")
        return {
            "agent": "סוכן שיטת מיכוש (Micha Stocks SMA 150)",
            "score": "0/10",
            "raw_score": 0,
            "recommendation": "BEARISH (DISQUALIFIED)",
            "key_findings": findings,
            "summary": "נפסל: מתחת לממוצע 150"
        }

    s50 = tech["sma_50"]
    if slope > 0.5:
        score += 3
        findings.append(f"✅ ממוצע 150 במגמת עלייה מובהקת: שיפוע +{slope:.2f}% ב-20 ימי מסחר")
    elif slope >= 0:
        score += 2
        findings.append(f"⚠️ ממוצע 150 מתיישר: שיפוע {slope:+.2f}%")
    elif s50 > s150 and p > tech["ema_20"]:
        score += 1
        findings.append(f"⚠️ שלב מעבר מוקדם (Stage 1→2): ממוצע 50 (${s50:.2f}) כבר חצה מעל 150, אך SMA 150 האיטי עדיין מתיישר ({slope:.2f}%)")
    else:
        score -= 1
        findings.append(f"❌ ממוצע 150 עדיין בשיפוע יורד ({slope:.2f}%) - סיכון לשבירה חוזרת")

    if dist <= 10.0:
        score += 3
        findings.append(f"🎯 נקודת כניסה אופטימלית: קרובה לעוגן 150 (מרחק של +{dist:.1f}% בלבד - יחס סיכוי/סיכון אידיאלי)")
    elif dist <= 18.0:
        score += 2
        findings.append(f"✅ רכיבת מגמה בריאה (+{dist:.1f}% מעל ממוצע 150): חיזוק מעל בסיס משני")
    else:
        score += 1
        findings.append(f"⚠️ מתיחה מעל ממוצע 150 (+{dist:.1f}%): מגמה עולה חזקה אך רחוקה מהעוגן — הימנע מרדיפה, העדף פולבק או סטופ נגרר ב-${trailing_stop:.2f}.")

    score = int(np.clip(score, 0, 10))
    rec = "BULLISH" if score >= 7 else ("NEUTRAL" if score >= 5 else "BEARISH")

    return {
        "agent": "סוכן שיטת מיכוש (Micha Stocks SMA 150)",
        "score": f"{score}/10",
        "raw_score": score,
        "recommendation": rec,
        "key_findings": findings,
        "summary": "אושר: מעל ממוצע 150 עולה" if score >= 7 else "מעל הממוצע אך מתוחה/מרוחקת"
    }


# ==========================================
# AGENT 5: QULLAMAGGIE VELOCITY, ADR% & EP
# ==========================================
def agent_qullamaggie(data, tech):
    p = tech["price"]
    e10 = tech["ema_10"]
    e20 = tech["ema_20"]
    atr = tech["atr_14"]
    adr_pct = tech.get("adr_pct", (atr / p) * 100.0)
    pole_pct = tech.get("prior_pole_gain_pct", 0.0)
    ep_detected = tech.get("ep_detected", False)
    ep_info = tech.get("ep_info")

    findings = []
    score = 4

    # 1. Surfing 10 EMA & 20 EMA
    if p > e10 and e10 > e20:
        score += 2
        findings.append(f"🚀 גלישת מומנטום (Surfing EMAs): מחיר מעל 10 EMA (${e10:.2f}) שמעל 20 EMA (${e20:.2f})")
    elif p >= e20 * 0.99:
        score += 1
        findings.append(f"📈 נתמכת על ממוצע מהיר 20 EMA (${e20:.2f}) בבניית דגל")
    else:
        score -= 2
        findings.append(f"❌ שבירת מומנטום קצר-טווח: מחיר מתחת ל-20 EMA (${e20:.2f})")

    # 2. ADR% (Average Daily Range % - Qullamaggie velocity filter)
    if adr_pct >= 3.2:
        score += 2
        findings.append(f"⚡ מהירות הון גבוהה (ADR 20d): {adr_pct:.1f}% ביום (עומד ברף קולמאגי >3.2% לתנועות מהירות)")
    elif adr_pct >= 2.2:
        score += 1
        findings.append(f"⚡ תנודתיות יומית סבירה (ADR 20d): {adr_pct:.1f}% ביום (ATR: ${atr:.2f})")
    else:
        findings.append(f"🐢 מניה איטית (ADR 20d = {adr_pct:.1f}% < 2.2%): מהירות הון נמוכה לסווינג קצר")

    # 3. Prior Momentum Pole (1-3 month run-up before flag)
    if pole_pct >= 30.0:
        score += 2
        findings.append(f"🏁 עמוד תורן עוצמתי (Momentum Pole): זינוק של +{pole_pct:.1f}% שקדם להתכנסות הנוכחית!")
    elif pole_pct >= 18.0:
        score += 1
        findings.append(f"📈 גל עליות מקדים של +{pole_pct:.1f}% לפני הבסיס הנוכחי")
    else:
        findings.append(f"ℹ️ ללא גל מומנטום חד מקדים (+{pole_pct:.1f}% ברבעון האחרון)")

    # 4. Episodic Pivot (EP) Catalyst Check
    if ep_detected and ep_info:
        score += 1
        findings.append(
            f"💥 זוהה Episodic Pivot (EP) בתאריך {ep_info['date']}: זינוק +{ep_info['gain_pct']}% במחזור {ep_info['rvol']}x (רצפת EP: ${ep_info['ep_low']})"
        )

    findings.append("🛡️ כלל 3-5 הימים: מכירת 1/3 ברווח ראשון והעלאת סטופ למחיר הכניסה (Breakeven).")
    score = int(np.clip(score, 1, 10))
    rec = "BULLISH" if score >= 7 else ("NEUTRAL" if score >= 5 else "BEARISH")

    return {
        "agent": "סוכן קריסטיאן קולמאגי (Velocity, ADR% & EP)",
        "score": f"{score}/10 (ADR: {adr_pct:.1f}%)",
        "raw_score": score,
        "recommendation": rec,
        "key_findings": findings,
        "summary": f"מומנטום חזק (ADR {adr_pct:.1f}%, תורן +{pole_pct:.0f}%)" if score >= 7 else "קצב מומנטום בינוני"
    }


# ==========================================
# AGENT 6: CATALYST, EARNINGS & SEC FILINGS
# ==========================================
def agent_catalyst_news(data, tech):
    earnings_days = data.get("earnings_days")
    earnings_date = data.get("earnings_date")
    news_items = data.get("news", [])

    findings = []
    score = 6

    if earnings_days is not None:
        if earnings_days < 0:
            findings.append(f"✅ דוחות כספיים אחרונים פורסמו לפני {-earnings_days} ימים – השוק עיכל את התוצאות, חלון מסחר נקי.")
            score += 2
        elif earnings_days <= 7:
            score -= 4
            findings.append(f"🚨 אזהרת אירוע בינארי חמורה: דוחות כספיים בעוד {earnings_days} ימים בלבד ({earnings_date})! סכנת גאפ נגדי העוקף פקודות סטופ-לוס.")
        elif earnings_days <= 14:
            score -= 2
            findings.append(f"⚠️ קרבה לדיווח דוחות: בעוד {earnings_days} ימים ({earnings_date}) – סיכון בינארי, מתאים לסווינג קצר בלבד או לסגירה לפני הפרסום.")
        elif earnings_days <= 25:
            score += 1
            findings.append(f"ℹ️ דוחות כספיים צפויים בעוד {earnings_days} ימים ({earnings_date}) – חלון סווינג תקין.")
        else:
            score += 2
            findings.append(f"✅ חלון מסחר נקי מדוחות: {earnings_days} ימים עד לדיווח הבא ({earnings_date}) – הגנה מקסימלית מהפתעות בינאריות.")
    else:
        findings.append("ℹ️ לא זוהה תאריך דוחות קרוב בלוח השנה הקרוב (חלון שקט).")
        score += 1

    catalyst_hits = 0
    negative_hits = 0
    if news_items:
        findings.append(f"📰 נסרקו {len(news_items)} כותרות חדשות אחרונות:")
        for item in news_items[:3]:
            title = item.get("title", "")
            cat = item.get("category", "חדשות כלליות")
            findings.append(f"   • [{cat}] {title}")
            t_low = title.lower()
            if any(w in t_low for w in ["ai", "deal", "beat", "surge", "growth", "upgrade", "record", "contract", "cloud", "launch", "buy"]):
                catalyst_hits += 1
            elif any(w in t_low for w in ["drop", "teeter", "fall", "downgrade", "investigation", "lawsuit", "warn", "probe", "miss", "cut"]):
                negative_hits += 1

        if catalyst_hits > negative_hits:
            score += 1
            findings.append("⚡ סנטימנט כותרות חיובי: נוכחות קטליזטורים עסקיים וטכנולוגיים תומכים.")
        elif negative_hits > catalyst_hits:
            score -= 1
            findings.append("⚠️ סנטימנט כותרות זהיר: כותרות מזהירות מתיקון או פגיעה במומנטום.")
    else:
        findings.append("ℹ️ לא אותרו כותרות חדשות חריגות ב-72 השעות האחרונות.")

    score = max(min(score, 10), 1)

    if score >= 7:
        rec = "BULLISH"
        summary = "חלון מסחר נקי מדוחות עם קטליזטורים תומכים"
    elif score >= 5:
        rec = "NEUTRAL"
        summary = "סנטימנט סביר, דורש מעקב מועדי דוחות"
    else:
        rec = "BEARISH (HIGH EVENT RISK)"
        summary = "סיכון אירוע בינארי גבוה (דוחות קרובים או כותרות שליליות)"

    return {
        "agent": "סוכן קטליזטורים, חדשות ואירועי SEC (Catalyst & News)",
        "score": f"{score}/10",
        "raw_score": score,
        "recommendation": rec,
        "key_findings": findings,
        "summary": summary,
        "days_to_earnings": earnings_days,
        "earnings_date": str(earnings_date) if earnings_date else None,
        "recent_news": news_items
    }


def compute_true_breakout_pivot(hist: pd.DataFrame, tech: dict, candidate_neckline: float = None) -> dict:
    """
    Institutional Multi-Timeframe Resistance & Breakout Trigger Engine.
    Uses completed prior bars (hist.iloc[:-1]) to define resistance so today's own
    intraday breakout high is NEVER mistaken for unbroken overhead resistance!
    """
    p = float(tech["price"])
    today_high = float(tech.get("today_high") or p)
    prior_hist = hist.iloc[:-1] if len(hist) >= 5 else hist

    sub130 = prior_hist.iloc[-130:] if len(prior_hist) >= 130 else prior_hist
    recent_30 = prior_hist.iloc[-30:] if len(prior_hist) >= 30 else prior_hist
    recent_15 = prior_hist.iloc[-15:] if len(prior_hist) >= 15 else prior_hist
    recent_10 = prior_hist.iloc[-10:] if len(prior_hist) >= 10 else prior_hist

    prior_60_high = float(prior_hist["High"].iloc[-60:].max()) if len(prior_hist) >= 5 else float(hist["High"].max())
    macro_high_30 = float(recent_30["High"].max())
    high_15 = float(recent_15["High"].max())
    close_15 = float(recent_15["Close"].max())
    high_10 = float(recent_10["High"].max())

    # Case 1: Active Breakout today above prior 15-day / 60-day pivot!
    if p >= prior_60_high * 0.999 or (p >= high_15 * 1.002 and (today_high >= macro_high_30 * 0.998 or p >= float(prior_hist["Close"].iloc[-1]) * 1.02)):
        broken_piv = high_15 if (p >= high_15 * 1.002 and high_15 < prior_60_high) else prior_60_high
        return {
            "pivot": round(broken_piv, 2),
            "wick_ceiling": round(max(today_high, macro_high_30), 2),
            "macro_resistance": round(max(macro_high_30, today_high), 2),
            "is_active_breakout": True,
            "is_wick_rejection_zone": False,
            "broken_prior_pivot": round(candidate_neckline, 2) if (candidate_neckline and candidate_neckline < broken_piv * 0.99) else None,
        }

    # Collect multi-month 3-bar local swing highs above current price (excluding last 2 bars)
    highs_arr = sub130["High"].values.astype(float)
    closes_arr = sub130["Close"].values.astype(float)
    historical_swing_levels = []
    for i in range(2, max(len(sub130) - 2, 2)):
        h_val = highs_arr[i]
        c_val = closes_arr[i]
        if h_val >= np.max(highs_arr[i - 2:i]) and h_val >= np.max(highs_arr[i + 1:min(len(sub130), i + 3)]):
            if h_val > p * 1.003:
                historical_swing_levels.append(h_val)
            if c_val > p * 1.003:
                historical_swing_levels.append(c_val)

    # Check if recent 15-day action has a clear overhead ceiling above current price
    if high_15 > p * 1.003:
        # Detect repeated upper-wick rejection wall (e.g., RBLX stalling at $58.00-$58.10 closes with wicks to $59.06)
        wick_spread_pct = ((high_15 - close_15) / close_15) * 100.0 if close_15 > 0 else 0.0
        rejection_wicks_count = int(np.sum((recent_15["High"].values > close_15 * 1.002) & (recent_15["Close"].values <= close_15 * 1.0005)))

        if close_15 > p * 1.004 and wick_spread_pct >= 1.15 and rejection_wicks_count >= 2:
            # Anchor trigger at the closing resistance wall + any matching historical swing highs within 1.2%
            nearby_hist = [lvl for lvl in historical_swing_levels if abs(lvl - close_15) / close_15 <= 0.012]
            supply_wall = float(np.median([close_15] + nearby_hist)) if nearby_hist else close_15
            supply_wall = max(supply_wall, close_15)
            return {
                "pivot": round(supply_wall, 2),
                "wick_ceiling": round(high_15, 2),
                "macro_resistance": round(max(macro_high_30, high_15), 2),
                "is_active_breakout": False,
                "is_wick_rejection_zone": True,
                "broken_prior_pivot": round(candidate_neckline, 2) if (candidate_neckline and candidate_neckline < p * 0.995) else None,
            }

        # Standard tight VCP / handle ceiling in recent 10-15 bars
        base_pivot = high_10 if high_10 > p * 1.003 else high_15
        if candidate_neckline and (p * 1.005 < candidate_neckline <= high_15 * 1.01):
            base_pivot = candidate_neckline
        return {
            "pivot": round(base_pivot, 2),
            "wick_ceiling": round(high_15, 2),
            "macro_resistance": round(macro_high_30, 2),
            "is_active_breakout": False,
            "is_wick_rejection_zone": False,
            "broken_prior_pivot": round(candidate_neckline, 2) if (candidate_neckline and candidate_neckline < p * 0.995) else None,
        }

    # Case 3: Price cleared the 15-day high, look for immediate overhead resistance in 30d / 130d swing highs
    overhead_candidates = [lvl for lvl in historical_swing_levels if lvl > p * 1.005]
    if macro_high_30 > p * 1.005:
        overhead_candidates.append(macro_high_30)
    if candidate_neckline and candidate_neckline > p * 1.005:
        overhead_candidates.append(candidate_neckline)

    if overhead_candidates:
        nearest_overhead = min(overhead_candidates)
        return {
            "pivot": round(nearest_overhead, 2),
            "wick_ceiling": round(max(overhead_candidates), 2),
            "macro_resistance": round(max(macro_high_30, nearest_overhead), 2),
            "is_active_breakout": False,
            "is_wick_rejection_zone": False,
            "broken_prior_pivot": round(candidate_neckline, 2) if (candidate_neckline and candidate_neckline < p * 0.995) else None,
        }

    # Fallback: stock is at multi-month highs
    fallback_piv = max(high_15, macro_high_30, p)
    return {
        "pivot": round(fallback_piv, 2),
        "wick_ceiling": round(fallback_piv, 2),
        "macro_resistance": round(fallback_piv, 2),
        "is_active_breakout": p >= fallback_piv * 0.998,
        "is_wick_rejection_zone": False,
        "broken_prior_pivot": None,
    }


def detect_technical_pattern(hist, tech):
    recent_30 = hist.iloc[-30:] if len(hist) >= 30 else hist
    recent_10 = hist.iloc[-10:] if len(hist) >= 10 else hist

    # True Peak-to-Trough Pullback Depth over recent 30 sessions (never mislabels an upward rally as a deep crash base!)
    h30 = recent_30['High'].values.astype(float)
    l30 = recent_30['Low'].values.astype(float)
    run_peak_30 = np.maximum.accumulate(h30)
    dd_30 = np.where(run_peak_30 > 0, (run_peak_30 - l30) / run_peak_30 * 100.0, 0.0)
    base_depth_pct = round(float(np.max(dd_30)), 1) if len(dd_30) > 0 else 15.0

    macro_high = float(recent_30['High'].max())
    base_low = float(recent_30['Low'].min())

    tight_low = float(tech.get("tight_swing_low") or recent_10['Low'].min())

    start_date = recent_30.index[0].strftime("%Y-%m-%d")
    end_date = recent_30.index[-1].strftime("%Y-%m-%d")

    p = tech["price"]
    is_vcp = tech.get("is_vcp", False)
    is_vdu = tech.get("is_vdu", False)
    dist_high = tech.get("pct_below_52w_high", 0)
    rvol = tech.get("rvol", 1.0)
    kernel_info = _detect_kernel_patterns(hist, tech)
    k_code = kernel_info.get("pattern_code", "NONE")
    k_neck = kernel_info.get("neckline")

    pivot_info = compute_true_breakout_pivot(hist, tech, candidate_neckline=k_neck)
    resistance_pivot = pivot_info["pivot"]
    wick_note = (
        f" (חומת סגירה אופקית ב-${resistance_pivot:.2f}, שיא פתילי דחייה ב-${pivot_info['wick_ceiling']:.2f})"
        if pivot_info.get("is_wick_rejection_zone") else ""
    )
    broken_neck_note = (
        f" קו הצוואר הראשוני (${pivot_info['broken_prior_pivot']:.2f}) כבר נפרץ והפך לתמיכה, וכעת המניה נבחנת מול תקרת ההיצע ב-${resistance_pivot:.2f}."
        if pivot_info.get("broken_prior_pivot") else ""
    )

    if is_vcp:
        vdu_tag = " + ייבוש מוכרים (VDU)" if is_vdu else ""
        name = f"תבנית כיווץ תנודתיות (VCP Base{vdu_tag}) - מינרוויני"
        desc = f"התכנסות מחירים הדרגתית עם דעיכת תנודתיות (20d: {tech['swing_20']:.1f}% ⬅️ 10d: {tech['swing_10']:.1f}% ⬅️ 5d: {tech['swing_5']:.1f}%). טריגר פריצה ב-${resistance_pivot:.2f}{wick_note}."
        status = "מתכנסת לקראת פריצת Pivot" if p < resistance_pivot * 0.99 else "על סף פריצת בסיס"
    elif k_code == "HTF":
        name = kernel_info["pattern_name"]
        desc = f"זינוק מוקדם של +{tech.get('prior_pole_gain_pct', 0):.0f}% והתכנסות דחוסה של {base_depth_pct}% מתחת לטריגר ${resistance_pivot:.2f}{wick_note}."
        status = "מומנטום נפיץ — מעקב צמוד לפריצה"
    elif k_code == "INV_HS":
        name = kernel_info["pattern_name"]
        desc = f"זיהוי החלקת Kernel (Lo et al. 2000): מבנה ראש וכתפיים הפוך עם טריגר התנגדות ב-${resistance_pivot:.2f}{wick_note}.{broken_neck_note}"
        status = "בפריצה פעילה" if pivot_info["is_active_breakout"] else "ממתינה לפריצת התנגדות"
    elif k_code == "DOUBLE_BOTTOM":
        name = kernel_info["pattern_name"]
        desc = f"זיהוי החלקת Kernel (Lo et al. 2000): מבנה W של תחתית כפולה עם רצפה ב-${base_low:.2f} וטריגר פריצה ב-${resistance_pivot:.2f}{wick_note}.{broken_neck_note}"
        status = "בפריצה פעילה" if pivot_info["is_active_breakout"] else ("בבדיקת התנגדות משנית (Shelf)" if pivot_info.get("broken_prior_pivot") else "בבניית אגף ימני מתחת ל-Pivot")
    elif dist_high <= 6.5 and p > tech["ema_20"]:
        name = "דגל שוורי / פריצת שיא (High-Tight Flag / Flat Base) - קולמאגי"
        desc = f"דשדוש צפוף בעומק {base_depth_pct}% בסמוך לשיא שנתי מתחת ל-${resistance_pivot:.2f}{wick_note}, נתמך בממוצעי 10/20 EMA."
        status = "פריצה בתהליך" if (pivot_info["is_active_breakout"] and rvol >= 1.5) else "ממתין לפריצת Pivot במחזור"
    elif p > tech["sma_150"] and dist_high <= 15.0:
        name = "בסיס התבססות מעל עוגן 150 (Micho SMA 150 Base)"
        desc = f"רכיבה חיובית מעל ממוצע 150 ({tech['dist_from_sma_150_pct']:+.1f}% מעליו), תמיכה ב-${base_low:.2f} וטריגר פריצה ב-${resistance_pivot:.2f}{wick_note}."
        status = "התבססות בריאה מתחת ל-Pivot"
    elif dist_high <= 24.0:
        name = "תבנית ספל וידית / בסיס ביניים (Cup-with-Handle Consolidation)"
        desc = f"מבנה התבססות בעומק {base_depth_pct}% עם ידית ימנית (תמיכה: ${tight_low:.2f}) לקראת טריגר פריצה ב-${resistance_pivot:.2f}{wick_note}."
        status = "בניית ידית מתחת ל-Pivot"
    else:
        name = "תעלת דשדוש ותיקון רוחבי (Consolidation Channel)"
        desc = f"טווח מחירים ({base_depth_pct}%) בין רצפת ${base_low:.2f} לתקרת ההיצע ב-${resistance_pivot:.2f}{wick_note}."
        status = "ממתין לפריצת תקרת הטווח"

    return {
        "name": name,
        "description": desc,
        "status": status,
        "resistance": round(resistance_pivot, 2),
        "wick_ceiling": pivot_info["wick_ceiling"],
        "macro_resistance": pivot_info["macro_resistance"],
        "is_active_breakout": pivot_info["is_active_breakout"],
        "is_wick_rejection_zone": pivot_info["is_wick_rejection_zone"],
        "support": round(base_low, 2),
        "tight_support": round(tight_low, 2),
        "depth_pct": base_depth_pct,
        "breakout_confirmed": kernel_info.get("breakout_confirmed", False),
        "confirmation_note": kernel_info.get("confirmation_note", ""),
        "start_date": start_date,
        "end_date": end_date
    }


def generate_plain_explanation(action, score, bullish_votes, total_agents, tech, pattern):
    p = tech["price"]
    s150 = tech["sma_150"]
    rvol = tech["rvol"]
    rs_rating = tech.get("rs_rating", 50)
    adr_pct = tech.get("adr_pct", 2.5)

    if p > s150:
        trend_part = (
            f"המניה נסחרת ב-${p:.2f}, כ-{tech['dist_from_sma_150_pct']:+.1f}% מעל ממוצע 150 (עוגן מיכוש), "
            f"עם דירוג עוצמה יחסית (RS) של {rs_rating}/99 ומהירות תנועה יומית (ADR) של {adr_pct:.1f}%. "
            f"זהו אינדיקטור מובהק למגמה עולה (Stage 2). "
        )
    else:
        trend_part = f"המניה נסחרת ב-${p:.2f}, כ-{abs(tech['dist_from_sma_150_pct']):.1f}% מתחת לממוצע 150 (עוגן מיכוש). הימצאות מתחת לממוצע זה פוסלת כניסת לונג מוסדית. "

    pattern_part = f"על הגרף זיהינו את '{pattern['name']}'. טריגר הפריצה (Pivot) ניצב ב-${pattern['resistance']:.2f}, ושפל ההגנה של הידית ב-${pattern.get('tight_support', pattern['support']):.2f}. "

    if rvol >= 1.5:
        volume_part = f"נפח המסחר היחסי המנורמל ({rvol:.2f}x) מאשר כניסה של כסף מוסדי אמיתי. "
    elif tech.get("is_vdu"):
        volume_part = f"במהלך ההתכנסות נרשם 'ייבוש מוכרים' חיובי (Volume Dry-Up, RVOL נוכחי {rvol:.2f}x) – כעת ממתינים להתפוצצות מחזור (>1.5x) ברגע חציית ה-Pivot. "
    else:
        volume_part = f"נפח המסחר כרגע שקט ({rvol:.2f}x) – עדיין חסרה 'התפוצצות מחזור' שתבטיח פריצה אמינה ללא מלכודת. "

    if "LOW VOLUME" in action:
        bottom_line = f"⚠️ בשורה התחתונה: המחיר נמצא באזור ה-Pivot (${pattern['resistance']:.2f}), אך נפח המסחר נמוך ({rvol:.2f}x)! קנייה ללא ווליום מוסדי היא מלכודת קונים (Bull Trap). המתן לעליית מחזור מעל 1.5x."
    elif "EXECUTE" in action:
        bottom_line = f"💡 בשורה התחתונה: כל התנאים התיישרו – יש כאן אישור כניסה מבוקר עם סטופ לוס מבני קשיח מתחת לשפל הידית."
    elif "WATCHLIST" in action:
        bottom_line = f"💡 בשורה התחתונה: המניה איכותית אבל אסור לקפוץ אליה מוקדם מדי. ממתינים בסבלנות לפריצה ברורה של תקרת ה-${pattern['resistance']:.2f} במחזור גבוה, ורק אז נכנסים."
    else:
        bottom_line = f"💡 בשורה התחתונה: יחס הסיכוי מול הסיכון כרגע לרעתנו. שומרים על המזומן ולא פותחים פוזיציה במבנה מחיר לא יציב."

    return {
        "headline": f"למה ניתן ציון {score} והחלטה '{action.split(' ')[0]} {action.split(' ')[1] if len(action.split(' ')) > 1 else ''}'?",
        "explanation": f"{trend_part}{pattern_part}{volume_part}",
        "bottom_line": bottom_line
    }


def generate_timeframe_outlooks(p, tech, pattern, master_levels, agent_reports):
    s150 = tech["sma_150"]
    e20 = tech["ema_20"]
    rvol = tech["rvol"]
    stop = master_levels["stop_loss"]
    tp1 = master_levels["take_profit_1"]
    tp2 = master_levels["take_profit_2"]
    risk_pct = master_levels["risk_pct"]

    fund_agent = agent_reports[0] if len(agent_reports) > 0 else {}
    fund_bullish = "BULLISH" in fund_agent.get("recommendation", "")

    if p > e20 and rvol >= 1.3 and p >= pattern["resistance"] * 0.985:
        st_action = "כניסה מבוקרת (Swing Long)"
        st_color = "green"
    elif p > e20:
        st_action = "המתנה לפריצת Pivot (Pivot Pending)"
        st_color = "amber"
    else:
        st_action = "הימנעות מקצר טווח (No Setup)"
        st_color = "red"

    st_desc = (
        f"מסלול סווינג ומהירות הון (קולמאגי ומינרוויני): מיועד לתנועה חדה של 6%-15% תוך 3 עד 15 ימי מסחר. "
        f"טריגר כניסה בפריצת ${pattern['resistance']:.2f}, סטופ מבני צמוד ב-${stop:.2f} ({risk_pct:.1f}% סיכון). "
        f"במחיר ${tp1:.2f} מממשים 1/3 מהכמות ומעלים סטופ למחיר הכניסה (Breakeven). אם המניה לא מייצרת תנועה חיובית תוך 5-7 ימים – סוגרים את הטרייד (Time Stop)."
    )

    if p > s150 and fund_bullish:
        lt_action = "החזקה מומלצת במגמה (Position Long)"
        lt_color = "green"
    elif p > s150:
        lt_action = "מעקב מגמתי מותנה (Trend Watch)"
        lt_color = "amber"
    else:
        lt_action = "פסול לטווח ארוך מתחת ל-150 (Disqualified)"
        lt_color = "red"

    lt_desc = (
        f"מסלול מגמה עמוקה (שיטת מיכוש ומודל פונדמנטלי): מיועד לרכיבה על גל שוק מלא שנמשך חודשים, כל עוד המניה נשארת מעל עוגן ממוצע 150 (${s150:.2f}). "
        f"במסלול זה מתעלמים מתנודתיות ורעשים יומיים. הסטופ המרכזי מבוסס על שבירה וסגירה שבועית מתחת ל-SMA 150, עם יעד פתוח לרכיבה על מנהיגת שוק."
    )

    return {
        "short_term": {
            "title": "⚡ טווח קצר (סווינג ומומנטום: 3-15 ימים)",
            "status": st_action,
            "badge_color": st_color,
            "trigger": f"${pattern['resistance']:.2f}",
            "stop_loss": f"${stop:.2f}",
            "target": f"${tp1:.2f} (רווח מהיר)",
            "description": st_desc
        },
        "long_term": {
            "title": "💎 טווח בינוני-ארוך (השקעת מגמה: חודשים)",
            "status": lt_action,
            "badge_color": lt_color,
            "anchor_support": f"${s150:.2f} (ממוצע 150)",
            "target": f"${tp2:.2f}+ (רכיבה במגמה)",
            "description": lt_desc
        }
    }


# ==========================================
# MASTER ARBITER SUPER-AGENT (סוכן-העל)
# ==========================================
def master_arbiter(ticker_data, tech_data, agent_reports, min_profit_threshold: float = 10.0):
    p = tech_data["price"]
    atr = tech_data["atr_14"]
    s150 = tech_data["sma_150"]
    e20 = tech_data["ema_20"]

    # Weightings:
    # Fundamental: 15%, Minervini: 25%, Bulkowski: 10%, Micho: 25%, Qullamaggie: 15%, Catalyst/News: 10%
    if len(agent_reports) == 6:
        weights = [0.15, 0.25, 0.10, 0.25, 0.15, 0.10]
    else:
        weights = [0.20, 0.25, 0.15, 0.25, 0.15]
    raw_scores = [r["raw_score"] for r in agent_reports]
    base_agents_score = round(sum(w * s for w, s in zip(weights, raw_scores)), 2)

    # Incorporate Live Market Regime Adjustment (RS >= 90 market-defying leaders get softened bear-market drag per O'Neil/Minervini!)
    market_cues = get_live_market_cues()
    raw_regime_mod = float(market_cues.get("regime_score_modifier", 0.0))
    rs_curr = int(tech_data.get("rs_rating", 50))
    if raw_regime_mod < 0.0:
        if rs_curr >= 90:
            regime_mod = round(raw_regime_mod * 0.5, 2)
        elif rs_curr >= 80:
            regime_mod = round(raw_regime_mod * 0.75, 2)
        else:
            regime_mod = raw_regime_mod
    else:
        regime_mod = raw_regime_mod
    weighted_score = max(min(base_agents_score + regime_mod, 9.9), 0.5)
    actual_regime_mod = round(weighted_score - base_agents_score, 2)

    bullish_votes = sum(1 for r in agent_reports if "BULLISH" in r["recommendation"])
    total_agents = len(agent_reports)

    # Pattern Detection
    pattern = detect_technical_pattern(ticker_data["hist"], tech_data)

    # 1. Entry Price (Breakout Trigger vs Active Breakout)
    res_val = float(pattern.get("resistance") or p)
    is_active_bo = bool(pattern.get("is_active_breakout", False))
    if res_val > p:
        entry_price = res_val
    elif is_active_bo and p <= res_val * 1.035:
        entry_price = p
    else:
        entry_price = max(res_val, p)

    # 2. Structural Stop Loss (placed below the tight swing low of the handle/contraction + 0.25 ATR buffer)
    tight_low = float(pattern.get("tight_support") or tech_data.get("tight_swing_low") or (entry_price - atr * 1.5))
    structural_stop = tight_low - (0.25 * atr)
    structural_dist = entry_price - structural_stop

    # Ensure stop is neither impossibly tight (< 3.5% or < 1.35 ATR) nor wider than Minervini's 7% max loss rule
    min_stop_dist = max(atr * 1.35, entry_price * 0.035)
    max_stop_dist = entry_price * 0.070
    stop_dist = float(np.clip(structural_dist, min_stop_dist, max_stop_dist))
    stop_loss = entry_price - stop_dist
    risk_pct = (stop_dist / entry_price) * 100.0

    # 3. Take Profit Targets (Fixes the Deep-Base Bug!)
    tp1_gain_target_pct = max(risk_pct * 1.8, 6.0)
    tp1 = entry_price * (1.0 + tp1_gain_target_pct / 100.0)

    base_depth = pattern.get("depth_pct", 15.0)
    pole_gain = tech_data.get("prior_pole_gain_pct", 15.0)
    adr_pct = tech_data.get("adr_pct", 2.5)

    # Healthy measured move uses healthy base depth (<= 30%) or 45% of prior momentum pole + ADR velocity
    before_geom = weighted_score
    if base_depth <= 32.0:
        measured_upside_pct = max(base_depth * 0.9, pole_gain * 0.42, adr_pct * 4.5, risk_pct * 2.8, 12.0)
    else:
        # Wide & loose base (>32% depth): do NOT reward a crash with a massive fake target!
        measured_upside_pct = max(min(pole_gain * 0.35, 16.0), risk_pct * 2.2, 10.0)
        weighted_score = max(round(weighted_score - 0.6, 1), 1.0)
    base_geometry_mod = round(weighted_score - before_geom, 2)

    tp2_gain_pct = round(min(measured_upside_pct, 35.0), 1)
    tp2 = entry_price * (1.0 + tp2_gain_pct / 100.0)

    tp3_gain_pct = round(max(tp2_gain_pct * 1.6, 25.0), 1)
    tp3 = entry_price * (1.0 + tp3_gain_pct / 100.0)

    tp1_gain_pct = round(((tp1 - entry_price) / entry_price) * 100.0, 1)

    # 4. User-Configured Profit Potential Filter
    profit_penalty_note = None
    is_profit_adequate = True
    before_profit = weighted_score
    if tp2_gain_pct < min_profit_threshold:
        is_profit_adequate = False
        weighted_score = max(round(weighted_score - 2.0, 1), 0.5)
        profit_penalty_note = (
            f"❌ נפסל בשל פוטנציאל רווח נמוך: היעד המדוד (+{tp2_gain_pct}%) קטן מהרף המינימלי שלך ({min_profit_threshold}%). "
            f"רווח קטן אינו מצדיק את הסיכון בסטופ (-{risk_pct:.1f}%)."
        )
    elif tp2_gain_pct >= 18.0 and base_depth <= 30.0:
        weighted_score = min(round(weighted_score + 0.3, 1), 9.9)
        profit_penalty_note = f"🎯 פוטנציאל רווח א-סימטרי מעולה: +{tp2_gain_pct}% ליעד מדוד TP2 מול סטופ מבני צמוד של -{risk_pct:.1f}%."
    else:
        profit_penalty_note = f"✅ פוטנציאל רווח תקין: +{tp2_gain_pct}% ליעד TP2 (עומד ברף המינימום הנדרש של {min_profit_threshold}%)."
    profit_potential_mod = round(weighted_score - before_profit, 2)

    # Disqualify if price is below SMA 150 (Hard Micho Rule)
    below_sma150 = p < s150
    before_sma150 = weighted_score
    if below_sma150:
        weighted_score = min(weighted_score, 3.8)
    sma150_cap_mod = round(weighted_score - before_sma150, 2)

    # Decision Logic (STRICTLY requires live price >= Pivot for EXECUTE LONG — never trigger below pivot!)
    if not below_sma150 and bullish_votes >= 4 and weighted_score >= 6.8 and is_profit_adequate:
        if p < res_val:
            action = f"המתנה לפריצת טריגר ${res_val:.2f} (WATCHLIST / BUY-STOP @ PIVOT)"
            status_color = "🟡"
        elif p > res_val * 1.038:
            action = f"המתנה לנסיגה — מתוחה מעל הטריגר ${res_val:.2f} (EXTENDED ABOVE PIVOT)"
            status_color = "🟡"
        elif tech_data["rvol"] < 1.15:
            action = "המתנה לאישור מחזור ב-Pivot (WATCHLIST / LOW VOLUME AT PIVOT)"
            status_color = "🟡"
        else:
            action = "כניסה מומלצת לטרייד (EXECUTE LONG)"
            status_color = "🟢"
    elif not is_profit_adequate and weighted_score >= 5.0 and not below_sma150:
        action = f"המתנה / פוטנציאל רווח נמוך מ-{min_profit_threshold}% (+{tp2_gain_pct}%)"
        status_color = "🟡"
    elif not below_sma150 and bullish_votes >= 3 and weighted_score >= 5.5:
        action = f"המתנה להשלמת בסיס / פריצת ${res_val:.2f} (WATCHLIST / PIVOT PENDING)"
        status_color = "🟡"
    elif not below_sma150 and weighted_score >= 4.8:
        action = f"מעקב זהיר — ממתין לשיפור תנאים / פולבק (CAUTIOUS WATCH)"
        status_color = "🟡"
    else:
        action = "הימנעות מוחלטת (AVOID / DISQUALIFIED)"
        status_color = "🔴"

    days_tp1 = int(np.clip(np.ceil((tp1 - entry_price) / max(atr * 1.3, 0.01)), 3, 25))
    days_tp2 = int(np.clip(np.ceil((tp2 - entry_price) / max(atr * 1.1, 0.01)), 7, 45))

    alt_exits = [
        f"שבירה וסגירה יומית מובהקת מתחת לממוצע 150 (${s150:.2f}) - יציאה מוחלטת של 100% מהפוזיציה (כלל מיכוש).",
        f"שבירת ממוצע נע מעריכי 20 EMA (${e20:.2f}) בסגירת יום - סגירת יתרת הרץ (כלל קולמאגי).",
        f"Time-Stop קשיח: אם המניה מדשדשת ולא משיגה לפחות +2.5% רווח תוך 5 עד 7 ימי מסחר - סגירה במחיר שוק (חוק מהירות הון).",
        f"אירוע דוחות כספיים קרוב במניה תנודתית - שקילת מימוש או צמצום לפני הדיווח למניעת גאפ נגדי."
    ]
    if not is_profit_adequate:
        alt_exits.insert(0, f"אזהרת יעד מוגבל: יעד TP2 (+{tp2_gain_pct}%) מתחת לרף המבוקש ({min_profit_threshold}%). אין לבצע כניסה ללא א-סימטריית רווח/סיכון.")

    levels_dict = {
        "entry_price": float(np.round(entry_price, 2)),
        "stop_loss": float(np.round(stop_loss, 2)),
        "risk_pct": float(np.round(risk_pct, 2)),
        "take_profit_1": float(np.round(tp1, 2)),
        "take_profit_2": float(np.round(tp2, 2)),
        "take_profit_3": float(np.round(tp3, 2)),
        "tp1_gain_pct": tp1_gain_pct,
        "tp2_gain_pct": tp2_gain_pct,
        "is_profit_adequate": is_profit_adequate,
        "profit_note": profit_penalty_note
    }

    action_alert = compute_action_alert(p, tech_data, pattern, levels_dict, action)

    plain_summary = generate_plain_explanation(
        action, f"{weighted_score:.1f}", bullish_votes, total_agents, tech_data, pattern
    )
    if not is_profit_adequate and "explanation" in plain_summary:
        plain_summary["explanation"] += f" {profit_penalty_note}"

    timeframe_outlooks = generate_timeframe_outlooks(
        p, tech_data, pattern, levels_dict, agent_reports
    )

    score_steps = [
        {"label": "ציון סוכנים בסיסי", "delta": round(base_agents_score, 1), "value_after": round(base_agents_score, 1), "kind": "base", "note": "שקלול 6 סוכנים מתודולוגיים"}
    ]
    running_val = round(base_agents_score, 1)
    if actual_regime_mod != 0.0:
        running_val = round(max(min(base_agents_score + actual_regime_mod, 9.9), 0.5), 1)
        score_steps.append({"label": "מצב שוק (SPY/VIX)", "delta": actual_regime_mod, "value_after": running_val, "kind": "pos" if actual_regime_mod > 0 else "neg", "note": market_cues.get("market_stance", "")})
    if base_geometry_mod != 0.0:
        running_val = round(max(running_val + base_geometry_mod, 1.0), 1)
        score_steps.append({"label": "מבנה בסיס רחב", "delta": base_geometry_mod, "value_after": running_val, "kind": "neg", "note": f"עומק בסיס {base_depth:.1f}% (>32%)"})
    if profit_potential_mod != 0.0:
        running_val = round(weighted_score if sma150_cap_mod == 0 else running_val + profit_potential_mod, 1)
        score_steps.append({"label": "פוטנציאל רווח (TP2)", "delta": profit_potential_mod, "value_after": running_val, "kind": "pos" if profit_potential_mod > 0 else "neg", "note": f"TP2 +{tp2_gain_pct}% מול רף {min_profit_threshold}%"})
    if sma150_cap_mod != 0.0:
        score_steps.append({"label": "חסימת SMA 150 (מיכוש)", "delta": sma150_cap_mod, "value_after": round(weighted_score, 1), "kind": "neg", "note": "מתחת לממוצע 150 — הגבלת ציון ל-3.8"})

    score_breakdown = {
        "base_agents_score": round(base_agents_score, 1),
        "market_regime_mod": actual_regime_mod,
        "base_geometry_mod": base_geometry_mod,
        "profit_potential_mod": profit_potential_mod,
        "sma150_cap_mod": sma150_cap_mod,
        "monte_carlo_mod": 0.0,
        "backtest_mod": 0.0,
        "final_score": round(weighted_score, 1),
        "steps": score_steps,
    }

    return {
        "status_color": status_color,
        "action": action,
        "composite_score": f"{weighted_score:.1f}/10",
        "score_breakdown": score_breakdown,
        "agent_consensus": f"{bullish_votes}/{total_agents} סוכנים ממליצים LONG",
        "entry_price": levels_dict["entry_price"],
        "stop_loss": levels_dict["stop_loss"],
        "risk_pct": levels_dict["risk_pct"],
        "take_profit_1": levels_dict["take_profit_1"],
        "days_tp1": days_tp1,
        "take_profit_2": levels_dict["take_profit_2"],
        "days_tp2": days_tp2,
        "take_profit_3": levels_dict["take_profit_3"],
        "tp1_gain_pct": tp1_gain_pct,
        "tp2_gain_pct": tp2_gain_pct,
        "is_profit_adequate": is_profit_adequate,
        "profit_note": profit_penalty_note,
        "alternative_exits": alt_exits,
        "pattern": pattern,
        "plain_summary": plain_summary,
        "timeframe_outlooks": timeframe_outlooks,
        "action_alert": action_alert,
        "market_regime": {
            "stance": market_cues.get("market_stance"),
            "exposure": market_cues.get("minervini_exposure_level"),
            "vix": market_cues.get("vix"),
            "distribution_days": market_cues.get("distribution_days")
        }
    }


def compute_action_alert(p, tech, pattern, levels, action):
    rvol = tech.get("rvol", 1.0)
    res = float(pattern.get("resistance") or p)
    stop = float(levels.get("stop_loss") or (p * 0.95))

    dist_to_pivot_pct = round(((res - p) / p) * 100, 2) if p > 0 else 0
    dist_to_stop_pct = round(((p - stop) / p) * 100, 2) if p > 0 else 0

    # Priority 1: Low Volume Warning at Pivot
    if "LOW VOLUME" in action or (abs(p - res) / res <= 0.02 and rvol < 1.2):
        return {
            "active": True,
            "type": "VOLUME_WARNING",
            "severity": "warning",
            "icon": "⚠️",
            "badge": "אזהרת מלכודת: נגיעה ב-Pivot ללא מחזור",
            "headline": f"המניה נושקת לרמת הפריצה (${res:.2f}), אך נפח המסחר חלש ({rvol:.2f}x)",
            "short_directive": "אל תקנה בפקודת Market! המתן למחזור מוסדי >1.5x",
            "reason": f"מחיר המניה (${p:.2f}) עומד בקרבת נקודת הפריצה המתוכננת (${res:.2f}), אך מחזור המסחר המנורמל ({rvol:.2f}x) נמוך מהסף המוסדי (מינימום 1.5x). קיימת סכנת מלכודת שוורים (Bull Trap).",
            "action_command": "אל תקנה בפקודת Market! המתן לעליית מחזור מוסדי או הצב פקודת Buy Stop מותנית בלבד.",
            "rules_reference": "כלל מינרוויני וקולמאגי: פריצה ללא אישור מחזור מוסדי נכשלת ביותר מ-70% מהמקרים ומסתיימת בנסיגה חזרה לתוך הבסיס."
        }

    # Priority 2: Confirmed Institutional Breakout (High Volume)
    if (p >= res * 0.99 and p <= res * 1.025) and rvol >= 1.2:
        return {
            "active": True,
            "type": "BREAKOUT_CONFIRMED",
            "severity": "success",
            "icon": "🚀",
            "badge": "התראת פריצה מאושרת: כניסה מוסדית!",
            "headline": f"פריצה מאושרת מעל ${res:.2f} בליווי מחזור חזק ({rvol:.2f}x)!",
            "short_directive": f"ביצוע כניסה של 50% מהפוזיציה, סטופ ב-${stop:.2f}",
            "reason": f"מחיר המניה (${p:.2f}) חצה את נקודת ה-Pivot ונפח המסחר מאשר כניסת קונים מוסדיים אגרסיבית.",
            "action_command": f"ביצוע כניסה של 50% מהפוזיציה במחיר עד ${res*1.015:.2f}. סטופ קשיח ב-${stop:.2f}.",
            "rules_reference": "כלל פריצה: קונים 50% ראשוניים מיד, וממתינים לאישור המשך (+1.5%) לחיזוק הפוזיציה."
        }

    # Priority 3: Extended beyond Pivot (> 2.5% above Pivot)
    if p > res * 1.025:
        ext_pct = round(((p - res) / res) * 100, 1)
        return {
            "active": True,
            "type": "EXTENDED_ALERT",
            "severity": "warning",
            "icon": "⏳",
            "badge": "אזהרת מתיחה: המניה ברחה מה-Pivot",
            "headline": f"המניה נסחרת {ext_pct}% מעל נקודת הפריצה (${res:.2f})",
            "short_directive": "אל תרדוף אחרי המניה! המתן לבדיקה חוזרת (Pullback)",
            "reason": f"המחיר טיפס מעבר לטווח הקנייה המקצועי (מעל 2.5% מהפריצה). קנייה כעת מגדילה דרמטית את הסיכון לסטופ.",
            "action_command": "אל תרדוף אחרי המניה! המתן לבדיקה חוזרת (Pullback) של ה-Pivot בטרם כניסה.",
            "rules_reference": "כלל מינרוויני: לעולם אל תקנה מניה שהתרחקה מעל 3%-5% מנקודת הפריצה המקורית."
        }

    # Priority 4: Dangerously Close to Stop Loss (within 1.5% of stop)
    if 0 <= dist_to_stop_pct <= 1.5:
        return {
            "active": True,
            "type": "STOP_PROXIMITY",
            "severity": "danger",
            "icon": "🛡️",
            "badge": "אזהרת סיכון: קירבה לסטופ לוס",
            "headline": f"המניה במרחק {dist_to_stop_pct}% בלבד מרמת ההגנה (${stop:.2f})",
            "short_directive": "הכן יציאה מיידית ללא היסוס אם המחיר יורד מתחת לסטופ",
            "reason": f"שבירת רמה זו פוסלת את המבנה הטכני ומחייבת יציאה מיידית.",
            "action_command": "הכן יציאה מוחלטת ללא היסוס אם המחיר יורד מתחת לסטופ.",
            "rules_reference": "כלל ברזל מינרוויני: לעולם לא מזיזים סטופ לוס מטה, חותכים הפסד מוקדם."
        }

    # Priority 5: Coiling near Pivot (1.5% to 3.5%)
    if 0 < dist_to_pivot_pct <= 3.5:
        return {
            "active": True,
            "type": "COILING_ALERT",
            "severity": "info",
            "icon": "🎯",
            "badge": "התראת דריכות: מרחק נגיעה מפריצה",
            "headline": f"מרחק {dist_to_pivot_pct}% מתקרת ה-Pivot (${res:.2f})",
            "short_directive": f"הכן מראש פקודת Buy Stop ב-${res:.2f}",
            "reason": f"המניה מתכנסת בתוך בסיס הדוק ומתקרבת לנקודת ההכרעה.",
            "action_command": f"הכן מראש פקודת Buy Stop ב-${res:.2f} והגדר התראת מחיר לקראת חצייה.",
            "rules_reference": "כלל מוכנות: סוחר מקצועי מגדיר את פקודות הטריגר והסטופ לפני שהנר פורץ."
        }

    return None


# ==========================================
# TIME MACHINE 1: INTRADAY-AWARE MONTE CARLO SIMULATION
# ==========================================
def run_monte_carlo_simulation(symbol: str, hist: pd.DataFrame, entry_price: float, stop_loss: float, tp1: float, tp2: float, weighted_score: float):
    """
    Intraday-Aware Monte Carlo Simulation:
    Simulates 2,500 15-day swing paths sampling jointly from the stock's actual
    (Close-to-Close return, Intraday High excursion, Intraday Low excursion) over the past 90 days.
    """
    if weighted_score < 6.5:
        return {
            "executed": False,
            "eligible": False,
            "reason": "חיסכון במשאבים: סימולציית מונטה קרלו (Time Machine) מופעלת על סטאפים עם ציון איכות 6.5 ומעלה."
        }

    try:
        sub = hist.iloc[-95:].copy()
        if len(sub) < 30:
            return {"executed": False, "eligible": False, "reason": "אין מספיק נתונים היסטוריים לסימולציה."}

        prev_c = sub["Close"].shift(1)
        valid = sub.iloc[1:].copy()
        prev_c = prev_c.iloc[1:]

        # Daily close-to-close return, plus intraday high & low excursions relative to previous close
        cc_ret = (valid["Close"].values / prev_c.values) - 1.0
        high_exc = (valid["High"].values / prev_c.values) - 1.0
        low_exc = (valid["Low"].values / prev_c.values) - 1.0

        num_sims = 2500
        horizon_days = 15
        n_obs = len(cc_ret)

        rng = np.random.default_rng(abs(hash(f"{symbol}_{int(entry_price*100)}")) % (2**32))
        sampled_idx = rng.integers(0, n_obs, size=(num_sims, horizon_days))

        tp1_hits = 0
        stop_hits = 0
        neither = 0

        for i in range(num_sims):
            curr_p = entry_price
            outcome = 0  # 0 = neither, 1 = TP1, -1 = Stop
            for t in range(horizon_days):
                idx = sampled_idx[i, t]
                day_high = curr_p * (1.0 + high_exc[idx])
                day_low = curr_p * (1.0 + low_exc[idx])
                day_close = curr_p * (1.0 + cc_ret[idx])

                hit_stop = day_low <= stop_loss
                hit_tp1 = day_high >= tp1

                if hit_stop and hit_tp1:
                    # Resolve same-day conflict by direction of the daily close
                    if day_close >= curr_p:
                        outcome = 1
                    else:
                        outcome = -1
                    break
                elif hit_stop:
                    outcome = -1
                    break
                elif hit_tp1:
                    outcome = 1
                    break

                curr_p = day_close

            if outcome == 1:
                tp1_hits += 1
            elif outcome == -1:
                stop_hits += 1
            else:
                neither += 1

        tp1_pct = round(tp1_hits / num_sims * 100, 1)
        stop_pct = round(stop_hits / num_sims * 100, 1)
        neither_pct = round(neither / num_sims * 100, 1)

        decisive_total = tp1_hits + stop_hits
        win_rate_decisive = round((tp1_hits / decisive_total * 100), 1) if decisive_total > 0 else 50.0

        risk_dist = max(entry_price - stop_loss, 0.01)
        target_r = round((tp1 - entry_price) / risk_dist, 2)
        expectancy_r = round(((tp1_pct / 100.0) * target_r) - ((stop_pct / 100.0) * 1.0), 2)
        # Exact theoretical breakeven win rate for the actual Risk:Reward ratio (e.g. 35.7% for 1.8R, NOT arbitrary 46%!)
        breakeven_wr = round((1.0 / (1.0 + max(target_r, 0.5))) * 100.0, 1)

        if expectancy_r >= 0.30 and win_rate_decisive >= breakeven_wr + 8.0:
            verdict = f"יתרון סטטיסטי מובהק (כולל תנודתיות תוך-יומית High/Low): {win_rate_decisive}% מההרצות המוכרעות פגעו ב-TP1 (רף איזון ל-{target_r}R הוא {breakeven_wr}%)."
            verdict_badge = "🟢 יתרון סטטיסטי מובהק (Strong Edge)"
            badge_color = "green"
        elif expectancy_r >= 0.05 and win_rate_decisive >= breakeven_wr:
            verdict = f"תוחלת חיובית ({expectancy_r:+.2f}R): {win_rate_decisive}% פגיעה ב-TP1 ({target_r}R) מעל רף האיזון המתמטי ({breakeven_wr}%)."
            verdict_badge = "🟡 תוחלת חיובית מתונה (Positive Edge)"
            badge_color = "amber"
        elif expectancy_r >= -0.08:
            verdict = f"תוחלת שקולה ({expectancy_r:+.2f}R): {win_rate_decisive}% פגיעה ביעד מול רף איזון {breakeven_wr}% — תנודתיות תוך-יומית מאזנת את המהלך."
            verdict_badge = "⚪ שקול / ניטרלי (Neutral Odds)"
            badge_color = "neutral"
        else:
            verdict = f"נטייה סטטיסטית לסטופ ({expectancy_r:+.2f}R): {win_rate_decisive}% ליעד מתחת לרף האיזון ({breakeven_wr}%), תנודתיות המניה נוטה לנער את הסטופ."
            verdict_badge = "🔴 סיכון ניעור גבוה (Negative Edge)"
            badge_color = "red"

        return {
            "executed": True,
            "eligible": True,
            "simulations": num_sims,
            "horizon_days": horizon_days,
            "target_win_pct": tp1_pct,
            "stop_loss_pct": stop_pct,
            "open_neutral_pct": neither_pct,
            "win_rate_decisive": win_rate_decisive,
            "breakeven_win_rate": breakeven_wr,
            "target_r": target_r,
            "expectancy_r": expectancy_r,
            "verdict": verdict,
            "verdict_badge": verdict_badge,
            "badge_color": badge_color
        }
    except Exception as ex:
        return {
            "executed": False,
            "eligible": True,
            "error": str(ex)
        }


# ==========================================
# TIME MACHINE 2: HISTORICAL WALK-FORWARD BACKTESTER
# ==========================================
def run_historical_backtest(symbol: str, hist: pd.DataFrame, risk_pct_target: float = 5.0, tp1_pct_target: float = 8.0) -> dict:
    """
    Walk-forward historical backtester over the past 2 years of actual price data for `symbol`.
    Tests every past instance where the stock was in Stage 2 (Close > SMA 150, SMA 50 > SMA 150)
    and broke above its 10-day Pivot High on RVOL >= 1.15x.
    Answers: "Does this specific stock historically respect breakouts or fail into bull traps?"
    """
    try:
        df = hist.copy()
        if len(df) < 180:
            return {"executed": False, "reason": "אין מספיק היסטוריה לבדיקת Backtest."}

        df["SMA_50"] = df["Close"].rolling(50).mean()
        df["SMA_150"] = df["Close"].rolling(150).mean()
        df["SMA_150_Prev20"] = df["SMA_150"].shift(20)
        df["EMA_20"] = df["Close"].ewm(span=20, adjust=False).mean()
        df["Vol_SMA_20"] = df["Volume"].shift(1).rolling(20).mean()
        df["High_10_Prev"] = df["High"].shift(1).rolling(10).max()
        df["Low_10_Prev"] = df["Low"].shift(1).rolling(10).min()
        df["Low_7_Prev"] = df["Low"].shift(1).rolling(7).min()
        df["Close_Prev"] = df["Close"].shift(1)

        high_low = df['High'] - df['Low']
        high_close = (df['High'] - df['Close'].shift()).abs()
        low_close = (df['Low'] - df['Close'].shift()).abs()
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df['ATR_14'] = tr.rolling(14).mean()

        trades = []
        cooldown_until = -1
        horizon = 20  # 20 trading days forward evaluation window

        # Start from bar 150 up to len(df) - 5
        for i in range(150, len(df) - 5):
            if i < cooldown_until:
                continue

            row = df.iloc[i]
            c = float(row["Close"])
            o = float(row["Open"])
            h = float(row["High"])
            prev_c = float(row["Close_Prev"]) if row["Close_Prev"] > 0 else c
            s50 = float(row["SMA_50"])
            s150 = float(row["SMA_150"])
            s150_p20 = float(row["SMA_150_Prev20"]) if not pd.isna(row["SMA_150_Prev20"]) else s150
            e20 = float(row["EMA_20"])
            v20 = float(row["Vol_SMA_20"]) if row["Vol_SMA_20"] > 0 else 1.0
            rvol = float(row["Volume"]) / v20
            pivot_10 = float(row["High_10_Prev"])
            low_10 = float(row["Low_10_Prev"])
            swing_low = float(row["Low_7_Prev"])
            atr = float(row["ATR_14"]) if row["ATR_14"] > 0 else c * 0.025

            # Check prior 10-day base tightness (avoid chasing wide/loose extended swings)
            base_range_10d_pct = ((pivot_10 - low_10) / low_10 * 100.0) if low_10 > 0 else 20.0

            # Authentic Stage 2 Pivot Breakout Signal (Buy Stop triggered at pivot_10 out of a tight base)
            if (
                c > s150
                and s150 >= s150_p20 * 0.995
                and s50 >= s150 * 0.98
                and c > e20
                and prev_c <= pivot_10
                and h > pivot_10
                and c >= pivot_10 * 0.995
                and base_range_10d_pct <= 18.0
                and rvol >= 1.15
            ):
                # Buy Stop execution at Pivot (or Open if gapped above Pivot, capped at +3% max chase)
                if o > pivot_10 * 1.035:
                    continue  # Minervini rule: do not chase breakouts gapping >3.5% above pivot
                entry_p = max(pivot_10, o)
                min_sd = max(atr * 1.35, entry_p * 0.035)
                stop_dist = float(np.clip(entry_p - (swing_low - 0.25 * atr), min_sd, entry_p * 0.068))
                stop_p = entry_p - stop_dist
                tp1_dist = max(stop_dist * 1.60, entry_p * 0.055)
                tp1_p = entry_p + tp1_dist
                be_trigger_p = entry_p + (stop_dist * 0.95)

                # Evaluate forward path over next `horizon` trading sessions (with Breakeven stop management at +1R)
                fwd = df.iloc[i + 1: min(i + 1 + horizon, len(df))]
                outcome = "TIME_EXIT"
                exit_p = float(fwd["Close"].iloc[-1]) if len(fwd) > 0 else entry_p
                days_held = len(fwd)
                active_stop = stop_p
                reached_1r = False

                for d_idx, (_, f_row) in enumerate(fwd.iterrows(), start=1):
                    f_high = float(f_row["High"])
                    f_low = float(f_row["Low"])
                    if f_high >= tp1_p:
                        outcome = "WIN (TP1)"
                        exit_p = tp1_p
                        days_held = d_idx
                        break
                    if f_low <= active_stop:
                        if reached_1r:
                            outcome = "WIN (+1R Trail)"
                            exit_p = entry_p + (stop_dist * 0.5)
                        else:
                            outcome = "LOSS (Stop)"
                            exit_p = active_stop
                        days_held = d_idx
                        break
                    if f_high >= be_trigger_p:
                        reached_1r = True
                        active_stop = entry_p

                pnl_pct = round(((exit_p - entry_p) / entry_p) * 100.0, 2)
                r_mult = round((exit_p - entry_p) / stop_dist, 2)
                trades.append({
                    "date": df.index[i].strftime("%Y-%m-%d"),
                    "entry": round(entry_p, 2),
                    "stop": round(stop_p, 2),
                    "target": round(tp1_p, 2),
                    "exit": round(exit_p, 2),
                    "outcome": outcome,
                    "pnl_pct": pnl_pct,
                    "r_multiple": r_mult,
                    "days_held": days_held,
                    "rvol": round(rvol, 2)
                })
                cooldown_until = i + max(days_held, 8)

        total = len(trades)
        if total == 0:
            return {
                "executed": True,
                "total_trades": 0,
                "win_rate_pct": 0.0,
                "avg_r": 0.0,
                "avg_pnl_pct": 0.0,
                "verdict_badge": "ℹ️ ללא פריצות היסטוריות דומות",
                "badge_color": "neutral",
                "summary": f"לא אותרו פריצות Stage 2 קודמות ב-2 השנים האחרונות ב-{symbol}.",
                "recent_trades": []
            }

        wins = sum(1 for t in trades if t["outcome"].startswith("WIN") or t["r_multiple"] > 0.2)
        win_rate = round((wins / total) * 100.0, 1)
        avg_r = round(float(np.mean([t["r_multiple"] for t in trades])), 2)
        avg_pnl = round(float(np.mean([t["pnl_pct"] for t in trades])), 2)

        if win_rate >= 60.0 and avg_r >= 0.40:
            badge = f"🟢 אמינות היסטורית גבוהה ({win_rate}% הצלחה)"
            color = "green"
            summary = f"בדיקת Backtest על {total} פריצות אמת של {symbol} בשנתיים האחרונות: המניה כיבדה {wins}/{total} מהפריצות ({win_rate}%) עם תוחלת ממוצעת של {avg_r:+.2f}R לעסקה!"
        elif win_rate >= 48.0 and avg_r >= 0.0:
            badge = f"🟡 אמינות היסטורית סבירה ({win_rate}% הצלחה)"
            color = "amber"
            summary = f"בדיקת Backtest על {total} פריצות של {symbol} בשנתיים האחרונות: {wins}/{total} הצליחו ({win_rate}%), תוחלת {avg_r:+.2f}R. דורש הקפדה על מחזור RVOL גבוה."
        else:
            badge = f"🔴 היסטוריית פריצות שווא ({win_rate}% הצלחה)"
            color = "red"
            summary = f"אזהרת Backtest: מתוך {total} פריצות היסטוריות ב-{symbol}, רק {wins} הצליחו ({win_rate}%, תוחלת {avg_r:+.2f}R). המניה נוטה לניעורים/מלכודות – המתן לאישור מחזור חריג או הקטן סיכון!"

        return {
            "executed": True,
            "total_trades": total,
            "wins": wins,
            "losses": total - wins,
            "win_rate_pct": win_rate,
            "avg_r": avg_r,
            "avg_pnl_pct": avg_pnl,
            "verdict_badge": badge,
            "badge_color": color,
            "summary": summary,
            "recent_trades": list(reversed(trades[-5:]))
        }
    except Exception as ex:
        return {"executed": False, "error": str(ex)}


# ==========================================
# POSITION SIZING & BUDGET CALCULATOR
# ==========================================
def calculate_position_sizing(
    entry_price: float,
    stop_loss: float,
    tp1: float,
    tp2: float,
    account_size: float = 40000.0,
    max_risk_pct: float = 1.75,
    commission: float = 8.0,
    tax_rate_pct: float = 25.0,
):
    risk_per_share = max(entry_price - stop_loss, 0.01)
    max_dollar_risk = account_size * (max_risk_pct / 100.0)

    shares = int(max_dollar_risk / risk_per_share) if risk_per_share > 0 else 0
    # Cap position size at max 25% of trading sleeve (e.g. $10,000 bullet out of $40,000 sleeve)
    max_shares_by_equity = int((account_size * 0.25) / entry_price) if entry_price > 0 else shares
    was_capped_by_equity = False
    if shares > max_shares_by_equity and max_shares_by_equity > 0:
        shares = max_shares_by_equity
        was_capped_by_equity = True

    total_cost = round(shares * entry_price, 2)
    portfolio_pct = round((total_cost / account_size) * 100.0, 1) if account_size > 0 else 0.0
    exact_risk_at_stop = round(shares * risk_per_share, 2)
    profit_tp1 = round(shares * (tp1 - entry_price), 2)
    profit_tp2 = round(shares * (tp2 - entry_price), 2)
    rr_ratio = round((tp1 - entry_price) / risk_per_share, 2) if risk_per_share > 0 else 0.0

    econ = compute_net_trade_economics(
        shares=shares,
        entry_price=entry_price,
        stop_loss=stop_loss,
        tp1=tp1,
        tp2=tp2,
        commission_per_order=commission,
        tax_rate_pct=tax_rate_pct,
    )

    cap_note = " (הוגבל ל-25% מקסימום מקופת המסחר — כדור אחד)" if was_capped_by_equity else ""
    summary = (
        f"קנה {shares} מניות (שווי: ${total_cost:,.2f}, שהם {portfolio_pct}% מהתיק{cap_note}). "
        f"בסטופ: -${econ['net_loss_stop']:,.2f} (כולל ${econ['commission_round_trip']:.0f} עמלות). "
        f"ביעד TP2: +${econ['net_profit_tp2']:,.2f} נטו בכיס (+{econ['net_profit_tp2_pct']:.1f}% אחרי ${econ['commission_total']:.0f} עמלות ו-{tax_rate_pct:.0f}% מס)."
    )

    return {
        "account_size": account_size,
        "max_risk_pct": max_risk_pct,
        "max_dollar_risk": max_dollar_risk,
        "shares": shares,
        "entry_price": round(entry_price, 2),
        "stop_loss": round(stop_loss, 2),
        "risk_per_share": round(risk_per_share, 2),
        "total_cost": total_cost,
        "portfolio_pct": portfolio_pct,
        "exact_risk_at_stop": exact_risk_at_stop,
        "profit_tp1": profit_tp1,
        "profit_tp2": profit_tp2,
        "rr_ratio": rr_ratio,
        "summary": summary,
        **econ,
    }


def analyze_ticker(symbol: str, min_profit_threshold: float = 10.0):
    data = get_stock_data(symbol)
    tech = calculate_technical_indicators(data["hist"], data["spy"])

    rep_fund = agent_fundamental(data, tech)
    rep_miner = agent_minervini(data, tech)
    rep_bulk = agent_bulkowski(data, tech)
    rep_micho = agent_micho(data, tech)
    rep_qulla = agent_qullamaggie(data, tech)
    rep_catalyst = agent_catalyst_news(data, tech)

    agents = [rep_fund, rep_miner, rep_bulk, rep_micho, rep_qulla, rep_catalyst]
    master = master_arbiter(data, tech, agents, min_profit_threshold=min_profit_threshold)

    # Prepare candlestick and SMA chart data (last 120 trading days)
    df_calc = data["hist"].copy()
    df_calc['SMA_150'] = df_calc['Close'].rolling(window=150).mean()
    df_calc['SMA_50'] = df_calc['Close'].rolling(window=50).mean()
    tail_calc = df_calc.tail(120)

    candles = []
    sma150_series = []
    sma50_series = []

    for idx, row in tail_calc.iterrows():
        dt_str = idx.strftime("%Y-%m-%d")
        candles.append({
            "time": dt_str,
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
            "volume": int(row["Volume"]) if not pd.isna(row["Volume"]) else 0
        })
        if not pd.isna(row.get("SMA_150")):
            sma150_series.append({"time": dt_str, "value": round(float(row["SMA_150"]), 2)})
        if not pd.isna(row.get("SMA_50")):
            sma50_series.append({"time": dt_str, "value": round(float(row["SMA_50"]), 2)})

    chart_data = {
        "candles": candles,
        "sma150": sma150_series,
        "sma50": sma50_series,
        "levels": {
            "entry": master["entry_price"],
            "stop": master["stop_loss"],
            "tp1": master["take_profit_1"],
            "tp2": master["take_profit_2"],
            "tp3": master["take_profit_3"]
        },
        "pattern": master["pattern"]
    }

    # 1. Run Intraday-Aware Monte Carlo Simulation
    composite_val = float(master["composite_score"].split("/")[0])
    monte_carlo = run_monte_carlo_simulation(
        symbol=symbol.upper(),
        hist=data["hist"],
        entry_price=master["entry_price"],
        stop_loss=master["stop_loss"],
        tp1=master["take_profit_1"],
        tp2=master["take_profit_2"],
        weighted_score=composite_val
    )

    # 2. Run Historical Walk-Forward Backtest (2-Year Real Breakout Reliability)
    backtest = run_historical_backtest(
        symbol=symbol.upper(),
        hist=data["hist"],
        risk_pct_target=master["risk_pct"],
        tp1_pct_target=master["tp1_gain_pct"]
    )

    # 3. Master Arbiter Feedback Integration from Monte Carlo & Backtest
    score_breakdown = master.get("score_breakdown", {})
    sb_steps = list(score_breakdown.get("steps", []))

    if monte_carlo.get("executed"):
        win_decisive = monte_carlo.get("win_rate_decisive", 50.0)
        exp_r = monte_carlo.get("expectancy_r", 0.0)
        be_wr = monte_carlo.get("breakeven_win_rate", 38.0)
        pre_mc = composite_val

        mc_feedback = None
        if exp_r < -0.08 and win_decisive < be_wr:
            penalty = 0.8 if exp_r < -0.25 else 0.5
            composite_val = max(round(composite_val - penalty, 1), 1.0)
            master["composite_score"] = f"{composite_val:.1f}/10"
            mc_feedback = {
                "impact": "PENALTY",
                "points": -penalty,
                "reason": f"הורדת ציון (-{penalty:.1f}): מונטה קרלו (כולל High/Low תוך-יומי) מצא תוחלת שלילית ({exp_r:+.2f}R, {win_decisive}% מול רף איזון {be_wr}%)."
            }
            if composite_val < 6.8 and "EXECUTE" in master["action"]:
                master["action"] = "המתנה / מונטה קרלו פסל מובהקות (WATCHLIST / LOW MC PROBABILITY)"
                master["status_color"] = "🟡"
            elif composite_val < 4.8:
                master["action"] = "הימנעות מוחלטת (AVOID / NEGATIVE MC EXPECTANCY)"
                master["status_color"] = "🔴"
        elif exp_r >= 0.30 and win_decisive >= be_wr + 8.0:
            bonus = 0.4
            composite_val = min(round(composite_val + bonus, 1), 9.9)
            master["composite_score"] = f"{composite_val:.1f}/10"
            mc_feedback = {
                "impact": "BOOST",
                "points": +bonus,
                "reason": f"בונוס ציון (+{bonus:.1f}): מונטה קרלו אישר יתרון סטטיסטי מובהק ({win_decisive}% מעל רף איזון {be_wr}%, תוחלת {exp_r:+.2f}R)."
            }

        mc_delta = round(composite_val - pre_mc, 2)
        score_breakdown["monte_carlo_mod"] = mc_delta
        if mc_delta != 0.0:
            sb_steps.append({
                "label": "סימולציית מונטה קרלו",
                "delta": mc_delta,
                "value_after": round(composite_val, 1),
                "kind": "pos" if mc_delta > 0 else "neg",
                "note": f"הכרעות {win_decisive}%, תוחלת {exp_r:+.2f}R"
            })
        master["mc_arbiter_feedback"] = mc_feedback

    # Incorporate Historical Backtest feedback if statistically significant (>= 3 past trades)
    if backtest.get("executed") and backtest.get("total_trades", 0) >= 3:
        bt_wr = backtest.get("win_rate_pct", 50.0)
        bt_r = backtest.get("avg_r", 0.0)
        bt_n = int(backtest.get("total_trades", 0))
        pre_bt = composite_val
        if bt_wr >= 65.0 and bt_r >= 0.4:
            composite_val = min(round(composite_val + (0.3 if bt_n >= 5 else 0.2), 1), 9.9)
            master["composite_score"] = f"{composite_val:.1f}/10"
        elif bt_wr < 35.0 and bt_r < -0.1:
            bt_pen = 0.5 if bt_n >= 5 else 0.2
            composite_val = max(round(composite_val - bt_pen, 1), 1.0)
            master["composite_score"] = f"{composite_val:.1f}/10"
        bt_delta = round(composite_val - pre_bt, 2)
        score_breakdown["backtest_mod"] = bt_delta
        if bt_delta != 0.0:
            sb_steps.append({
                "label": "Backtest היסטורי (שנתיים)",
                "delta": bt_delta,
                "value_after": round(composite_val, 1),
                "kind": "pos" if bt_delta > 0 else "neg",
                "note": f"אחוז הצלחה {bt_wr:.0f}% ({bt_n} עסקאות)"
            })

    # 3b. Agent #7 — Red Team / Devil's Advocate & Closed-Loop Institutional Memory
    live_cues = get_live_market_cues()
    open_positions = load_open_positions()
    red_team_rep = agent_red_team(
        symbol=symbol.upper(),
        data=data,
        tech=tech,
        agent_reports=agents,
        master=master,
        market_cues=live_cues,
        monte_carlo=monte_carlo,
        backtest=backtest,
        open_positions=open_positions,
    )
    agents.append(red_team_rep)

    rt_penalty = float(red_team_rep.get("veto_penalty") or 0.0)
    if rt_penalty < 0.0:
        pre_rt = composite_val
        composite_val = max(round(composite_val + rt_penalty, 1), 1.0)
        master["composite_score"] = f"{composite_val:.1f}/10"
        rt_delta = round(composite_val - pre_rt, 2)
        score_breakdown["red_team_mod"] = rt_delta
        sb_steps.append({
            "label": "הצוות האדום (Red Team)",
            "delta": rt_delta,
            "value_after": round(composite_val, 1),
            "kind": "neg",
            "note": f"{red_team_rep.get('high_risk_count', 0)} דגלי סיכון גבוהים",
        })
        if red_team_rep.get("veto_triggered") and composite_val < 6.8 and "EXECUTE" in master["action"]:
            master["action"] = "המתנה / נבלם על ידי הצוות האדום (RED TEAM CAUTION)"
            master["status_color"] = "🟡"

    score_breakdown["steps"] = sb_steps
    score_breakdown["final_score"] = round(composite_val, 1)
    master["score_breakdown"] = score_breakdown

    # Keep plain_summary headline & explanation 100% synced with the FINAL score after MC, Backtest & Red Team!
    bullish_votes_final = sum(1 for a in agents[:6] if "BULLISH" in str(a.get("recommendation", "")))
    synced_plain = generate_plain_explanation(
        master["action"], f"{composite_val:.1f}", bullish_votes_final, min(len(agents), 6), tech, master.get("pattern") or {}
    )
    if not master.get("is_profit_adequate", True) and master.get("profit_note") and "explanation" in synced_plain:
        synced_plain["explanation"] += f" {master['profit_note']}"
    master["plain_summary"] = synced_plain

    memory_recall = get_institutional_memory_recall(
        symbol=symbol.upper(),
        pattern_name=(master.get("pattern") or {}).get("name", ""),
        market_cues=live_cues,
    )
    investment_committee = build_investment_committee_memo(
        symbol=symbol.upper(),
        agent_reports=agents,
        red_team_report=red_team_rep,
        master=master,
        memory_recall=memory_recall,
        market_cues=live_cues,
    )

    # 4. Position Sizing & Budget (with $40K trading sleeve, 1.75% risk = $700 max stop / $10K bullet, $8 fee & 25% tax)
    position_sizing = calculate_position_sizing(
        entry_price=master["entry_price"],
        stop_loss=master["stop_loss"],
        tp1=master["take_profit_1"],
        tp2=master["take_profit_2"],
        account_size=40000.0,
        max_risk_pct=1.75,
        commission=8.0,
        tax_rate_pct=25.0
    )

    # 5. Congress & SEC Form 4 Insider Tracker
    congress_intel = get_congress_trades_for_ticker(symbol)

    return {
        "symbol": symbol.upper(),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "current_price": tech["price"],
        "technical_summary": tech,
        "agent_reports": agents,
        "master_decision": master,
        "investment_committee": investment_committee,
        "red_team": red_team_rep,
        "chart_data": chart_data,
        "monte_carlo": monte_carlo,
        "backtest": backtest,
        "position_sizing": position_sizing,
        "congress_intel": congress_intel,
        "earnings_info": {
            "days": data.get("earnings_days"),
            "days_until": data.get("earnings_days"),
            "date": data.get("earnings_date")
        }
    }


if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    res = analyze_ticker(sym)
    print(json.dumps(res, indent=2, ensure_ascii=False))
