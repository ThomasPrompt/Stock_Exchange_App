"""One-Man AI Hedge Fund Engine (Micha Stocks Deep-Dive Architecture).

Implements:
1. Agent #7 — Red Team / Devil's Advocate (adversarial Bear Case & Veto Engine)
2. Investment Committee Protocol (Bull Case vs. Red Team Bear Case -> Pre-Mortem -> CIO Verdict)
3. Closed-Loop Institutional Memory (feeds personal closed-trade history & lessons back into live analysis)
4. Open Positions, Portfolio Heat % & Sector Correlation Guardrails
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from trade_postmortem import load_closed_trades, analyze_trade_postmortems
from app_paths import atomic_write_json, ensure_user_data_file


OPEN_POSITIONS_FILE = ensure_user_data_file(
    "open_positions.json",
    bundled_rel_parts=("dashboard", "open_positions.json"),
    default_data=[],
)

SECTOR_MAP: Dict[str, str] = {
    # Semiconductors & AI Hardware
    "NVDA": "שבבים וחומרת AI",
    "AMD": "שבבים וחומרת AI",
    "AVGO": "שבבים וחומרת AI",
    "ARM": "שבבים וחומרת AI",
    "SMCI": "שבבים וחומרת AI",
    "TSM": "שבבים וחומרת AI",
    "ASML": "שבבים וחומרת AI",
    "QCOM": "שבבים וחומרת AI",
    "MU": "שבבים וחומרת AI",
    "AMAT": "שבבים וחומרת AI",
    "LRCX": "שבבים וחומרת AI",
    "MRVL": "שבבים וחומרת AI",
    "INTC": "שבבים וחומרת AI",
    "ANET": "שבבים וחומרת AI",
    # Mega-Cap Tech & Platforms
    "AAPL": "ענקיות טכנולוגיה",
    "MSFT": "ענקיות טכנולוגיה",
    "AMZN": "ענקיות טכנולוגיה",
    "GOOGL": "ענקיות טכנולוגיה",
    "GOOG": "ענקיות טכנולוגיה",
    "META": "ענקיות טכנולוגיה",
    "NFLX": "ענקיות טכנולוגיה",
    # Enterprise Cloud, AI Software & Cyber
    "PLTR": "תוכנה, ענן וסייבר",
    "CRWD": "תוכנה, ענן וסייבר",
    "PANW": "תוכנה, ענן וסייבר",
    "NET": "תוכנה, ענן וסייבר",
    "NOW": "תוכנה, ענן וסייבר",
    "SNOW": "תוכנה, ענן וסייבר",
    "DDOG": "תוכנה, ענן וסייבר",
    "MDB": "תוכנה, ענן וסייבר",
    "SHOP": "תוכנה, ענן וסייבר",
    "APP": "תוכנה, ענן וסייבר",
    "CRM": "תוכנה, ענן וסייבר",
    "ORCL": "תוכנה, ענן וסייבר",
    # EV, Mobility & Robotics
    "TSLA": "רכב, ניידות ורובוטיקה",
    "UBER": "רכב, ניידות ורובוטיקה",
    "AXON": "רכב, ניידות ורובוטיקה",
    # Fintech & Consumer Growth
    "COIN": "פינטק ומסחר",
    "HOOD": "פינטק ומסחר",
    "AFRM": "פינטק ומסחר",
    "SOFI": "פינטק ומסחר",
    "MELI": "פינטק ומסחר",
    "SE": "פינטק ומסחר",
    "DECK": "צריכה ומומנטום",
    # Healthcare & Pharma
    "LLY": "פארמה ובריאות",
    "NVO": "פארמה ובריאות",
    "ISRG": "פארמה ובריאות",
    "UNH": "פארמה ובריאות",
    # Power, Energy & Industrials
    "VRT": "תשתיות, אנרגיה ותעשייה",
    "CEG": "תשתיות, אנרגיה ותעשייה",
    "CCJ": "תשתיות, אנרגיה ותעשייה",
    "GE": "תשתיות, אנרגיה ותעשייה",
    "CAT": "תשתיות, אנרגיה ותעשייה",
    "VST": "תשתיות, אנרגיה ותעשייה",
    # ETFs
    "SPY": "מדד / קרן סל",
    "QQQ": "מדד / קרן סל",
    "IWM": "מדד / קרן סל",
    "SMH": "שבבים וחומרת AI",
}


def get_sector_for_ticker(symbol: str, info: Optional[Dict[str, Any]] = None) -> str:
    sym = str(symbol or "").upper().strip()
    if sym in SECTOR_MAP:
        return SECTOR_MAP[sym]
    if isinstance(info, dict):
        sec = str(info.get("sector") or "").strip()
        ind = str(info.get("industry") or "").strip()
        if "Semiconductor" in ind:
            return "שבבים וחומרת AI"
        if sec == "Technology":
            return "תוכנה, ענן וסייבר"
        if sec == "Healthcare":
            return "פארמה ובריאות"
        if sec in ("Energy", "Utilities", "Industrials"):
            return "תשתיות, אנרגיה ותעשייה"
        if sec == "Financial Services":
            return "פינטק ומסחר"
        if sec:
            return sec
    return "כללי / אחר"


# ==========================================
# OPEN POSITIONS, PORTFOLIO HEAT & SECTOR CORRELATION
# ==========================================
def load_open_positions(filepath: str = OPEN_POSITIONS_FILE) -> List[Dict[str, Any]]:
    if not os.path.exists(filepath):
        save_open_positions([], filepath)
        return []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_open_positions(positions: List[Dict[str, Any]], filepath: str = OPEN_POSITIONS_FILE) -> List[Dict[str, Any]]:
    atomic_write_json(filepath, positions)
    return positions


def add_open_position(payload: Dict[str, Any], filepath: str = OPEN_POSITIONS_FILE) -> List[Dict[str, Any]]:
    positions = load_open_positions(filepath)
    sym = str(payload.get("symbol") or "").strip().upper()
    if not sym:
        raise ValueError("חסר סימול מניה")
    entry = max(float(payload.get("entry_price") or 0.0), 0.01)
    stop = max(float(payload.get("stop_loss") or (entry * 0.94)), 0.01)
    shares = max(int(float(payload.get("shares") or 1)), 1)
    sector = str(payload.get("sector") or "").strip() or get_sector_for_ticker(sym)

    positions.append({
        "id": f"pos-{int(time.time() * 1000)}",
        "symbol": sym,
        "shares": shares,
        "entry_price": round(entry, 2),
        "stop_loss": round(stop, 2),
        "sector": sector,
        "opened_date": str(payload.get("opened_date") or datetime.now().strftime("%Y-%m-%d")),
        "notes": str(payload.get("notes") or "").strip(),
    })
    save_open_positions(positions, filepath)
    return positions


def remove_open_position(pos_id: str, filepath: str = OPEN_POSITIONS_FILE) -> List[Dict[str, Any]]:
    positions = load_open_positions(filepath)
    filtered = [p for p in positions if str(p.get("id")) != str(pos_id)]
    save_open_positions(filtered, filepath)
    return filtered


def analyze_portfolio_heat(
    positions: List[Dict[str, Any]],
    account_size: float = 10000.0,
    commission: float = 8.0,
) -> Dict[str, Any]:
    """Calculates total open risk (Portfolio Heat %) & sector concentration across open positions."""
    account_size = max(float(account_size or 10000.0), 100.0)
    commission = max(float(commission or 8.0), 0.0)

    enriched: List[Dict[str, Any]] = []
    sector_map: Dict[str, Dict[str, Any]] = {}
    total_invested = 0.0
    total_heat_usd = 0.0

    for p in positions:
        sym = str(p.get("symbol") or "").upper()
        shares = max(int(p.get("shares") or 0), 0)
        entry = float(p.get("entry_price") or 0.0)
        stop = float(p.get("stop_loss") or 0.0)
        sector = str(p.get("sector") or get_sector_for_ticker(sym))

        invested = round(shares * entry, 2)
        risk_per_share = max(entry - stop, 0.0)
        risk_usd = round((shares * risk_per_share) + (2.0 * commission), 2) if shares > 0 else 0.0
        heat_pct = round((risk_usd / account_size) * 100.0, 2)
        weight_pct = round((invested / account_size) * 100.0, 1)

        total_invested = round(total_invested + invested, 2)
        total_heat_usd = round(total_heat_usd + risk_usd, 2)

        sec_entry = sector_map.setdefault(sector, {"sector": sector, "count": 0, "invested_usd": 0.0, "symbols": []})
        sec_entry["count"] += 1
        sec_entry["invested_usd"] = round(sec_entry["invested_usd"] + invested, 2)
        sec_entry["symbols"].append(sym)

        enriched.append({
            **p,
            "sector": sector,
            "invested_usd": invested,
            "weight_pct": weight_pct,
            "risk_at_stop_usd": risk_usd,
            "heat_pct": heat_pct,
        })

    total_exposure_pct = round((total_invested / account_size) * 100.0, 1)
    total_heat_pct = round((total_heat_usd / account_size) * 100.0, 2)
    remaining_heat_pct = round(max(6.0 - total_heat_pct, 0.0), 2)

    sector_breakdown = []
    concentration_warnings = []
    for sec in sorted(sector_map.values(), key=lambda x: x["invested_usd"], reverse=True):
        sec_pct = round((sec["invested_usd"] / account_size) * 100.0, 1)
        sec["pct_of_account"] = sec_pct
        sector_breakdown.append(sec)
        if sec["count"] >= 2 or sec_pct >= 40.0:
            concentration_warnings.append(
                f"⚠️ ריכוזיות סקטוריאלית ב-'{sec['sector']}': {sec['count']} פוזיציות ({', '.join(sec['symbols'])}) "
                f"המהוות {sec_pct}% מהתיק — קורלציה גבוהה ביום ירידות!"
            )

    if total_heat_pct >= 6.0:
        heat_status = "DANGER"
        heat_color = "red"
        heat_badge = f"🔴 חום תיק קריטי ({total_heat_pct:.1f}% >= 6%) — עצור פתיחת עסקאות חדשות!"
        can_add_risk = False
    elif total_heat_pct >= 4.0:
        heat_status = "CAUTION"
        heat_color = "amber"
        heat_badge = f"🟡 חום תיק גבוה ({total_heat_pct:.1f}%) — נותרה יתרת סיכון של {remaining_heat_pct:.1f}% בלבד"
        can_add_risk = True
    else:
        heat_status = "SAFE"
        heat_color = "green"
        heat_badge = f"🟢 חום תיק מבוקר ({total_heat_pct:.1f}% / 6.0% מקסימום)"
        can_add_risk = True

    return {
        "account_size": account_size,
        "positions": enriched,
        "positions_count": len(enriched),
        "total_invested_usd": total_invested,
        "total_exposure_pct": total_exposure_pct,
        "total_heat_usd": total_heat_usd,
        "total_heat_pct": total_heat_pct,
        "remaining_heat_pct": remaining_heat_pct,
        "heat_status": heat_status,
        "heat_color": heat_color,
        "heat_badge": heat_badge,
        "can_add_new_risk": can_add_risk,
        "sector_breakdown": sector_breakdown,
        "concentration_warnings": concentration_warnings,
    }


def check_candidate_correlation(
    symbol: str,
    open_positions: Optional[List[Dict[str, Any]]] = None,
    info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    sym = str(symbol or "").upper()
    positions = open_positions if open_positions is not None else load_open_positions()
    sector = get_sector_for_ticker(sym, info)
    same_sector = [
        str(p.get("symbol", "")).upper()
        for p in positions
        if (p.get("sector") or get_sector_for_ticker(p.get("symbol", ""))) == sector and str(p.get("symbol", "")).upper() != sym
    ]
    already_held = any(str(p.get("symbol", "")).upper() == sym for p in positions)
    is_crowded = len(same_sector) >= 2
    warning = None
    if already_held:
        warning = f"ℹ️ המניה {sym} כבר מוחזקת כפוזיציה פתוחה בתיק שלך."
    elif is_crowded:
        warning = f"🚨 אזהרת קורלציה סקטוריאלית: כבר פתוחות אצלך {len(same_sector)} מניות בסקטור '{sector}' ({', '.join(same_sector)})!"
    elif len(same_sector) == 1:
        warning = f"⚠️ חפיפה סקטוריאלית חלקית: כבר יש לך פוזיציה ב-{same_sector[0]} באותו סקטור ('{sector}')."

    return {
        "symbol": sym,
        "sector": sector,
        "already_held": already_held,
        "same_sector_symbols": same_sector,
        "is_crowded": is_crowded,
        "warning": warning,
    }


# ==========================================
# CLOSED-LOOP INSTITUTIONAL MEMORY (המוח הארגוני)
# ==========================================
def get_institutional_memory_recall(
    symbol: str,
    pattern_name: str = "",
    market_cues: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Connects closed-trade Postmortem memory back into live analysis so the fund learns from past trades."""
    sym = str(symbol or "").upper()
    try:
        closed = load_closed_trades()
        report = analyze_trade_postmortems(closed)
    except Exception:
        return {
            "has_history": False,
            "ticker_history_note": None,
            "setup_history_note": None,
            "active_tax_shield_usd": 0.0,
            "personal_rules": [],
            "memory_alert_level": "neutral",
        }

    trades = report.get("trades", [])
    summary = report.get("summary", {})
    active_shield = float(summary.get("active_loss_shield_usd") or 0.0)

    # 1. Exact ticker memory
    sym_trades = [t for t in trades if str(t.get("symbol", "")).upper() == sym]
    ticker_note = None
    alert_level = "neutral"
    if sym_trades:
        sym_wins = sum(1 for t in sym_trades if t["net_pnl_usd"] > 0)
        sym_net = round(sum(t["net_pnl_usd"] for t in sym_trades), 2)
        sym_avg_r = round(sum(t["realized_net_r"] for t in sym_trades) / len(sym_trades), 2)
        if sym_net >= 0:
            ticker_note = f"✅ זיכרון עבר ב-{sym}: {sym_wins}/{len(sym_trades)} עסקאות מוצלחות, רווח נטו מצטבר +${sym_net:,.0f} (ממוצע {sym_avg_r:+.2f}R)."
            alert_level = "positive"
        else:
            ticker_note = f"⚠️ זהירות מניסיון עבר ב-{sym}: הפסד מצטבר של -${abs(sym_net):,.0f} ב-{len(sym_trades)} עסקאות ({sym_avg_r:+.2f}R). הקפד על כניסה רק באישור מחזור!"
            alert_level = "warning"

    # 2. Setup / Pattern memory
    pat_upper = str(pattern_name or "").upper()
    keywords = [k for k in ["VCP", "PEAD", "150", "FLAG", "CUP"] if k in pat_upper]
    setup_trades = []
    if keywords:
        for t in trades:
            st_up = str(t.get("setup_type", "")).upper()
            if any(k in st_up for k in keywords):
                setup_trades.append(t)

    setup_note = None
    if setup_trades:
        sw = sum(1 for t in setup_trades if t["net_pnl_usd"] > 0)
        s_avg_r = round(sum(t["realized_net_r"] for t in setup_trades) / len(setup_trades), 2)
        setup_note = f"📚 ביצועי העבר שלך בסטאפ דומה ({keywords[0]}): {sw}/{len(setup_trades)} הצלחות, תוחלת נטו {s_avg_r:+.2f}R."

    # 3. Auto-distilled Personal Rules from past mistakes/strengths
    personal_rules: List[str] = []
    early_exits = sum(1 for t in trades if "מוקדם מדי" in str(t.get("diagnosis_tag", "")))
    stop_breaks = sum(1 for t in trades if "חריגה מסטופ" in str(t.get("diagnosis_tag", "")))
    if early_exits > 0:
        personal_rules.append("✂️ חוק נלמד מהיומן שלך: בעבר חתכת מנצחות מוקדם מדי — המתן ליעד TP1/TP2 לפני מימוש מלא.")
    if stop_breaks > 0:
        personal_rules.append("🚨 חוק ברזל מהיומן שלך: זוהתה חריגת סטופ בעבר — הכנס פקודת Stop Loss אוטומטית בברוקר מיד עם הקנייה.")
    if active_shield > 0:
        personal_rules.append(f"🛡️ יתרון מס פעיל בתיק: יש לך מגן מס זמין של ${active_shield:,.0f} (פטור ממס על הרווחים הבאים עד סכום זה).")
    if not personal_rules and trades:
        personal_rules.append(f"🏆 משמעת ביצוע תקינה ביומן ({summary.get('win_rate_pct', 0)}% הצלחה, תוחלת {summary.get('expectancy_net_r', 0):+.2f}R) — המשך לפעול לפי הפרוטוקול.")

    return {
        "has_history": len(trades) > 0,
        "total_logged_trades": len(trades),
        "ticker_history_note": ticker_note,
        "setup_history_note": setup_note,
        "active_tax_shield_usd": active_shield,
        "personal_rules": personal_rules,
        "memory_alert_level": alert_level,
    }


