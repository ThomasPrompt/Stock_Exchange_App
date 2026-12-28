#!/usr/bin/env python3
"""
Dashboard Backend Server with Multi-Threading, Concurrency, Caching & Persistent Watchlist
"""

import os
import sys
import json
import socket
import threading
import urllib.parse
import webbrowser
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

PARENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

from app_paths import (
    APP_NAME,
    APP_SLUG,
    APP_VERSION,
    atomic_write_json,
    configure_runtime_environment,
    ensure_user_data_file,
    get_dashboard_static_dir,
    get_docs_dir,
    get_logger,
    get_user_data_dir,
    get_user_log_dir,
    read_json_safe,
)

configure_runtime_environment()

DOCS_DIR = get_docs_dir()
STATIC_DIR = get_dashboard_static_dir()
WATCHLIST_FILE = ensure_user_data_file(
    "watchlist.json",
    bundled_rel_parts=("dashboard", "watchlist.json"),
    default_data=["NVDA", "MSFT", "AAPL", "META", "PLTR", "CRWD", "LLY", "RBLX", "SNOW", "AMZN"],
)
WATCHLIST_LOCK = threading.Lock()

from multi_agent_analyzer import analyze_ticker, calculate_position_sizing
from scanner import run_focused_scan, fetch_focused_news, get_live_market_cues
from thesis_tracker import (
    get_or_create_thesis,
    update_thesis_levels,
    set_order_placed,
    confirm_stop_update,
    load_journal,
    save_journal,
)
from capital_and_cashflow import (
    recommend_capital_allocation,
    load_cashflow_data,
    save_cashflow_data,
    analyze_personal_cashflow,
)
from trade_postmortem import (
    load_closed_trades,
    add_closed_trade,
    delete_closed_trade,
    analyze_trade_postmortems,
)
from hedge_fund_engine import (
    load_open_positions,
    add_open_position,
    remove_open_position,
    analyze_portfolio_heat,
)

# In-memory analysis cache (TTL: 10 minutes)
ANALYSIS_CACHE = {}
CACHE_TTL_SECONDS = 600

# No hardcoded refill: watchlist is strictly user-managed via watchlist.json
def get_saved_watchlist():
    data = read_json_safe(WATCHLIST_FILE, list)
    return data if isinstance(data, list) else []

def save_watchlist(tickers):
    atomic_write_json(WATCHLIST_FILE, tickers)

