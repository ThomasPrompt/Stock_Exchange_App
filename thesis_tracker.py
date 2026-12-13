"""
Trade Thesis & Lifecycle Journal Tracker
=========================================
Always-locked persistent memory & lifecycle evaluation for trading setups.

Core Architecture:
  1. Thesis levels (baseline_pivot, baseline_stop, TP1/TP2/TP3) are ALWAYS LOCKED
     from initial detection for EVERY stock — whether or not the user placed a broker order.
     This prevents moving goalposts and lets the user measure whether the model's calls work!
  2. Live market metrics (current_price, composite_score, RS, RVOL, Monte Carlo, etc.)
     continue updating every session.
  3. Levels ONLY reset to fresh live analysis when the user explicitly clicks
     '🔄 ניתוח מאפס' (reset=True) or manually edits them via '✏️ ערוך שערים'.
  4. The 'הוראה הועברה בברוקר' toggle (order_placed) separates:
     - order_placed = True  -> MY REAL BROKER POSITION (Active Trade, Stop-Hit, Move-Stop alerts)
     - order_placed = False -> TRACKED THESIS (Pending, Entry Window, Running/Missed, Failed)
"""

import os
import json
import threading
from datetime import datetime
from typing import Dict, Any, Optional

from app_paths import atomic_write_json, ensure_user_data_file

JOURNAL_FILE = ensure_user_data_file(
    "thesis_journal.json",
    bundled_rel_parts=("dashboard", "thesis_journal.json"),
    default_data={},
)
JOURNAL_LOCK = threading.RLock()