# ==========================================
# AGENT #7: RED TEAM / DEVIL'S ADVOCATE (הצוות האדום)
# ==========================================
def agent_red_team(
    symbol: str,
    data: Dict[str, Any],
    tech: Dict[str, Any],
    agent_reports: List[Dict[str, Any]],
    master: Dict[str, Any],
    market_cues: Dict[str, Any],
    monte_carlo: Optional[Dict[str, Any]] = None,
    backtest: Optional[Dict[str, Any]] = None,
    open_positions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Adversarial Red Team agent tasked strictly with attacking the Bull thesis and finding failure modes."""
    info = data.get("info") or {}
    p = float(tech.get("price") or 0.0)
    s150 = float(tech.get("sma_150") or 0.0)
    dist150 = float(tech.get("dist_from_sma_150_pct") or 0.0)
    rvol = float(tech.get("rvol") or 1.0)
    base_depth = float((master.get("pattern") or {}).get("depth_pct") or tech.get("swing_20") or 15.0)
    risk_pct = float(master.get("risk_pct") or 5.0)
    tp2_pct = float(master.get("tp2_gain_pct") or 12.0)

    risk_flags: List[Dict[str, Any]] = []
    pre_mortem: List[str] = []
    sb = master.get("score_breakdown") or {}

    # 1. Macro & Market Top Risk Attack
    top_det = market_cues.get("market_top_detector") or {}
    top_risk = int(top_det.get("risk_score") or 25)
    vix = float(market_cues.get("vix") or 16.0)
    if top_risk >= 65 or vix >= 23.0:
        risk_flags.append({
            "severity": "HIGH",
            "already_priced": float(sb.get("market_regime_mod") or 0.0) < 0.0,
            "title": f"סיכון פסגת שוק גבוה ({top_risk}/100 | VIX {vix})",
            "detail": "75% מהמניות נגררות אחרי השוק בירידות. פתיחת לונג מלא בתוך גל הפצה מוסדי מסתיימת לרוב בשבירת סטופ.",
        })
        pre_mortem.append("ירידה רוחבית ב-S&P 500/QQQ תשבור את הפריצה ותפעיל סטופ-לוס למרות שהחברה טובה.")

    # 2. Earnings Binary Gap-Down Trap
    earnings_days = data.get("earnings_days")
    if earnings_days is not None and 0 <= earnings_days <= 14:
        risk_flags.append({
            "severity": "HIGH",
            "title": f"מלכודת דוחות כספיים בעוד {earnings_days} ימים",
            "detail": "גאפ שלילי בדוחות מדלג מעל פקודת ה-Stop Loss ועלול לייצר הפסד של 10%–20% בלילה אחד.",
        })
        pre_mortem.append(f"דוח כספי קרוב (עוד {earnings_days} ימים) יוצר סיכון גאפ נגדי שעוקף את הסטופ.")

    # 3. Technical / Structural Flaws Attack
    if p < s150:
        risk_flags.append({
            "severity": "HIGH",
            "title": "שבירה מתחת לעוגן SMA 150",
            "detail": "קניית מניה מתחת ל-SMA 150 היא תפיסת סכין נופלת ומנוגדת לשיטת מיכוש ומינרוויני.",
        })
    elif dist150 >= 22.0:
        risk_flags.append({
            "severity": "HIGH",
            "title": f"מתיחת יתר מסוכנת (+{dist150:.1f}% מעל SMA 150)",
            "detail": "המניה רחוקה מדי מהעוגן המוסדי; כל מימוש טבעי חזרה לממוצע ינער אותך בסטופ.",
        })
        pre_mortem.append("מימוש רווחים טבעי ממצב מתוח יחזיר את המניה לכיוון ממוצע 50/150 ויפגע בסטופ.")

    if base_depth > 32.0:
        risk_flags.append({
            "severity": "MEDIUM",
            "already_priced": float(sb.get("base_geometry_mod") or 0.0) < 0.0,
            "title": f"בסיס רחב ורופף (עומק {base_depth:.1f}%)",
            "detail": "תבניות עמוקות מעל 32% סובלות מהיצע מוכרים תקועים מעל הראש ונכשלות סטטיסטית לעיתים קרובות.",
        })

    if rvol < 1.15 and not tech.get("is_vdu", False):
        risk_flags.append({
            "severity": "MEDIUM",
            "title": f"חוסר השתתפות מוסדית כרגע (RVOL {rvol:.2f}x)",
            "detail": "לפי בולקובסקי, פריצה במחזורים דלילים ללא כסף גדול נכשלת ב-68% מהמקרים.",
        })
        pre_mortem.append("פריצת שווא (Fakeout) במחזור נמוך שתחזור מיד אל תוך הדשדוש.")

    # 4. Forensic / Valuation Red Flags from Fundamental Agent (per-line check to prevent false cross-line matches!)
    fund_lines = list((agent_reports[0].get("key_findings") or []) if agent_reports else [])
    if any("Beneish" in ln and ("🚨" in ln or "❌" in ln) for ln in fund_lines):
        risk_flags.append({
            "severity": "MEDIUM",
            "title": "דגל פורנזי בדוחות (Beneish Accruals / DSRI)",
            "detail": "נרשם פער בין קצב גידול החייבים/רווח חשבונאי לבין תזרים המזומנים מפעילות.",
        })
    if any("Altman" in ln and ("🚨" in ln or "❌" in ln) for ln in fund_lines):
        risk_flags.append({
            "severity": "HIGH",
            "title": "אזהרת חוב/אשראי (Altman Z-Score < 1.81)",
            "detail": "מבנה המאזן מציג מינוף/סיכון אשראי מוגבר.",
        })
    fwd_pe = info.get("forwardPE")
    if fwd_pe and float(fwd_pe) > 75.0:
        risk_flags.append({
            "severity": "MEDIUM",
            "title": f"תמחור פרמיה קיצוני (Forward P/E = {float(fwd_pe):.0f}x)",
            "detail": "במכפילים גבוהים מאוד, אפילו האטה קלה בצמיחה גוררת קריסה חדה במכפיל.",
        })

    # 5. Statistical Evidence Attack (Monte Carlo & Backtest)
    if monte_carlo and monte_carlo.get("executed"):
        mc_dec = float(monte_carlo.get("win_rate_decisive") or 50.0)
        mc_exp = float(monte_carlo.get("expectancy_r") or 0.0)
        mc_be = float(monte_carlo.get("breakeven_win_rate") or 38.0)
        if mc_exp < -0.08 and mc_dec < mc_be:
            risk_flags.append({
                "severity": "HIGH",
                "already_priced": float(sb.get("monte_carlo_mod") or 0.0) < 0.0,
                "title": f"תוחלת מונטה קרלו שלילית ({mc_dec:.1f}% מול רף איזון {mc_be:.1f}% | {mc_exp:+.2f}R)",
                "detail": "בסימולציית 2,500 תרחישים תוך-יומיים, רעש המחיר נוטה להפעיל את הסטופ לפני היעד בתוחלת שלילית.",
            })
            pre_mortem.append("תנודתיות תוך-יומית גבוהה (Shakeout) תפגע בסטופ לפני שהמניה תפרוץ ליעד.")

    if backtest and backtest.get("executed") and backtest.get("total_trades", 0) >= 3:
        bt_wr = float(backtest.get("win_rate_pct") or 50.0)
        if bt_wr < 45.0:
            risk_flags.append({
                "severity": "MEDIUM",
                "already_priced": float(sb.get("backtest_mod") or 0.0) < 0.0,
                "title": f"היסטוריית פריצות חלשה ב-Backtest ({bt_wr:.0f}%)",
                "detail": f"מתוך {backtest.get('total_trades')} פריצות בשנתיים האחרונות, רוב הפריצות ב-{symbol} נכשלו.",
            })

    # 6. Portfolio Heat & Sector Correlation Attack
    positions = open_positions if open_positions is not None else load_open_positions()
    sector_check = check_candidate_correlation(symbol, positions, info)
    if sector_check["is_crowded"]:
        risk_flags.append({
            "severity": "HIGH",
            "title": f"קורלציה סקטוריאלית כבדה ({sector_check['sector']})",
            "detail": sector_check["warning"],
        })
        pre_mortem.append(f"ירידה בסקטור '{sector_check['sector']}' תפגע בכל הפוזיציות המקבילות שלך במקביל.")

    # 7. Israeli $8 Fee + 25% Tax Asymmetry Check
    if tp2_pct < 12.0 or (risk_pct > 6.5 and tp2_pct < 18.0):
        risk_flags.append({
            "severity": "MEDIUM",
            "title": f"א-סימטריה גבולית לאחר $8 עמלה ו-25% מס (יעד +{tp2_pct}% מול סיכון -{risk_pct:.1f}%)",
            "detail": "אחרי תשלום $16+ עמלות ו-25% מס במקור, הרווח הנקי בכיס עלול להיות קטן מדי ביחס לסיכון.",
        })

    high_cnt = sum(1 for f in risk_flags if f["severity"] == "HIGH")
    med_cnt = sum(1 for f in risk_flags if f["severity"] == "MEDIUM")

    # Prevent double-penalizing risks already deducted in master score_breakdown
    unpriced_high = sum(1 for f in risk_flags if f["severity"] == "HIGH" and not f.get("already_priced"))
    unpriced_med = sum(1 for f in risk_flags if f["severity"] == "MEDIUM" and not f.get("already_priced"))

    # Resilience score against Red Team attack (10 = spotless, drops with each risk flag)
    resilience_score = int(max(min(10 - (high_cnt * 1.8) - (med_cnt * 0.7), 10), 1))
    veto_triggered = unpriced_high >= 2 or (unpriced_high >= 1 and unpriced_med >= 3)
    veto_penalty = -0.6 if veto_triggered else (-0.3 if (unpriced_high >= 1 and unpriced_med >= 2) else 0.0)

    if not pre_mortem:
        pre_mortem = [
            f"שבירה וסגירה יומית מתחת לסטופ (${master.get('stop_loss', 0):.2f}) או מתחת לעוגן SMA 150 (${s150:.2f}).",
            "חוסר התקדמות של +2.5% תוך 5–7 ימי מסחר (הפעלת Time-Stop לשחרור הון).",
        ]

    if veto_triggered:
        rec = "BEARISH (RED TEAM VETO)"
        summary = f"🚨 הצוות האדום הטיל אזהרת וטו ({high_cnt} דגלים אדומים חמורים) — נדרש צמצום חשיפה או המתנה!"
    elif high_cnt >= 1 or med_cnt >= 2:
        rec = "NEUTRAL (CAUTION FLAGS)"
        summary = f"⚠️ נמצאו {high_cnt} סיכונים מהותיים ו-{med_cnt} סיכונים משניים — כניסה מבוקרת בלבד עם סטופ קשיח."
    else:
        rec = "BULLISH (PASSED RED TEAM)"
        summary = "🛡️ המניה עמדה במתקפת הצוות האדום ללא דגלי סיכון קריטיים."

    findings = [
        f"{'🚨' if f['severity'] == 'HIGH' else '⚠️'} [{f['severity']}] {f['title']}: {f['detail']}"
        for f in risk_flags
    ]
    if not findings:
        findings = ["✅ הצוות האדום לא זיהה כשלים פורנזיים, מלכודת דוחות או סיכון קורלציה קריטיים."]

    return {
        "agent": "סוכן #7 — הצוות האדום (Red Team / פרקליט השטן)",
        "score": f"{resilience_score}/10 (עמידות לסיכון)",
        "raw_score": resilience_score,
        "recommendation": rec,
        "key_findings": findings,
        "summary": summary,
        "risk_flags": risk_flags,
        "high_risk_count": high_cnt,
        "medium_risk_count": med_cnt,
        "veto_triggered": veto_triggered,
        "veto_penalty": veto_penalty,
        "pre_mortem_scenarios": pre_mortem[:3],
        "sector_check": sector_check,
    }


# ==========================================
# INVESTMENT COMMITTEE PROTOCOL (ועדת השקעות)
# ==========================================
def build_investment_committee_memo(
    symbol: str,
    agent_reports: List[Dict[str, Any]],
    red_team_report: Dict[str, Any],
    master: Dict[str, Any],
    memory_recall: Dict[str, Any],
    market_cues: Dict[str, Any],
) -> Dict[str, Any]:
    """Synthesizes Bull Case vs. Red Team Bear Case -> Pre-Mortem -> CIO Verdict."""
    bull_points: List[str] = []
    for ag in agent_reports:
        if "הצוות האדום" in str(ag.get("agent", "")):
            continue
        for finding in (ag.get("key_findings") or []):
            if any(finding.startswith(ic) for ic in ("✅", "🔥", "🎯", "🛡️", "🚀")):
                bull_points.append(finding)
                break
        if len(bull_points) >= 4:
            break
    if not bull_points:
        bull_points = ["לא נמצאו יתרונות שווריים חזקים בסריקת 6 הסוכנים."]

    bear_points = [
        f"{'🚨' if f['severity'] == 'HIGH' else '⚠️'} {f['title']} — {f['detail']}"
        for f in (red_team_report.get("risk_flags") or [])[:4]
    ]
    if not bear_points:
        bear_points = ["✅ לא נמצאו דגלי סיכון חמורים במתקפת הצוות האדום."]

    score_val = float(str(master.get("composite_score", "5.0")).split("/")[0])
    action_str = str(master.get("action") or "")
    veto = bool(red_team_report.get("veto_triggered"))
    top_risk = int((market_cues.get("market_top_detector") or {}).get("risk_score") or 25)

    if "AVOID" in action_str or score_val < 5.5:
        cio_verdict = "🔴 נדחה בוועדת ההשקעות (REJECT)"
        cio_color = "red"
        cio_rationale = "יחס הסיכוי/סיכון או מצב המגמה אינם מצדיקים סיכון הון ועמלות."
    elif veto or (top_risk >= 65 and score_val < 7.8):
        cio_verdict = "🟡 אושר חלקית / המתן לאור ירוק (HALF-SIZE / WAIT)"
        cio_color = "amber"
        cio_rationale = (
            f"הצוות האדום / משטר השוק (סיכון פסגה {top_risk}/100) מזהירים מסיכון גבוה. "
            f"אם תבחר להיכנס — בצע רק בפריצת Pivot מאושרת ובחצי חשיפה."
        )
    elif "EXECUTE" in action_str and score_val >= 7.0:
        cio_verdict = "🟢 אושר לביצוע בוועדת ההשקעות (CIO APPROVED — CO-PILOT)"
        cio_color = "green"
        cio_rationale = (
            f"קונצנזוס סוכנים חזק ({master.get('agent_consensus')}), עמידות תקינה מול הצוות האדום "
            f"ויעד TP2 של +{master.get('tp2_gain_pct', 0)}% שמצדיק עמלת $8 ו-25% מס. החלטה סופית שלך."
        )
    else:
        cio_verdict = "🟡 בהמתנה במעקב ועדת השקעות (WATCHLIST)"
        cio_color = "amber"
        cio_rationale = "המניה איכותית אך עדיין חסר טריגר פריצה סופי או אימות מחזור — שמור במעקב."

    return {
        "symbol": symbol.upper(),
        "bull_case": bull_points,
        "bear_case": bear_points,
        "pre_mortem": red_team_report.get("pre_mortem_scenarios", []),
        "cio_verdict": cio_verdict,
        "cio_color": cio_color,
        "cio_rationale": cio_rationale,
        "veto_triggered": veto,
        "red_team_score": red_team_report.get("raw_score", 7),
        "sector_check": red_team_report.get("sector_check", {}),
        "memory_recall": memory_recall,
    }