def get_cached_analysis(ticker: str, force: bool = False, min_profit: float = 10.0):
    ticker = ticker.upper()
    now = datetime.now().timestamp()
    cache_key = f"{ticker}_{min_profit}"
    if not force and cache_key in ANALYSIS_CACHE:
        entry = ANALYSIS_CACHE[cache_key]
        if (now - entry["timestamp"]) < CACHE_TTL_SECONDS:
            return entry["data"]

    result = analyze_ticker(ticker, min_profit_threshold=min_profit)
    try:
        th = get_or_create_thesis(ticker, result)
        result["thesis_tracking"] = th
        
        m = result["master_decision"]
        lc_code = th.get("lifecycle_code", "") if th else ""
        curr_p = float(result.get("current_price") or m.get("entry_price") or 0.0)

        # ALWAYS anchor execution levels to the locked thesis baseline (both order_placed=True and False)
        # so goalposts never move behind the user's back. Only '🔄 ניתוח מאפס' (reset) unlocks a fresh baseline!
        if th and th.get("is_tracked"):
            base_p = float(th["baseline_pivot"])
            base_s = float(th.get("active_stop") or th["baseline_stop"])
            base_tp1 = float(th["baseline_tp1"])
            base_tp2 = float(th["baseline_tp2"])
            base_tp3 = float(th.get("baseline_tp3") or round(base_p + max(base_p - base_s, base_p * 0.02) * 4.0, 2))
            pnl_from_pivot = round(((curr_p - base_p) / base_p) * 100.0, 1) if base_p > 0 else 0.0
            is_ordered = bool(th.get("order_placed", False))

            m["entry_price"] = base_p
            m["stop_loss"] = base_s
            m["take_profit_1"] = base_tp1
            m["take_profit_2"] = base_tp2
            m["take_profit_3"] = base_tp3
            m["risk_pct"] = round(((base_p - base_s) / base_p) * 100, 2) if base_p > 0 else 5.0
            m["tp1_gain_pct"] = round(((base_tp1 - base_p) / base_p) * 100, 1) if base_p > 0 else 6.0
            m["tp2_gain_pct"] = round(((base_tp2 - base_p) / base_p) * 100, 1) if base_p > 0 else 12.0
            if "pattern" in m and isinstance(m["pattern"], dict):
                m["pattern"]["resistance"] = base_p

            # Recalculate position sizing against the locked baseline pivot & active stop
            result["position_sizing"] = calculate_position_sizing(
                entry_price=base_p,
                stop_loss=base_s,
                tp1=base_tp1,
                tp2=base_tp2,
                account_size=40000.0,
                max_risk_pct=1.75,
                commission=8.0,
                tax_rate_pct=25.0,
            )

            # Anchor chart lines to the locked baseline / active stop
            if "chart_data" in result and "levels" in result["chart_data"]:
                result["chart_data"]["levels"] = {
                    "entry": base_p,
                    "stop": base_s,
                    "tp1": base_tp1,
                    "tp2": base_tp2,
                    "tp3": base_tp3,
                }

            if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                st = m["timeframe_outlooks"]["short_term"]
                st["trigger"] = f"${base_p:.2f}"
                st["stop_loss"] = f"${base_s:.2f}"
                st["target"] = f"${base_tp1:.2f} (יעד 1 מקורי)"

            stop_upd = th.get("stop_update_needed")
            near_stop = bool(th.get("near_stop_warning", False))

            # --- MODE B: USER PLACED BROKER ORDER (MY REAL POSITION) ---
            if is_ordered:
                if lc_code == "STOPPED_OUT":
                    hit_p = float(th.get("stop_hit_price") or curr_p)
                    m["action"] = f"🚨 הסטופ שלך נפרץ (${base_s:.2f}) — ודא יציאה! (STOP HIT)"
                    m["status_color"] = "🔴"
                    if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                        m["timeframe_outlooks"]["short_term"]["status"] = f"🚨 הסטופ נפרץ (${base_s:.2f})"
                        m["timeframe_outlooks"]["short_term"]["badge_color"] = "red"
                    m["action_alert"] = {
                        "active": True,
                        "type": "ACTIVE_STOP_HIT",
                        "severity": "danger",
                        "icon": "🚨",
                        "badge": f"התראת סטופ! הטרייד הפעיל נגע בסטופ (${base_s:.2f})",
                        "headline": f"המחיר נגע ב-${hit_p:.2f} מתחת לסטופ הפעיל שלך (${base_s:.2f}) — ודא שהפוזיציה נסגרה!",
                        "short_directive": f"הסטופ ב-${base_s:.2f} הופעל — ודא סגירת עסקה ב-TradingView וכבה את המתג",
                        "reason": f"פוזיציה מסומנת כפעילה (כניסה ${base_p:.2f}) ירדה ונגעה בשער הסטופ הפעיל (${base_s:.2f}).",
                        "action_command": f"בדוק מיד ב-TradingView שפקודת ה-Stop Loss ב-${base_s:.2f} בוצעה. לאחר היציאה כבה את המתג ולחץ '🔄 ניתוח מאפס'.",
                        "rules_reference": "כלל ברזל של מינרוויני וקולמאגי: אף פעם לא ממצעים למטה ולא מבטלים סטופ שנפרץ.",
                    }
                elif lc_code in ("TRIGGERED", "TP1_HIT", "TP2_HIT"):
                    if stop_upd and stop_upd.get("required"):
                        rec_s = float(stop_upd["recommended_stop"])
                        m["action"] = f"🛡️ בטרייד פעיל שלי ({pnl_from_pivot:+.1f}%) — הזז סטופ ל-${rec_s:.2f}! (MOVE STOP)"
                        m["status_color"] = "🟢"
                        if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                            m["timeframe_outlooks"]["short_term"]["status"] = f"🛡️ הזז סטופ ל-${rec_s:.2f}"
                            m["timeframe_outlooks"]["short_term"]["badge_color"] = "amber"
                        m["action_alert"] = {
                            "active": True,
                            "type": "MOVE_STOP_REQUIRED",
                            "severity": "warning",
                            "icon": "🛡️",
                            "badge": f"נדרש להזיז סטופ! ${base_s:.2f} ⬅️ ${rec_s:.2f}",
                            "headline": stop_upd["reason"],
                            "short_directive": f"עדכן סטופ בברוקר מ-${base_s:.2f} ל-${rec_s:.2f} ולחץ 'אישרתי'",
                            "reason": stop_upd["reason"],
                            "action_command": f"גרור את קו ה-SL ב-TradingView ל-${rec_s:.2f} ולאחר מכן לחץ על כפתור '✅ עדכנתי סטופ ל-${rec_s:.2f}' כדי לנעול את ההגנה החדשה.",
                            "rules_reference": "ניהול פוזיציה פעילה: לאחר TP1/+1R מעלים סטופ ל-Breakeven, ובהמשך מריצים סטופ נגרר לפי EMA-10/20.",
                            "recommended_stop": rec_s,
                        }
                    elif near_stop:
                        dist_s = round(((curr_p - base_s) / base_s) * 100.0, 1) if base_s > 0 else 0.0
                        m["action"] = f"⚠️ בטרייד פעיל שלי ({pnl_from_pivot:+.1f}%) — קרוב לסטופ ${base_s:.2f}!"
                        m["status_color"] = "🟡"
                        m["action_alert"] = {
                            "active": True,
                            "type": "ACTIVE_NEAR_STOP",
                            "severity": "warning",
                            "icon": "⚠️",
                            "badge": f"שים לב: טרייד פעיל במרחק {dist_s}% מהסטופ (${base_s:.2f})",
                            "headline": f"המחיר הנוכחי (${curr_p:.2f}) מתקרב לסטופ ההגנה שלך (${base_s:.2f})",
                            "short_directive": f"ודא שהסטופ הקשיח ב-${base_s:.2f} פעיל בברוקר ואל תוריד אותו",
                            "reason": f"הטרייד הפעיל נסוג ונמצא כעת רק {dist_s}% מעל שער הסטופ.",
                            "action_command": f"השאר את פקודת ה-Stop Loss ב-${base_s:.2f} פעילה. אם תיפרץ — יוצאים ללא היסוס.",
                            "rules_reference": "הגנה על הון היא העדיפות הראשונה בכל טרייד פעיל.",
                        }
                    else:
                        if lc_code == "TP2_HIT":
                            m["action"] = f"🏆 בטרייד פעיל שלי — TP2 (${base_tp2:.2f}) הושג! ({pnl_from_pivot:+.1f}%)"
                        elif lc_code == "TP1_HIT":
                            m["action"] = f"🎯 בטרייד פעיל שלי — TP1 (${base_tp1:.2f}) הושג! ({pnl_from_pivot:+.1f}%)"
                        else:
                            m["action"] = f"🚀 בטרייד פעיל שלי מ-${base_p:.2f} ({pnl_from_pivot:+.1f}%) — יעד TP1 ${base_tp1:.2f}"
                        m["status_color"] = "🟢"
                        if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                            m["timeframe_outlooks"]["short_term"]["status"] = f"בטרייד פעיל שלי מ-${base_p:.2f} ({pnl_from_pivot:+.1f}%)"
                            m["timeframe_outlooks"]["short_term"]["badge_color"] = "green"
                        m["action_alert"] = {
                            "active": True,
                            "type": "ACTIVE_TRADE_RUNNING",
                            "severity": "success",
                            "icon": "🚀",
                            "badge": f"טרייד פעיל שלי! כניסה נעולה ${base_p:.2f} ({pnl_from_pivot:+.1f}%)",
                            "headline": f"המניה נסחרת ב-${curr_p:.2f} ({pnl_from_pivot:+.1f}% משער הכניסה ${base_p:.2f})",
                            "short_directive": f"החזק פוזיציה | סטופ פעיל: ${base_s:.2f} | יעד הבא TP1: ${base_tp1:.2f}",
                            "reason": f"הוראת הברוקר שלך ב-${base_p:.2f} הופעלה והפוזיציה מנוהלת כטרייד פעיל.",
                            "action_command": f"שמור סטופ פעיל ב-${base_s:.2f}. המערכת תתריע מיד אם הסטופ ייפגע או כשיידרש להעלות סטופ.",
                            "rules_reference": "זיכרון העסקה שומר על שער הכניסה, הסטופ הפעיל והיעדים שלך ללא הזזה אוטומטית.",
                        }
                elif lc_code == "BASE_BROKEN":
                    m["action"] = f"⚠️ הוראה ממתינה בסיכון — הבסיס נשבר! (CANCEL ORDER?)"
                    m["status_color"] = "🔴"
                    m["action_alert"] = {
                        "active": True,
                        "type": "PENDING_ORDER_BASE_BROKEN",
                        "severity": "danger",
                        "icon": "⚠️",
                        "badge": f"הוראה ממתינה (${base_p:.2f}) — תמיכת הבסיס נשברה!",
                        "headline": f"המחיר (${curr_p:.2f}) שבר את רצפת הבסיס לפני שהטריגר הופעל",
                        "short_directive": f"שקול לבטל את ה-Buy Stop ב-${base_p:.2f} ב-TradingView וללחוץ 'ניתוח מאפס'",
                        "reason": "המבנה הטכני נשבר לפני הפריצה, ולכן לא נגרם הפסד — אך התבנית המקורית נחלשה.",
                        "action_command": f"בדוק את הגרף ושקול לבטל את ההוראה הממתינה ב-${base_p:.2f}.",
                        "rules_reference": "הוראת Buy Stop הגנה עליך מכניסה למניה נופלת.",
                    }
                elif lc_code == "ORDER_PENDING":
                    dist_p = round(((base_p - curr_p) / curr_p) * 100.0, 1) if curr_p > 0 else 0.0
                    m["action"] = f"📌 הוראה ממתינה בברוקר — Buy Stop ${base_p:.2f} (מרחק {dist_p}%)"
                    m["status_color"] = "🟡"
                    m["action_alert"] = {
                        "active": True,
                        "type": "ORDER_PENDING_BROKER",
                        "severity": "info",
                        "icon": "📌",
                        "badge": f"הוראה ממתינה בברוקר @ ${base_p:.2f} (מרחק {dist_p}%)",
                        "headline": f"הוראת Buy Stop נעולה ב-${base_p:.2f} | סטופ ${base_s:.2f} | יעד TP1 ${base_tp1:.2f}",
                        "short_directive": f"ממתין לפריצת ${base_p:.2f} — יעבור אוטומטית ל'טרייד פעיל' בביצוע",
                        "reason": "סימנת שהעברת הוראה בברוקר; השערים נעולים עד לפריצה או ביטול.",
                        "action_command": f"אין צורך בפעולה כרגע. ברגע שהמחיר יחצה ${base_p:.2f} המערכת תעקוב אחרי הסטופ והיעדים.",
                        "rules_reference": "כניסה ממושמעת אך ורק בפריצת Pivot מאושרת.",
                    }

            # --- MODE A: TRACKED THESIS ONLY (NOT IN POSITION — LOCKED ANCHOR UNTIL '🔄 ניתוח מאפס') ---
            else:
                if lc_code == "THESIS_RUNNING_MISSED":
                    tp_tag = " · TP2 הושג 🏆" if th.get("tp2_hit") else (" · TP1 הושג 🎯" if th.get("tp1_hit") else "")
                    m["action"] = f"📈 התזה רצה מ-${base_p:.2f} ({pnl_from_pivot:+.1f}%{tp_tag}) — לא בפוזיציה"
                    m["status_color"] = "🟣"
                    if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                        m["timeframe_outlooks"]["short_term"]["status"] = f"📈 התזה רצה ({pnl_from_pivot:+.1f}%) — לא בפוזיציה"
                        m["timeframe_outlooks"]["short_term"]["badge_color"] = "purple"
                    m["action_alert"] = {
                        "active": True,
                        "type": "THESIS_RUNNING_MISSED",
                        "severity": "purple",
                        "icon": "📈",
                        "badge": f"התזה בתוקף ורצה! {pnl_from_pivot:+.1f}% מ-${base_p:.2f}{tp_tag} (לא נכנסת)",
                        "headline": f"המניה פרצה את הטריגר המקורי (${base_p:.2f}) וכעת ב-${curr_p:.2f} — מעקב ביצועים ללא פוזיציה פתוחה",
                        "short_directive": f"התזה הצליחה (לא לרדוף מעל הטריגר) | לניתוח בסיס חדש לחץ '🔄 ניתוח מאפס'",
                        "reason": f"התזה שננעלה ב-${base_p:.2f} פרצה ומתקדמת לכיוון היעדים (TP1 ${base_tp1:.2f}, TP2 ${base_tp2:.2f}), אך מתג 'העברתי הוראה' כבוי.",
                        "action_command": f"שמור מעקב לראות איך התזה ממשיכה, או לחץ '🔄 ניתוח מאפס' כשתרצה לבדוק אם נבנה בסיס כניסה חדש.",
                        "rules_reference": "זיכרון תזה קבוע מאפשר לבחון את אמינות המודל בלי להזיז עמודי שער, ובלי לרדוף אחרי מניה שכבר ברחה.",
                    }
                elif lc_code == "ENTRY_RECOMMENDED":
                    m["action"] = f"🎯 פרצה טריגר ${base_p:.2f} ({pnl_from_pivot:+.1f}%) — בחלון כניסה (לא בפוזיציה)"
                    m["status_color"] = "🔵"
                    if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                        m["timeframe_outlooks"]["short_term"]["status"] = f"🎯 בחלון כניסה (טריגר ${base_p:.2f})"
                        m["timeframe_outlooks"]["short_term"]["badge_color"] = "blue"
                    m["action_alert"] = {
                        "active": True,
                        "type": "ENTRY_RECOMMENDED",
                        "severity": "info",
                        "icon": "🎯",
                        "badge": f"פרצה טריגר ${base_p:.2f} ({pnl_from_pivot:+.1f}%) — בחלון כניסה (ללא הוראה)",
                        "headline": f"פריצה חיה במחיר ${curr_p:.2f} בתוך חלון הכניסה (עד +4% מהטריגר הנעול) — טרם הועברה הוראה",
                        "short_directive": f"כניסה אפשרית סביב ${curr_p:.2f} | סטופ ${base_s:.2f} | אם קנית — הפעל את המתג",
                        "reason": f"המניה חצתה את הטריגר הנעול (${base_p:.2f}) עם תזה חיובית (ציון חי: {m.get('composite_score')}).",
                        "action_command": f"אם החלטת להיכנס ב-TradingView (סטופ ${base_s:.2f}, TP1 ${base_tp1:.2f}) — הפעל את מתג 'העברתי הוראה' כדי להעביר לטרייד פעיל שלך.",
                        "rules_reference": "כניסה ממושמעת אך ורק בתוך +4% מה-Pivot הנעול.",
                    }
                elif lc_code in ("THESIS_STOPPED_OUT", "THESIS_BASE_BROKEN"):
                    hit_p = float(th.get("stop_hit_price") or curr_p)
                    m["action"] = f"❌ התזה נכשלה (${base_s:.2f}) — לחץ 'ניתוח מאפס' לבדיקה חדשה"
                    m["status_color"] = "🔴"
                    if "timeframe_outlooks" in m and "short_term" in m["timeframe_outlooks"]:
                        m["timeframe_outlooks"]["short_term"]["status"] = "❌ התזה נכשלה — נדרש ניתוח מאפס"
                        m["timeframe_outlooks"]["short_term"]["badge_color"] = "red"
                    m["action_alert"] = {
                        "active": True,
                        "type": "THESIS_FAILED_RESET",
                        "severity": "danger",
                        "icon": "❌",
                        "badge": f"התזה המקורית נכשלה (סטופ ${base_s:.2f} / שפל ${hit_p:.2f}) — לא היית בפוזיציה",
                        "headline": f"המניה ירדה מתחת לעוגן ההגנה (${base_s:.2f}) — נחסך הפסד!",
                        "short_directive": "לחץ על '🔄 ניתוח מאפס' כדי להתחיל בדיקה חדשה על הגרף העדכני",
                        "reason": f"התזה שננעלה ב-${base_p:.2f} נשברה (מחיר נוכחי ${curr_p:.2f}). השערים נשמרו לתיעוד עד לאיפוס ידני.",
                        "action_command": "לחץ על כפתור '🔄 ניתוח מאפס' כדי לפתוח דף חלק עם רמות עדכניות להיום.",
                        "rules_reference": "תיעוד שקוף של תזות שנכשלו בלי להעלים ראיות — מאפסים רק בהחלטה מודעת.",
                    }
                elif lc_code == "THESIS_RETESTING":
                    m["action"] = f"🔄 פרצה בעבר (${base_p:.2f}) וכעת בבדיקה חוזרת (מעל סטופ ${base_s:.2f})"
                    m["status_color"] = "🟡"
                    m["action_alert"] = {
                        "active": True,
                        "type": "THESIS_RETEST",
                        "severity": "warning",
                        "icon": "🔄",
                        "badge": f"בדיקה חוזרת לטריגר ${base_p:.2f} (מחיר ${curr_p:.2f}, סטופ ${base_s:.2f})",
                        "headline": f"המניה פרצה בעבר את ${base_p:.2f} ונסוגה חזרה מעל הסטופ הנעול (${base_s:.2f})",
                        "short_directive": f"עקוב אחר התאוששות מעל ${base_p:.2f} או לחץ '🔄 ניתוח מאפס' לבסיס חדש",
                        "reason": f"התזה עדיין לא שברה את הסטופ (${base_s:.2f}), אך טרם חזרה לפריצה נקייה (ציון חי: {m.get('composite_score')}).",
                        "action_command": f"המתן לחזרה חזקה מעל ${base_p:.2f} במחזור, או אפס את התזה אם המבנה השתנה.",
                        "rules_reference": "בדיקה חוזרת (Retest) של ה-Pivot תקינה כל עוד הסטופ הנעול מחזיק.",
                    }
                else:
                    # WATCHLIST_PENDING — strictly below locked pivot
                    dist_p = round(((base_p - curr_p) / curr_p) * 100.0, 1) if (curr_p > 0 and base_p > curr_p) else 0.0
                    curr_sc = float(th.get("current_score", 0))
                    if curr_sc < 4.8:
                        m["action"] = f"⚠️ ממתינה ל-${base_p:.2f} אך הציון נחלש ({m.get('composite_score')}) — בדוק/אפס"
                        m["status_color"] = "🔴"
                    else:
                        m["action"] = f"👀 ממתינה לפריצת ${base_p:.2f} (טריגר נעול · מרחק {dist_p}%)"
                        m["status_color"] = "🟡"
    except Exception as e:
        print(f"Thesis tracking error for {ticker}: {e}")

    ANALYSIS_CACHE[cache_key] = {
        "timestamp": now,
        "data": result
    }
    return result