def load_journal() -> Dict[str, Any]:
    with JOURNAL_LOCK:
        if os.path.exists(JOURNAL_FILE):
            try:
                with open(JOURNAL_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
            except Exception:
                pass
        return {}


def save_journal(journal: Dict[str, Any]):
    with JOURNAL_LOCK:
        atomic_write_json(JOURNAL_FILE, journal)


def safe_float(val, default=0.0) -> float:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    val_str = str(val).split("/")[0].replace("$", "").replace("%", "").strip()
    try:
        return float(val_str)
    except Exception:
        return default


def _compute_stop_update_recommendation(
    curr_price: float,
    base_pivot: float,
    base_stop: float,
    active_stop: float,
    base_tp1: float,
    base_tp2: float,
    tp1_hit: bool,
    tp2_hit: bool,
    ema_10: float,
    ema_20: float,
) -> Optional[Dict[str, Any]]:
    """
    Evaluates whether an active broker trade requires moving the stop loss upward
    (Breakeven at TP1/+1R, TP2 lock, or structural EMA-10/20 trailing stop).
    """
    if curr_price <= active_stop or base_pivot <= 0:
        return None

    initial_risk = max(base_pivot - base_stop, base_pivot * 0.02)
    pnl_pct = ((curr_price - base_pivot) / base_pivot) * 100.0
    max_safe_stop = round(curr_price * 0.975, 2)

    if tp2_hit:
        ema_trail = round(ema_10 * 0.992, 2) if (ema_10 > 0 and curr_price > ema_10 * 1.015) else 0.0
        candidate = round(min(max(base_tp1, ema_trail), max_safe_stop), 2)
        if candidate > active_stop * 1.005 and candidate < curr_price:
            return {
                "required": True,
                "current_stop": round(active_stop, 2),
                "recommended_stop": candidate,
                "reason": f"יעד TP2 (${base_tp2:.2f}) הושג! העלה סטופ נגרר ל-${candidate:.2f} לנעילת רווח עיקרי.",
                "short_label": f"העלה סטופ ל-${candidate:.2f} (TP2 הושג)",
                "urgency": "high",
            }

    if tp1_hit:
        ema_trail = round(ema_10 * 0.992, 2) if (ema_10 > base_pivot and curr_price > ema_10 * 1.02) else 0.0
        candidate = round(min(max(base_pivot, ema_trail), max_safe_stop), 2)
        if candidate > active_stop * 1.005 and candidate < curr_price:
            return {
                "required": True,
                "current_stop": round(active_stop, 2),
                "recommended_stop": candidate,
                "reason": f"יעד TP1 (${base_tp1:.2f}) הושג! ממש 1/3 והעלה סטופ ל-${candidate:.2f} (Breakeven / ללא סיכון).",
                "short_label": f"העלה סטופ ל-${candidate:.2f} (TP1 / Breakeven)",
                "urgency": "high",
            }

    if curr_price >= (base_pivot + initial_risk) and active_stop < base_pivot * 0.998:
        candidate = round(min(base_pivot, curr_price * 0.965), 2)
        if candidate > active_stop * 1.01 and candidate < curr_price:
            return {
                "required": True,
                "current_stop": round(active_stop, 2),
                "recommended_stop": candidate,
                "reason": f"הטרייד ברווח של +{pnl_pct:.1f}% (מעל 1R) — מומלץ להעלות סטופ לנקודת הכניסה (${candidate:.2f}) לאיפוס סיכון.",
                "short_label": f"העלה סטופ ל-${candidate:.2f} (Breakeven +1R)",
                "urgency": "medium",
            }

    if pnl_pct >= 4.0 and ema_10 > 0 and curr_price > ema_10 * 1.02:
        trail_ref = ema_10 if (ema_20 <= 0 or ema_10 >= ema_20) else ema_20
        candidate = round(min(trail_ref * 0.99, curr_price * 0.97), 2)
        if candidate > active_stop * 1.02 and candidate < curr_price:
            return {
                "required": True,
                "current_stop": round(active_stop, 2),
                "recommended_stop": candidate,
                "reason": f"ממוצע EMA-10 עלה ל-${ema_10:.2f} והטרייד ברווח +{pnl_pct:.1f}% — הידק סטופ נגרר ל-${candidate:.2f}.",
                "short_label": f"הידק סטופ ל-${candidate:.2f} (EMA-10 נגרר)",
                "urgency": "medium",
            }

    return None


def get_or_create_thesis(ticker: str, current_analysis: Dict[str, Any], reset: bool = False) -> Dict[str, Any]:
    """
    Evaluates current stock state against its ALWAYS-LOCKED persistent baseline thesis.
    Levels only reset when reset=True ('🔄 ניתוח מאפס') or edited manually.
    Thread-safe via JOURNAL_LOCK.
    """
    with JOURNAL_LOCK:
        return _get_or_create_thesis_locked(ticker, current_analysis, reset=reset)


def _get_or_create_thesis_locked(ticker: str, current_analysis: Dict[str, Any], reset: bool = False) -> Dict[str, Any]:
    ticker = ticker.upper()
    journal = load_journal()
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M")
    today_str = now.strftime("%Y-%m-%d")

    curr_price = safe_float(current_analysis.get("current_price", 0))
    master = current_analysis.get("master_decision", {})
    curr_score = safe_float(master.get("composite_score", 0))
    plan = current_analysis.get("operational_plan", {})
    tech = current_analysis.get("technical_summary", {})
    agents = current_analysis.get("agent_reports", {})
    today_high = safe_float(tech.get("today_high"), curr_price)
    today_low = safe_float(tech.get("today_low"), curr_price)
    ema_10 = safe_float(tech.get("ema_10"), 0.0)
    ema_20 = safe_float(tech.get("ema_20"), 0.0)
    rvol_curr = safe_float(tech.get("rvol"), 1.0)
    eff_rvol = max(rvol_curr, safe_float(tech.get("recent_breakout_rvol"), rvol_curr))

    # Extract fresh live levels (used ONLY on first detection or explicit reset='ניתוח מאפס')
    pat_res = safe_float((master.get("pattern") or {}).get("resistance"), 0.0)
    curr_pivot = pat_res if pat_res > 0 else safe_float(master.get("entry_price") or plan.get("entry_trigger"), curr_price)
    curr_stop = safe_float(master.get("stop_loss") or plan.get("stop_loss"), curr_price * 0.95)
    curr_tp1 = safe_float(master.get("take_profit_1") or plan.get("target_1_conservative"), curr_price * 1.06)
    curr_tp2 = safe_float(master.get("take_profit_2") or plan.get("target_2_measured"), curr_price * 1.15)
    curr_tp3 = safe_float(
        master.get("take_profit_3") or plan.get("target_3_runner"),
        curr_pivot + max(curr_pivot - curr_stop, curr_pivot * 0.02) * 4.0,
    )
    curr_pattern = (master.get("pattern") or {}).get("name") or tech.get("pattern_name", "בסיס מומנטום")
    curr_base_support = safe_float(
        (master.get("pattern") or {}).get("tight_support") or (master.get("pattern") or {}).get("support"),
        curr_stop,
    )
    is_active_bo = bool((master.get("pattern") or {}).get("is_active_breakout", False))

    if ticker not in journal or reset:
        # Fresh baseline locked from this moment forward until user clicks '🔄 ניתוח מאפס'
        init_triggered = bool(is_active_bo and curr_price >= curr_pivot)
        baseline = {
            "symbol": ticker,
            "created_date": today_str,
            "created_time": now_str,
            "created_timestamp": int(now.timestamp()),
            "order_placed": False,
            "order_placed_date": None,
            "baseline_price": round(curr_price, 2),
            "baseline_score": round(curr_score, 1),
            "baseline_pattern": curr_pattern,
            "baseline_pivot": round(curr_pivot, 2),
            "baseline_stop": round(curr_stop, 2),
            "active_stop": round(curr_stop, 2),
            "baseline_support": round(curr_base_support, 2),
            "triggered_once": init_triggered,
            "stop_hit": False,
            "stop_hit_date": None,
            "stop_hit_price": None,
            "tp1_hit": False,
            "tp2_hit": False,
            "baseline_tp1": round(curr_tp1, 2),
            "baseline_tp2": round(curr_tp2, 2),
            "baseline_tp3": round(curr_tp3, 2),
            "baseline_action": master.get("action", "המתנה"),
            "last_score": round(curr_score, 1),
            "agent_scores_at_start": {
                rep.get("agent_name", f"agent_{i}"): rep.get("score", "N/A")
                for i, rep in enumerate(agents) if isinstance(rep, dict)
            } if isinstance(agents, list) else {},
            "history_checkpoints": [
                {
                    "date": today_str,
                    "price": round(curr_price, 2),
                    "score": round(curr_score, 1),
                    "status": "פתיחת תזה (נעול)" if not reset else "ניתוח מאפס (נעול מחדש)",
                    "note": f"ננעלה תזה חדשה ({curr_pattern}) במחיר ${curr_price:.2f}. טריגר פריצה: ${curr_pivot:.2f}, סטופ: ${curr_stop:.2f}, יעדים: TP1 ${curr_tp1:.2f}, TP2 ${curr_tp2:.2f}.",
                }
            ],
        }
        journal[ticker] = baseline
        save_journal(journal)

    # ALWAYS evaluate against the locked baseline (never silently overwrite pivot/stop/TPs!)
    b = journal[ticker]
    order_placed = bool(b.get("order_placed", False))
    dirty = False

    base_price = float(b["baseline_price"])
    base_pivot = float(b["baseline_pivot"])
    base_stop = float(b["baseline_stop"])
    active_stop = float(b.get("active_stop") or base_stop)
    base_support = float(b.get("baseline_support") or min(base_stop, base_price * 0.94))
    base_tp1 = float(b["baseline_tp1"])
    base_tp2 = float(b["baseline_tp2"])
    base_tp3 = float(b.get("baseline_tp3") or round(base_pivot + max(base_pivot - base_stop, base_pivot * 0.02) * 4.0, 2))
    base_score = float(b["baseline_score"])
    ref_date = (b.get("order_placed_date") if order_placed else None) or b.get("created_date", today_str)

    try:
        created_dt = datetime.strptime(b["created_date"], "%Y-%m-%d")
        days_active = max((now - created_dt).days, 0)
    except Exception:
        days_active = 0

    price_change_pct = round(((curr_price - base_price) / base_price) * 100, 2) if base_price > 0 else 0.0
    pnl_from_pivot = round(((curr_price - base_pivot) / base_pivot) * 100, 2) if base_pivot > 0 else 0.0
    score_delta = round(curr_score - base_score, 1)

    if score_delta > 0.3:
        score_trend = f"התחזקות מובהקת (+{score_delta} נק')"
        score_trend_color = "green"
    elif score_delta < -0.5:
        score_trend = f"היחלשות ניכרת ({score_delta} נק')"
        score_trend_color = "red"
    else:
        score_trend = "יציב / ללא שינוי מהותי"
        score_trend_color = "blue"

    if round(curr_score, 1) != round(safe_float(b.get("last_score"), base_score), 1):
        b["last_score"] = round(curr_score, 1)
        dirty = True

    # Trigger detection (shared for BOTH modes so you always see whether the locked thesis triggered!)
    triggered_once = bool(b.get("triggered_once", False))
    hit_trigger_now = (curr_price >= base_pivot) or (today_str > ref_date and today_high >= base_pivot)
    if hit_trigger_now and not triggered_once:
        triggered_once = True
        b["triggered_once"] = True
        dirty = True

    tp1_hit = bool(b.get("tp1_hit", False))
    tp2_hit = bool(b.get("tp2_hit", False))
    stop_hit = bool(b.get("stop_hit", False))
    stop_hit_price = b.get("stop_hit_price")
    stop_update_needed = None
    near_stop_warning = False

    if triggered_once:
        stop_touched_now = (curr_price <= active_stop) or (
            today_str > ref_date and today_low > 0 and today_low <= active_stop
        )
        if stop_touched_now and not stop_hit:
            stop_hit = True
            stop_hit_price = round(min(curr_price, today_low) if (today_str > ref_date and today_low > 0) else curr_price, 2)
            b["stop_hit"] = True
            b["stop_hit_date"] = today_str
            b["stop_hit_price"] = stop_hit_price
            dirty = True
        elif stop_hit and curr_price <= active_stop:
            stop_hit_price = round(min(curr_price, safe_float(stop_hit_price, curr_price)), 2)

        if not stop_hit:
            if (curr_price >= base_tp1 or (today_str > ref_date and today_high >= base_tp1)) and not tp1_hit:
                tp1_hit = True
                b["tp1_hit"] = True
                dirty = True
            if (curr_price >= base_tp2 or (today_str > ref_date and today_high >= base_tp2)) and not tp2_hit:
                tp2_hit = True
                b["tp2_hit"] = True
                dirty = True

            if order_placed:
                stop_update_needed = _compute_stop_update_recommendation(
                    curr_price=curr_price,
                    base_pivot=base_pivot,
                    base_stop=base_stop,
                    active_stop=active_stop,
                    base_tp1=base_tp1,
                    base_tp2=base_tp2,
                    tp1_hit=tp1_hit,
                    tp2_hit=tp2_hit,
                    ema_10=ema_10,
                    ema_20=ema_20,
                )
                if active_stop > 0 and curr_price > active_stop:
                    dist_to_stop_pct = ((curr_price - active_stop) / active_stop) * 100.0
                    near_stop_warning = dist_to_stop_pct <= 2.5

    dist_ema10_pct = ((curr_price - ema_10) / ema_10 * 100.0) if ema_10 > 0 else 0.0
    dist_sma150_pct = safe_float(tech.get("dist_from_sma_150_pct"), 0.0)

    # =========================================================================
    # MODE B: USER PLACED BROKER ORDER (order_placed == True)
    # =========================================================================
    if order_placed:
        if triggered_once and stop_hit:
            lifecycle_code = "STOPPED_OUT"
            hit_disp = stop_hit_price if stop_hit_price is not None else curr_price
            status_hebrew = f"🚨 הסטופ שלך נפרץ! (${active_stop:.2f}) — ודא יציאה"
            status_color = "red"
            thesis_intact = False
            summary_note = (
                f"התראה קריטית: הטרייד הפעיל נגע/שבר את הסטופ הפעיל (${active_stop:.2f}, נגיעה ב-${hit_disp:.2f}). "
                f"ודא שהפקודה נסגרה ב-TradingView, כבה את המתג ולחץ '🔄 ניתוח מאפס' כשתרצה לבדוק תזה חדשה."
            )
        elif (not triggered_once) and curr_price < min(base_support * 0.985, base_price * 0.92):
            lifecycle_code = "BASE_BROKEN"
            status_hebrew = "⚠️ רצפת הבסיס נשברה לפני פריצה — שקול ביטול הוראה"
            status_color = "red"
            thesis_intact = False
            summary_note = (
                f"המניה שברה את תמיכת הבסיס (${base_support:.2f}) לפני שחצתה את ה-Buy Stop שלך (${base_pivot:.2f}). "
                f"שקול לבטל את ההוראה הממתינה ב-TradingView, לכבות מתג וללחוץ '🔄 ניתוח מאפס'."
            )
        elif triggered_once and tp2_hit:
            lifecycle_code = "TP2_HIT"
            status_hebrew = f"🏆 טרייד פעיל שלי — יעד TP2 הושג ({pnl_from_pivot:+.1f}%)"
            status_color = "green"
            thesis_intact = True
            summary_note = (
                f"הטרייד הפעיל שלך חצה את TP2 (${base_tp2:.2f})! סטופ פעיל: ${active_stop:.2f}. "
                + (f"נדרש להעלות סטופ ל-${stop_update_needed['recommended_stop']:.2f}!" if stop_update_needed else "הסטופ מעודכן ומוגן.")
            )
        elif triggered_once and tp1_hit:
            lifecycle_code = "TP1_HIT"
            status_hebrew = f"🎯 טרייד פעיל שלי — TP1 הושג ({pnl_from_pivot:+.1f}%)"
            status_color = "green"
            thesis_intact = True
            summary_note = (
                f"הטרייד הפעיל שלך חצה את TP1 (${base_tp1:.2f})! סטופ פעיל: ${active_stop:.2f}. "
                + (f"חובה להעלות סטופ ל-${stop_update_needed['recommended_stop']:.2f} (Breakeven)!" if stop_update_needed else "הסטופ כבר הועלה להגנה.")
            )
        elif triggered_once:
            lifecycle_code = "TRIGGERED"
            sign_str = "+" if pnl_from_pivot >= 0 else ""
            if stop_update_needed:
                status_hebrew = f"🛡️ טרייד פעיל שלי ({sign_str}{pnl_from_pivot}%) — הזז סטופ ל-${stop_update_needed['recommended_stop']:.2f}"
                status_color = "amber"
            elif near_stop_warning:
                status_hebrew = f"⚠️ טרייד פעיל שלי ({sign_str}{pnl_from_pivot}%) — קרוב לסטופ ${active_stop:.2f}!"
                status_color = "amber"
            else:
                status_hebrew = f"🚀 בטרייד פעיל שלי ({sign_str}{pnl_from_pivot}% מכניסה ${base_pivot:.2f})"
                status_color = "green" if pnl_from_pivot >= -1.0 else "amber"
            thesis_intact = True
            summary_note = (
                f"הוראת הברוקר שלך (${base_pivot:.2f}) הופעלה והפוזיציה פעילה! "
                f"שער נוכחי ${curr_price:.2f} ({sign_str}{pnl_from_pivot}% מהכניסה) | סטופ פעיל: ${active_stop:.2f} | יעד TP1: ${base_tp1:.2f}."
            )
            if stop_update_needed:
                summary_note += f" {stop_update_needed['reason']}"
        else:
            dist_to_pivot = round(((base_pivot - curr_price) / curr_price) * 100, 2) if curr_price > 0 else 0.0
            lifecycle_code = "ORDER_PENDING"
            status_hebrew = f"📌 הוראה ממתינה בברוקר @ ${base_pivot:.2f} (מרחק {dist_to_pivot}%)"
            status_color = "amber"
            thesis_intact = True
            summary_note = (
                f"הוראת Buy Stop שלך נעולה ב-${base_pivot:.2f} (מרחק {dist_to_pivot}%). "
                f"סטופ הגנה: ${active_stop:.2f} | יעד TP1: ${base_tp1:.2f}. בחציית ${base_pivot:.2f} הסטטוס יעבור לטרייד פעיל."
            )

    # =========================================================================
    # MODE A: TRACKED THESIS ONLY — NO BROKER ORDER (order_placed == False)
    # Anchor stays 100% LOCKED so you can track if the thesis works or fails,
    # until you explicitly click '🔄 ניתוח מאפס'!
    # =========================================================================
    else:
        if triggered_once and stop_hit:
            lifecycle_code = "THESIS_STOPPED_OUT"
            hit_disp = stop_hit_price if stop_hit_price is not None else curr_price
            status_hebrew = f"❌ התזה נכשלה (ירדה מתחת לסטופ ${base_stop:.2f}) — לחץ 'ניתוח מאפס'"
            status_color = "red"
            thesis_intact = False
            summary_note = (
                f"התזה המקורית (טריגר ${base_pivot:.2f}) נכשלה וירדה מתחת לסטופ הנעול (${base_stop:.2f}, נגיעה ב-${hit_disp:.2f}). "
                f"לא נכנסת לפוזיציה ולכן לא נגרם הפסד. לחץ על '🔄 ניתוח מאפס' כדי לפתוח ניתוח חדש ונקי למניה."
            )
        elif (not triggered_once) and curr_price < min(base_support * 0.985, base_price * 0.92):
            lifecycle_code = "THESIS_BASE_BROKEN"
            status_hebrew = f"❌ רצפת התזה נשברה לפני פריצה (${base_support:.2f}) — לחץ 'ניתוח מאפס'"
            status_color = "red"
            thesis_intact = False
            summary_note = (
                f"המניה שברה את תמיכת הבסיס המקורית (${base_support:.2f}) לפני שהגיעה לטריגר (${base_pivot:.2f}). "
                f"לחץ על '🔄 ניתוח מאפס' כשתרצה לבדוק אם נבנה בסיס חדש."
            )
        elif triggered_once:
            # Thesis crossed the locked trigger while user did NOT place an order!
            is_extended_past_window = bool(
                curr_price > base_pivot * 1.04
                or tp1_hit
                or tp2_hit
                or dist_ema10_pct >= 8.0
                or dist_sma150_pct >= 35.0
            )
            if is_extended_past_window:
                lifecycle_code = "THESIS_RUNNING_MISSED"
                tp_tag = " · TP2 הושג 🏆" if tp2_hit else (" · TP1 הושג 🎯" if tp1_hit else "")
                status_hebrew = f"📈 התזה רצה ({pnl_from_pivot:+.1f}% מ-${base_pivot:.2f}{tp_tag}) — לא בפוזיציה"
                status_color = "purple"
                thesis_intact = True
                summary_note = (
                    f"התזה המקורית עובדת מצוין! המניה פרצה את הטריגר הנעול (${base_pivot:.2f}) וכבר נסחרת ב-${curr_price:.2f} ({pnl_from_pivot:+.1f}%{tp_tag}). "
                    f"מכיוון שהמתג כבוי אינך בפוזיציה — וכעת היא כבר מחוץ לחלון הכניסה הראשוני (לא לרדוף). "
                    f"תוכל להמשיך לעקוב אחר התקדמות התזה, או ללחוץ '🔄 ניתוח מאפס' לבדיקת נקודת כניסה חדשה בפולבק."
                )
            elif curr_price >= base_pivot and curr_score >= 4.8 and eff_rvol >= 1.15:
                lifecycle_code = "ENTRY_RECOMMENDED"
                status_hebrew = f"🎯 פרצה טריגר ${base_pivot:.2f} ({pnl_from_pivot:+.1f}%) — בחלון כניסה (לא בפוזיציה)"
                status_color = "blue"
                thesis_intact = True
                summary_note = (
                    f"המניה חצתה את הטריגר הנעול (${base_pivot:.2f}) ונמצאת עדיין בתוך חלון הכניסה המותר (${curr_price:.2f}, {pnl_from_pivot:+.1f}%, ציון {curr_score:.1f}/10). "
                    f"סטופ התזה: ${base_stop:.2f} | יעד TP1: ${base_tp1:.2f}. אם העברת הוראה ב-TradingView — הפעל את המתג."
                )
            else:
                lifecycle_code = "THESIS_RETESTING"
                status_hebrew = f"🔄 פרצה בעבר (${base_pivot:.2f}) וכעת בבדיקה חוזרת (${curr_price:.2f}, מעל סטופ ${base_stop:.2f})"
                status_color = "amber"
                thesis_intact = True
                summary_note = (
                    f"התזה חצתה בעבר את הטריגר (${base_pivot:.2f}) וכעת נסחרת ב-${curr_price:.2f} (עדיין מעל הסטופ הנעול ${base_stop:.2f}, ציון {curr_score:.1f}/10). "
                    f"עקוב האם תתאושש מעל ${base_pivot:.2f} או לחץ '🔄 ניתוח מאפס' אם ברצונך להגדיר בסיס חדש."
                )
        else:
            dist_to_pivot = round(((base_pivot - curr_price) / curr_price) * 100, 2) if (curr_price > 0 and base_pivot > curr_price) else 0.0
            lifecycle_code = "WATCHLIST_PENDING"
            weak_tag = f" ⚠️ ציון נחלש ({curr_score:.1f})" if curr_score < 4.8 else ""
            status_hebrew = f"👀 ממתינה לפריצת ${base_pivot:.2f} (מרחק {dist_to_pivot}%{weak_tag})"
            status_color = "red" if curr_score < 4.8 else "amber"
            thesis_intact = curr_score >= 4.8
            summary_note = (
                f"התזה נעולה על טריגר ${base_pivot:.2f} וסטופ ${base_stop:.2f} (מרחק {dist_to_pivot}% לפריצה, ציון חי: {curr_score:.1f}/10). "
                f"השערים לא יזוזו מעצמם — אם תרצה להתחיל ניתוח חדש מאפס לחץ על '🔄 ניתוח מאפס'."
            )

    # Log daily checkpoint if not logged today
    checkpoints = b.get("history_checkpoints", [])
    if checkpoints and checkpoints[-1].get("date") != today_str:
        checkpoints.append({
            "date": today_str,
            "price": round(curr_price, 2),
            "score": round(curr_score, 1),
            "status": lifecycle_code,
            "note": summary_note,
        })
        b["history_checkpoints"] = checkpoints[-10:]
        dirty = True

    if dirty:
        save_journal(journal)

    return {
        "symbol": ticker,
        "is_tracked": True,
        "order_placed": order_placed,
        "anchor_levels": True,
        "created_date": b["created_date"],
        "days_active": days_active,
        "baseline_price": base_price,
        "current_price": curr_price,
        "price_change_pct": price_change_pct,
        "pnl_from_pivot": pnl_from_pivot,
        "baseline_pattern": b["baseline_pattern"],
        "baseline_pivot": base_pivot,
        "baseline_stop": base_stop,
        "active_stop": active_stop,
        "baseline_tp1": base_tp1,
        "baseline_tp2": base_tp2,
        "baseline_tp3": base_tp3,
        "baseline_score": base_score,
        "current_score": curr_score,
        "score_delta": score_delta,
        "score_trend": score_trend,
        "score_trend_color": score_trend_color,
        "lifecycle_code": lifecycle_code,
        "status_hebrew": status_hebrew,
        "status_color": status_color,
        "thesis_intact": thesis_intact,
        "triggered_once": triggered_once,
        "tp1_hit": tp1_hit,
        "tp2_hit": tp2_hit,
        "stop_hit": stop_hit,
        "stop_hit_price": stop_hit_price,
        "near_stop_warning": near_stop_warning,
        "stop_update_needed": stop_update_needed,
        "summary_note": summary_note,
        "checkpoints": b.get("history_checkpoints", []),
    }


def set_order_placed(ticker: str, order_placed: bool, current_analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Toggles whether the user placed a real broker order while keeping the locked thesis levels intact."""
    with JOURNAL_LOCK:
        ticker = ticker.upper()
        _get_or_create_thesis_locked(ticker, current_analysis, reset=False)
        journal = load_journal()
        b = journal[ticker]
        today_str = datetime.now().strftime("%Y-%m-%d")
        curr_p = safe_float(current_analysis.get("current_price"), 0.0)

        b["order_placed"] = bool(order_placed)
        if order_placed:
            b["order_placed_date"] = today_str
            piv = float(b["baseline_pivot"])
            stp = float(b.get("active_stop") or b["baseline_stop"])
            b["active_stop"] = round(stp, 2)
            # Only treat as already triggered if price is currently >= locked pivot or was already triggered
            if curr_p >= piv:
                b["triggered_once"] = True
            b["stop_hit"] = bool(b.get("triggered_once") and curr_p <= stp)
            b["stop_hit_date"] = today_str if b["stop_hit"] else None
            b["stop_hit_price"] = round(curr_p, 2) if b["stop_hit"] else None
        else:
            b["order_placed_date"] = None
            # Keep the locked thesis baseline intact! Do NOT wipe baseline_pivot/stop.

        save_journal(journal)
        return _get_or_create_thesis_locked(ticker, current_analysis, reset=False)


def confirm_stop_update(ticker: str, new_stop: float, current_analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Confirms the user moved their active Stop Loss to new_stop in the broker."""
    with JOURNAL_LOCK:
        ticker = ticker.upper()
        _get_or_create_thesis_locked(ticker, current_analysis, reset=False)
        journal = load_journal()
        b = journal[ticker]
        today_str = datetime.now().strftime("%Y-%m-%d")
        curr_p = safe_float(current_analysis.get("current_price"), 0.0)

        old_stop = float(b.get("active_stop") or b.get("baseline_stop", 0))
        b["active_stop"] = round(float(new_stop), 2)
        b["stop_hit"] = bool(curr_p > 0 and curr_p <= new_stop)
        if not b["stop_hit"]:
            b["stop_hit_date"] = None
            b["stop_hit_price"] = None

        cps = b.get("history_checkpoints", [])
        cps.append({
            "date": today_str,
            "price": round(curr_p, 2),
            "score": round(safe_float(current_analysis.get("master_decision", {}).get("composite_score"), 0), 1),
            "status": "STOP_MOVED",
            "note": f"סטופ הגנה עודכן בברוקר מ-${old_stop:.2f} ל-${new_stop:.2f}.",
        })
        b["history_checkpoints"] = cps[-10:]
        save_journal(journal)
        return _get_or_create_thesis_locked(ticker, current_analysis, reset=False)


def update_thesis_levels(ticker: str, pivot: float, stop: float, current_analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Manually locks user-specified entry trigger and stop loss into the persistent thesis journal."""
    with JOURNAL_LOCK:
        ticker = ticker.upper()
        _get_or_create_thesis_locked(ticker, current_analysis, reset=False)
        journal = load_journal()
        b = journal[ticker]
        curr_p = safe_float(current_analysis.get("current_price"), pivot)
        risk_dist = max(pivot - stop, pivot * 0.02)
        b["baseline_pivot"] = round(pivot, 2)
        b["baseline_stop"] = round(stop, 2)
        b["active_stop"] = round(stop, 2)
        b["baseline_tp1"] = round(pivot + risk_dist * 1.8, 2)
        b["baseline_tp2"] = round(max(pivot + risk_dist * 3.0, pivot * 1.15), 2)
        b["baseline_tp3"] = round(pivot + risk_dist * 4.5, 2)
        b["order_placed"] = True
        b["order_placed_date"] = b.get("order_placed_date") or datetime.now().strftime("%Y-%m-%d")
        b["triggered_once"] = bool(curr_p >= pivot)
        b["stop_hit"] = bool(b["triggered_once"] and curr_p <= stop)
        b["tp1_hit"] = bool(b["triggered_once"] and curr_p >= b["baseline_tp1"])
        b["tp2_hit"] = bool(b["triggered_once"] and curr_p >= b["baseline_tp2"])
        save_journal(journal)
        return _get_or_create_thesis_locked(ticker, current_analysis, reset=False)
