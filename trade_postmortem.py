"""Trade Postmortem Journal & Quantitative Performance Coach (signal-postmortem + trade-performance-coach).

Tracks closed trades with Israeli brokerage economics ($8 flat fee per order + 25% tax at source
with automatic tax-loss carryforward shield / מגן מס), diagnoses execution quality in R-multiples,
and generates behavioral coaching rules for upcoming sessions.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from typing import Any, Dict, List

from app_paths import atomic_write_json, ensure_user_data_file


POSTMORTEM_FILE = ensure_user_data_file(
    "trades_postmortem.json",
    bundled_rel_parts=("dashboard", "trades_postmortem.json"),
    default_data=[],
)


def _default_sample_trades() -> List[Dict[str, Any]]:
    return [
        {
            "id": "tr-sample-1",
            "symbol": "PLTR",
            "setup_type": "VCP + עוגן מיכוש 150",
            "entry_date": "2026-09-10",
            "exit_date": "2026-10-04",
            "entry_price": 136.50,
            "exit_price": 164.00,
            "stop_loss": 128.00,
            "shares": 15,
            "num_orders": 2,
            "exit_reason": "TP2 (יעד תבנית מדוד)",
            "notes": "דוגמה: פריצת בסיס VCP הדוק במחזור גבוה, מימוש מלא ביעד שני",
        },
        {
            "id": "tr-sample-2",
            "symbol": "AMD",
            "setup_type": "כניסה מוקדמת לפני פריצת Pivot",
            "entry_date": "2026-10-12",
            "exit_date": "2026-10-18",
            "entry_price": 158.00,
            "exit_price": 150.20,
            "stop_loss": 150.50,
            "shares": 12,
            "num_orders": 2,
            "exit_reason": "Stop Loss (עצירת הפסד)",
            "notes": "דוגמה: יציאה ממושמעת בסטופ שיצרה מגן מס לקיזוז בעסקה הבאה",
        },
    ]


def load_closed_trades(filepath: str = POSTMORTEM_FILE) -> List[Dict[str, Any]]:
    if not os.path.exists(filepath):
        defaults = _default_sample_trades()
        save_closed_trades(defaults, filepath)
        return defaults
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else _default_sample_trades()
    except Exception:
        return _default_sample_trades()


def save_closed_trades(trades: List[Dict[str, Any]], filepath: str = POSTMORTEM_FILE) -> List[Dict[str, Any]]:
    atomic_write_json(filepath, trades)
    return trades


def add_closed_trade(payload: Dict[str, Any], filepath: str = POSTMORTEM_FILE) -> List[Dict[str, Any]]:
    trades = load_closed_trades(filepath)
    symbol = str(payload.get("symbol") or "NVDA").strip().upper()
    entry_price = max(float(payload.get("entry_price") or 0.0), 0.01)
    exit_price = max(float(payload.get("exit_price") or 0.0), 0.01)
    stop_loss = max(float(payload.get("stop_loss") or (entry_price * 0.94)), 0.01)
    shares = max(int(float(payload.get("shares") or 1)), 1)
    num_orders = max(int(float(payload.get("num_orders") or 2)), 2)

    new_item = {
        "id": f"tr-{int(time.time() * 1000)}",
        "symbol": symbol,
        "setup_type": str(payload.get("setup_type") or "VCP / Stage 2 Breakout").strip(),
        "entry_date": str(payload.get("entry_date") or datetime.now().strftime("%Y-%m-%d")),
        "exit_date": str(payload.get("exit_date") or datetime.now().strftime("%Y-%m-%d")),
        "entry_price": round(entry_price, 2),
        "exit_price": round(exit_price, 2),
        "stop_loss": round(stop_loss, 2),
        "shares": shares,
        "num_orders": num_orders,
        "exit_reason": str(payload.get("exit_reason") or "TP2 (יעד מדוד)").strip(),
        "notes": str(payload.get("notes") or "").strip(),
    }
    trades.append(new_item)
    save_closed_trades(trades, filepath)
    return trades


def delete_closed_trade(trade_id: str, filepath: str = POSTMORTEM_FILE) -> List[Dict[str, Any]]:
    trades = load_closed_trades(filepath)
    filtered = [t for t in trades if str(t.get("id")) != str(trade_id)]
    save_closed_trades(filtered, filepath)
    return filtered


def analyze_trade_postmortems(
    trades: List[Dict[str, Any]],
    commission_per_order: float = 8.0,
    tax_rate_pct: float = 25.0,
) -> Dict[str, Any]:
    """Analyze closed trades with Israeli tax-loss carryforward shield and behavioral coaching."""
    commission_per_order = max(float(commission_per_order or 8.0), 0.0)
    tax_rate = max(min(float(tax_rate_pct or 25.0), 100.0), 0.0) / 100.0

    # Sort chronologically by exit_date for accurate tax-loss carryforward accounting
    sorted_trades = sorted(trades, key=lambda x: str(x.get("exit_date") or x.get("entry_date") or ""))

    loss_shield_pool = 0.0  # Accumulated capital loss available to offset gains
    total_tax_saved_usd = 0.0
    total_tax_paid_usd = 0.0
    total_commissions_usd = 0.0
    total_gross_pnl_usd = 0.0
    total_net_pnl_usd = 0.0

    analyzed_rows: List[Dict[str, Any]] = []
    setup_stats: Dict[str, Dict[str, float]] = {}

    early_exit_count = 0
    stop_violation_count = 0
    fee_eroded_count = 0

    for t in sorted_trades:
        sym = str(t.get("symbol") or "??").upper()
        shares = max(int(t.get("shares") or 1), 1)
        entry_p = float(t.get("entry_price") or 0.0)
        exit_p = float(t.get("exit_price") or 0.0)
        stop_p = float(t.get("stop_loss") or (entry_p * 0.94))
        num_orders = max(int(t.get("num_orders") or 2), 2)
        setup = str(t.get("setup_type") or "כללי")
        exit_reason = str(t.get("exit_reason") or "")

        invested = round(shares * entry_p, 2)
        comm_usd = round(num_orders * commission_per_order, 2)
        gross_pnl = round(shares * (exit_p - entry_p), 2)
        gross_pnl_pct = round(((exit_p - entry_p) / entry_p) * 100.0, 2) if entry_p > 0 else 0.0

        pretax_after_fee = round(gross_pnl - comm_usd, 2)
        tax_paid = 0.0
        shield_used = 0.0

        if pretax_after_fee < 0:
            # Loss adds to Israeli capital loss tax shield
            loss_shield_pool = round(loss_shield_pool + abs(pretax_after_fee), 2)
        elif pretax_after_fee > 0:
            if loss_shield_pool > 0:
                offset = min(loss_shield_pool, pretax_after_fee)
                shield_used = round(offset, 2)
                loss_shield_pool = round(loss_shield_pool - offset, 2)
                total_tax_saved_usd = round(total_tax_saved_usd + (offset * tax_rate), 2)
            taxable_gain = max(pretax_after_fee - shield_used, 0.0)
            tax_paid = round(taxable_gain * tax_rate, 2)

        net_pnl = round(pretax_after_fee - tax_paid, 2)
        net_pnl_pct = round((net_pnl / invested) * 100.0, 2) if invested > 0 else 0.0

        # Planned 1R risk includes $16 round-trip fee
        risk_per_share = max(entry_p - stop_p, entry_p * 0.02, 0.01)
        planned_risk_usd = round((shares * risk_per_share) + (2.0 * commission_per_order), 2)
        realized_net_r = round(net_pnl / planned_risk_usd, 2) if planned_risk_usd > 0 else 0.0

        # Postmortem Behavioral Diagnosis
        if gross_pnl > 0 and net_pnl <= 0:
            diag_tag = "💸 רווח נמחק בעמלות ($8)"
            diag_color = "amber"
            fee_eroded_count += 1
        elif realized_net_r >= 1.5:
            diag_tag = "🏆 ביצוע מוסדי מצוין (High-R Winner)"
            diag_color = "green"
        elif 0 < realized_net_r < 0.85 and "TP2" not in exit_reason:
            diag_tag = "✂️ מימוש מוקדם מדי (חיתוך מנצח לפני יעד)"
            diag_color = "amber"
            early_exit_count += 1
        elif realized_net_r > 0:
            diag_tag = "✅ רווח חיובי נטו"
            diag_color = "green"
        elif realized_net_r >= -1.18:
            diag_tag = "🛡️ עצירת הפסד ממושמעת (1R- תקין)"
            diag_color = "cyan"
        else:
            diag_tag = "🚨 חריגה מסטופ! (הפסד גדול מהמתוכנן)"
            diag_color = "red"
            stop_violation_count += 1

        total_commissions_usd = round(total_commissions_usd + comm_usd, 2)
        total_tax_paid_usd = round(total_tax_paid_usd + tax_paid, 2)
        total_gross_pnl_usd = round(total_gross_pnl_usd + gross_pnl, 2)
        total_net_pnl_usd = round(total_net_pnl_usd + net_pnl, 2)

        st = setup_stats.setdefault(setup, {"count": 0, "wins": 0, "net_pnl": 0.0, "sum_r": 0.0})
        st["count"] += 1
        if net_pnl > 0:
            st["wins"] += 1
        st["net_pnl"] = round(st["net_pnl"] + net_pnl, 2)
        st["sum_r"] = round(st["sum_r"] + realized_net_r, 2)

        analyzed_rows.append({
            **t,
            "invested_usd": invested,
            "gross_pnl_usd": gross_pnl,
            "gross_pnl_pct": gross_pnl_pct,
            "commissions_usd": comm_usd,
            "tax_paid_usd": tax_paid,
            "tax_shield_used_usd": shield_used,
            "net_pnl_usd": net_pnl,
            "net_pnl_pct": net_pnl_pct,
            "planned_risk_usd": planned_risk_usd,
            "realized_net_r": realized_net_r,
            "diagnosis_tag": diag_tag,
            "diagnosis_color": diag_color,
        })

    # Reverse for display (newest first)
    analyzed_rows.reverse()

    total_count = len(analyzed_rows)
    wins = [r for r in analyzed_rows if r["net_pnl_usd"] > 0]
    losses = [r for r in analyzed_rows if r["net_pnl_usd"] <= 0]
    win_rate_pct = round((len(wins) / total_count) * 100.0, 1) if total_count > 0 else 0.0

    avg_win_usd = round(sum(r["net_pnl_usd"] for r in wins) / len(wins), 2) if wins else 0.0
    avg_loss_usd = round(abs(sum(r["net_pnl_usd"] for r in losses) / len(losses)), 2) if losses else 0.0
    sum_wins = sum(r["net_pnl_usd"] for r in wins)
    sum_losses = abs(sum(r["net_pnl_usd"] for r in losses))
    profit_factor = round(sum_wins / sum_losses, 2) if sum_losses > 0 else (9.99 if sum_wins > 0 else 0.0)
    expectancy_r = round(sum(r["realized_net_r"] for r in analyzed_rows) / total_count, 2) if total_count > 0 else 0.0
    expectancy_usd = round(total_net_pnl_usd / total_count, 2) if total_count > 0 else 0.0

    best_setup_name = "--"
    if setup_stats:
        best_setup_name = max(setup_stats.items(), key=lambda kv: kv[1]["net_pnl"])[0]

    # Behavioral Performance Coach Insights
    coaching_insights: List[Dict[str, str]] = []
    if total_count == 0:
        coaching_insights.append({
            "type": "info",
            "title": "📝 היומן מוכן לתיעוד העסקה הראשונה שלך",
            "text": "הזן עסקה שנסגרה כדי שהמאמן הכמותי יחשב תוחלת R נטו, שחיקת עמלות ומגן מס אוטומטי.",
        })
    else:
        if expectancy_r >= 0.4:
            coaching_insights.append({
                "type": "positive",
                "title": f"🔥 תוחלת מסחר חיובית חזקה ({expectancy_r:+.2f}R נטו לעסקה)",
                "text": (
                    f"אחרי ניכוי $8 עמלה לפקודה ו-25% מס, אתה מרוויח בממוצע ${expectancy_usd:+,.1f} לכל עסקה "
                    f"(Profit Factor {profit_factor:.2f}). הסטאפ המוביל שלך הוא '{best_setup_name}'."
                ),
            })
        elif expectancy_r < 0:
            coaching_insights.append({
                "type": "danger",
                "title": f"⚠️ תוחלת נטו שלילית ({expectancy_r:+.2f}R לעסקה)",
                "text": "הימנע מהגדלת סיכון כרגע. התמקד אך ורק בסטאפים עם ציון סוכן-על 7.2+ מעל SMA 150.",
            })

        if early_exit_count > 0:
            coaching_insights.append({
                "type": "warning",
                "title": f"✂️ זוהו {early_exit_count} יציאות מוקדמות מדי ממניות מנצחות (<0.85R)",
                "text": "לפי מינרוויני וקולמאגי, חיתוך מנצחים לפני TP1/TP2 פוגע בא-סימטריה. תן למניה להגיע ליעד המדוד ונהל בסטופ נגרר.",
            })

        if stop_violation_count > 0:
            coaching_insights.append({
                "type": "danger",
                "title": f"🚨 זוהו {stop_violation_count} חריגות ממחיר הסטופ-לוס המתוכנן!",
                "text": "חוק ברזל של מינרוויני: לעולם אל תיתן להפסד לגלוש מעבר ל-1R. הכנס פקודת Stop קשיחה בברוקר מיד עם הקנייה.",
            })

        if loss_shield_pool > 0:
            potential_tax_credit = round(loss_shield_pool * tax_rate, 2)
            coaching_insights.append({
                "type": "tip",
                "title": f"🛡️ יתרת מגן מס זמינה לקיזוז: ${loss_shield_pool:,.2f} (שווה ${potential_tax_credit:,.2f} פטור ממס!)",
                "text": f"הרווח הבא שלך עד גובה ${loss_shield_pool:,.2f} יהיה פטור מ-25% מס רווחי הון בזכות קיזוז ההפסד הקודם.",
            })
        elif total_tax_saved_usd > 0:
            coaching_insights.append({
                "type": "positive",
                "title": f"💵 ניצול מגן מס חכם: חסכת עד כה ${total_tax_saved_usd:,.2f} במס!",
                "text": "מנגנון קיזוז ההפסדים הקטין אוטומטית את חבות המס של העסקאות המרוויחות שלך.",
            })

    return {
        "trades": analyzed_rows,
        "summary": {
            "total_trades": total_count,
            "wins_count": len(wins),
            "losses_count": len(losses),
            "win_rate_pct": win_rate_pct,
            "avg_win_net_usd": avg_win_usd,
            "avg_loss_net_usd": avg_loss_usd,
            "profit_factor_net": profit_factor,
            "expectancy_net_r": expectancy_r,
            "expectancy_net_usd": expectancy_usd,
            "total_gross_pnl_usd": total_gross_pnl_usd,
            "total_commissions_usd": total_commissions_usd,
            "total_tax_paid_usd": total_tax_paid_usd,
            "total_tax_saved_usd": total_tax_saved_usd,
            "active_loss_shield_usd": loss_shield_pool,
            "total_net_pnl_usd": total_net_pnl_usd,
            "best_setup": best_setup_name,
        },
        "coaching_insights": coaching_insights,
    }