def fetch_card_for_ticker(sym: str, force: bool = False, min_profit: float = 10.0):
    try:
        res = get_cached_analysis(sym, force=force, min_profit=min_profit)
        master = res["master_decision"]
        tech = res["technical_summary"]
        return {
            "symbol": sym,
            "price": tech["price"],
            "score": master["composite_score"],
            "score_breakdown": master.get("score_breakdown"),
            "consensus": master["agent_consensus"],
            "action": master["action"],
            "status_color": master["status_color"],
            "rvol": tech["rvol"],
            "dist_sma_150": tech["dist_from_sma_150_pct"],
            "dist_52w_high": tech["pct_below_52w_high"],
            "entry_price": master["entry_price"],
            "stop_loss": master["stop_loss"],
            "risk_pct": master["risk_pct"],
            "take_profit_1": master["take_profit_1"],
            "take_profit_2": master.get("take_profit_2"),
            "tp1_gain_pct": master.get("tp1_gain_pct", 0.0),
            "tp2_gain_pct": master.get("tp2_gain_pct", 0.0),
            "is_profit_adequate": master.get("is_profit_adequate", True),
            "profit_note": master.get("profit_note"),
            "mc_arbiter_feedback": master.get("mc_arbiter_feedback"),
            "thesis_tracking": res.get("thesis_tracking"),
            "action_alert": master.get("action_alert"),
            "monte_carlo": res.get("monte_carlo"),
            "backtest": res.get("backtest"),
            "rs_rating": tech.get("rs_rating", 50),
            "adr_pct": tech.get("adr_pct", 2.5),
            "is_vdu": tech.get("is_vdu", False),
            "position_sizing": res.get("position_sizing"),
            "congress_intel": res.get("congress_intel"),
            "earnings_info": res.get("earnings_info"),
            "timestamp": res["timestamp"]
        }
    except Exception as ex:
        print(f"Error fetching card for {sym}: {ex}")
        return {
            "symbol": sym,
            "error": str(ex)
        }

class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC_DIR, **kwargs)

    def end_headers(self):
        # Prevent stale JS/CSS caching across desktop app upgrades in persistent WebView2 storage
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format, *args):
        """Route HTTP server logs safely to rotating file logger (safe when sys.stderr is None)."""
        try:
            get_logger().info("%s - %s", self.address_string(), format % args)
        except Exception:
            pass

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query)

        if path == "/api/health":
            self.send_json_response(
                200,
                {
                    "status": "ok",
                    "app": APP_NAME,
                    "slug": APP_SLUG,
                    "version": APP_VERSION,
                    "data_dir": get_user_data_dir(),
                    "log_dir": get_user_log_dir(),
                },
            )
            return

        if path.startswith("/api/portfolio-ytd/"):
            from portfolio_ytd_api import handle_portfolio_ytd_get
            handle_portfolio_ytd_get(self, path, query)
            return

        if path == "/api/analyze":
            ticker = query.get("ticker", ["NVDA"])[0].upper()
            force = query.get("refresh", ["false"])[0].lower() == "true"
            min_profit = float(query.get("min_profit", [10.0])[0])
            try:
                result = get_cached_analysis(ticker, force=force, min_profit=min_profit)
                self.send_json_response(200, result)
            except Exception as e:
                self.send_json_response(500, {"error": str(e), "ticker": ticker})

        elif path == "/api/watchlist":
            watchlist = get_saved_watchlist()
            self.send_json_response(200, {"watchlist": watchlist})

        elif path == "/api/watchlist/cards":
            force = query.get("refresh", ["false"])[0].lower() == "true"
            min_profit = float(query.get("min_profit", [10.0])[0])
            with WATCHLIST_LOCK:
                watchlist = get_saved_watchlist()
            if not watchlist:
                self.send_json_response(200, {"cards": []})
                return

            # Fetch all cards concurrently using ThreadPoolExecutor
            workers = min(max(len(watchlist), 1), 8)
            with ThreadPoolExecutor(max_workers=workers) as executor:
                cards = list(executor.map(lambda s: fetch_card_for_ticker(s, force=force, min_profit=min_profit), watchlist))

            self.send_json_response(200, {"cards": cards})

        elif path == "/api/budget/calculate":
            try:
                entry = float(query.get("entry", [100.0])[0])
                stop = float(query.get("stop", [95.0])[0])
                tp1 = float(query.get("tp1", [110.0])[0])
                tp2 = float(query.get("tp2", [120.0])[0])
                account = float(query.get("account", [10000.0])[0])
                risk_pct = float(query.get("risk_pct", [1.0])[0])
                commission = float(query.get("commission", [8.0])[0])
                tax = float(query.get("tax", [25.0])[0])
                from multi_agent_analyzer import calculate_position_sizing
                res = calculate_position_sizing(entry, stop, tp1, tp2, account, risk_pct, commission=commission, tax_rate_pct=tax)
                self.send_json_response(200, res)
            except Exception as e:
                self.send_json_response(400, {"error": str(e)})

        elif path == "/api/allocator/recommend":
            try:
                cash = float(query.get("cash", [3000.0])[0])
                commission = float(query.get("commission", [8.0])[0])
                tax = float(query.get("tax", [25.0])[0])
                min_profit = float(query.get("min_profit", [10.0])[0])
                max_pos_raw = query.get("max_positions", [""])[0]
                max_positions = int(max_pos_raw) if max_pos_raw.strip().isdigit() else None

                watchlist = get_saved_watchlist()
                cues = get_live_market_cues()

                scanner_picks = []
                try:
                    scan_all = run_focused_scan(force=False)
                    scanner_picks = [
                        c["symbol"] for c in scan_all
                        if c.get("symbol") and c["symbol"] not in watchlist and c.get("raw_score", 0) >= 6.0
                    ][:6]
                except Exception as scan_err:
                    print(f"Allocator scanner fallback: {scan_err}")

                all_tickers = watchlist + scanner_picks
                workers = min(max(len(all_tickers), 1), 8)
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    raw_cards = list(executor.map(lambda s: fetch_card_for_ticker(s, force=False, min_profit=min_profit), all_tickers))

                candidates = []
                wl_set = set(watchlist)
                for card in raw_cards:
                    if card and not card.get("error"):
                        c = dict(card)
                        c["source"] = "לוח מעקב" if c["symbol"] in wl_set else "סורק שוק / טום לי"
                        candidates.append(c)

                plan = recommend_capital_allocation(
                    available_cash=cash,
                    candidates=candidates,
                    market_cues=cues,
                    commission=commission,
                    tax_rate_pct=tax,
                    min_net_profit_pct=min_profit,
                    max_positions_override=max_positions,
                    open_positions=load_open_positions(),
                )
                self.send_json_response(200, plan)
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/portfolio/heat":
            try:
                account = float(query.get("account", [10000.0])[0])
                comm = float(query.get("commission", [8.0])[0])
                positions = load_open_positions()
                report = analyze_portfolio_heat(positions, account_size=account, commission=comm)
                self.send_json_response(200, report)
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/cashflow":
            try:
                cf_data = load_cashflow_data()
                analysis = analyze_personal_cashflow(cf_data)
                self.send_json_response(200, {"data": cf_data, "analysis": analysis})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/trades/postmortem":
            try:
                comm = float(query.get("commission", [8.0])[0])
                tax = float(query.get("tax", [25.0])[0])
                trades = load_closed_trades()
                report = analyze_trade_postmortems(trades, commission_per_order=comm, tax_rate_pct=tax)
                self.send_json_response(200, report)
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/frameworks":
            frameworks = {}
            if os.path.exists(DOCS_DIR):
                for fname in sorted(os.listdir(DOCS_DIR)):
                    if fname.endswith(".md") or fname.endswith(".txt"):
                        fpath = os.path.join(DOCS_DIR, fname)
                        try:
                            with open(fpath, "r", encoding="utf-8") as f:
                                frameworks[fname] = f.read()
                        except Exception as ex:
                            frameworks[fname] = f"Error reading file: {ex}"
            self.send_json_response(200, frameworks)

        elif path == "/api/scanner":
            force = query.get("force", ["false"])[0].lower() == "true"
            try:
                candidates = run_focused_scan(force=force)
                cues = get_live_market_cues(force=force)
                self.send_json_response(200, {"candidates": candidates, "cues": cues})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/market-cues":
            self.send_json_response(200, get_live_market_cues())

        elif path == "/api/news":
            ticker = query.get("ticker", ["NVDA"])[0].upper()
            try:
                news = fetch_focused_news(ticker)
                self.send_json_response(200, {"ticker": ticker, "news": news})
            except Exception as e:
                self.send_json_response(500, {"error": str(e), "news": []})

        elif path == "/api/thesis/journal":
            self.send_json_response(200, load_journal())

        elif path == "/api/ai/status":
            from ai_provider import get_ai_status
            self.send_json_response(200, get_ai_status())

        elif path == "/api/ai/config":
            from ai_provider import get_ai_config_public
            self.send_json_response(200, get_ai_config_public())

        elif path == "/api/ai/opinion":
            from ai_provider import generate_ai_second_opinion
            ticker = query.get("ticker", [""])[0].upper()
            if not ticker:
                self.send_json_response(400, {"error": "Missing ticker parameter"})
            else:
                data = get_cached_analysis(ticker)
                opinion = generate_ai_second_opinion(ticker, data)
                self.send_json_response(200, opinion)

        else:
            super().do_GET()

    def do_POST(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        if path.startswith("/api/portfolio-ytd/"):
            from portfolio_ytd_api import handle_portfolio_ytd_post
            handle_portfolio_ytd_post(self, path)
            return

        if path == "/api/ai/config":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                from ai_provider import save_ai_config, get_ai_status, get_ai_config_public
                ok = save_ai_config(body)
                if not ok:
                    self.send_json_response(500, {"error": "Failed to save AI configuration"})
                    return
                self.send_json_response(
                    200,
                    {"success": True, "status": get_ai_status(), "config": get_ai_config_public()},
                )
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/system/open-external":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                target_url = str(body.get("url") or "").strip()
                if target_url.startswith(("http://", "https://")):
                    webbrowser.open(target_url)
                    self.send_json_response(200, {"success": True})
                else:
                    self.send_json_response(400, {"error": "Only http/https URLs are allowed"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/thesis/reset":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                if ticker:
                    raw_res = analyze_ticker(ticker)
                    updated_thesis = get_or_create_thesis(ticker, raw_res, reset=True)
                    for k in [k for k in ANALYSIS_CACHE.keys() if k.startswith(f"{ticker}_")]:
                        ANALYSIS_CACHE.pop(k, None)
                    fresh = get_cached_analysis(ticker, force=True)
                    self.send_json_response(200, {"success": True, "thesis_tracking": fresh.get("thesis_tracking", updated_thesis)})
                else:
                    self.send_json_response(400, {"error": "Invalid ticker"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/thesis/update":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                pivot = float(body.get("pivot", 0))
                stop = float(body.get("stop", 0))
                if ticker and pivot > 0 and 0 < stop < pivot:
                    raw_res = analyze_ticker(ticker)
                    updated_thesis = update_thesis_levels(ticker, pivot, stop, raw_res)
                    ANALYSIS_CACHE.clear()
                    self.send_json_response(200, {"success": True, "thesis_tracking": updated_thesis})
                else:
                    self.send_json_response(400, {"error": "Invalid ticker or levels"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/thesis/toggle-order":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                order_placed = bool(body.get("order_placed", False))
                if ticker:
                    # Reuse cached raw analysis when available for instant toggle responsiveness
                    cached_raw = None
                    for k, v in list(ANALYSIS_CACHE.items()):
                        if k.startswith(f"{ticker}_"):
                            cached_raw = v.get("data")
                            break
                    raw_res = cached_raw if cached_raw else analyze_ticker(ticker)
                    updated_thesis = set_order_placed(ticker, order_placed, raw_res)
                    for k in [k for k in ANALYSIS_CACHE.keys() if k.startswith(f"{ticker}_")]:
                        ANALYSIS_CACHE.pop(k, None)
                    fresh = get_cached_analysis(ticker, force=True)
                    self.send_json_response(200, {
                        "success": True,
                        "ticker": ticker,
                        "order_placed": order_placed,
                        "thesis_tracking": fresh.get("thesis_tracking", updated_thesis),
                        "master_decision": fresh.get("master_decision"),
                    })
                else:
                    self.send_json_response(400, {"error": "Invalid ticker"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/thesis/stop-update":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                new_stop = float(body.get("new_stop", 0))
                if ticker and new_stop > 0:
                    raw_res = analyze_ticker(ticker)
                    updated_thesis = confirm_stop_update(ticker, new_stop, raw_res)
                    for k in [k for k in ANALYSIS_CACHE.keys() if k.startswith(f"{ticker}_")]:
                        ANALYSIS_CACHE.pop(k, None)
                    fresh = get_cached_analysis(ticker, force=True)
                    self.send_json_response(200, {
                        "success": True,
                        "ticker": ticker,
                        "active_stop": new_stop,
                        "thesis_tracking": fresh.get("thesis_tracking", updated_thesis),
                    })
                else:
                    self.send_json_response(400, {"error": "Invalid ticker or new_stop"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/watchlist/add":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                if ticker:
                    with WATCHLIST_LOCK:
                        wl = get_saved_watchlist()
                        if ticker not in wl:
                            wl.append(ticker)
                            save_watchlist(wl)
                    self.send_json_response(200, {"success": True, "watchlist": wl})
                else:
                    self.send_json_response(400, {"error": "Invalid ticker"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/watchlist/reorder":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                order = body.get("order", [])
                if isinstance(order, list):
                    with WATCHLIST_LOCK:
                        current_wl = get_saved_watchlist()
                        new_wl = [s.strip().upper() for s in order if s.strip().upper() in current_wl]
                        for s in current_wl:
                            if s not in new_wl:
                                new_wl.append(s)
                        save_watchlist(new_wl)
                    self.send_json_response(200, {"success": True, "watchlist": new_wl})
                else:
                    self.send_json_response(400, {"error": "Invalid order list"})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/watchlist/remove":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                ticker = body.get("ticker", "").strip().upper()
                with WATCHLIST_LOCK:
                    wl = get_saved_watchlist()
                    new_wl = [x for x in wl if x != ticker]
                    save_watchlist(new_wl)
                self.send_json_response(200, {"success": True, "watchlist": new_wl})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/cashflow":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                saved = save_cashflow_data(body)
                analysis = analyze_personal_cashflow(saved)
                self.send_json_response(200, {"success": True, "data": saved, "analysis": analysis})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/trades/postmortem/add":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                trades = add_closed_trade(body)
                comm = float(body.get("commission", 8.0))
                tax = float(body.get("tax", 25.0))
                report = analyze_trade_postmortems(trades, commission_per_order=comm, tax_rate_pct=tax)
                self.send_json_response(200, {"success": True, **report})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/trades/postmortem/delete":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                tid = str(body.get("id") or "")
                trades = delete_closed_trade(tid)
                comm = float(body.get("commission", 8.0))
                tax = float(body.get("tax", 25.0))
                report = analyze_trade_postmortems(trades, commission_per_order=comm, tax_rate_pct=tax)
                self.send_json_response(200, {"success": True, **report})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/portfolio/positions/add":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                positions = add_open_position(body)
                account = float(body.get("account", 10000.0))
                comm = float(body.get("commission", 8.0))
                report = analyze_portfolio_heat(positions, account_size=account, commission=comm)
                self.send_json_response(200, {"success": True, **report})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})

        elif path == "/api/portfolio/positions/remove":
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data)
                pid = str(body.get("id") or "")
                positions = remove_open_position(pid)
                account = float(body.get("account", 10000.0))
                comm = float(body.get("commission", 8.0))
                report = analyze_portfolio_heat(positions, account_size=account, commission=comm)
                self.send_json_response(200, {"success": True, **report})
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})
        else:
            self.send_response(404)
            self.end_headers()

    def send_json_response(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # Note: On Windows, SO_REUSEADDR allows binding an already-listening port; only enable on POSIX.
    allow_reuse_address = sys.platform != "win32"


def create_server(port: int = 5050, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """Create a loopback-bound ThreadingHTTPServer without exposing ports to LAN / triggering Firewall prompts."""
    server_address = (host, port)
    return ReusableThreadingHTTPServer(server_address, DashboardHandler)


def find_available_port(preferred: int = 5050, host: str = "127.0.0.1", max_tries: int = 15) -> int:
    """Find the preferred port if free, otherwise scan consecutive ports or ask the OS."""
    for candidate in range(preferred, preferred + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.15)
            if probe.connect_ex((host, candidate)) == 0:
                continue  # Port already has an active listener
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sys.platform != "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            elif hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def run_server(port: int = 5050, host: str = "127.0.0.1"):
    httpd = create_server(port=port, host=host)
    url = f"http://{host}:{port}"
    get_logger().info("Trading Dashboard Server running at %s (data=%s)", url, get_user_data_dir())
    print(f"Trading Dashboard Server (Multi-Threaded) running at {url}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    req_port = int(sys.argv[1]) if len(sys.argv) > 1 else 5050
    req_host = os.environ.get("TRADING_MATRIX_HOST", "127.0.0.1")
    run_server(req_port, host=req_host)
