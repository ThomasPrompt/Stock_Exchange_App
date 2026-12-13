"""Smart Capital Allocation ($8 Commission + 25% Tax) and Personal Cashflow Engine (RiseUp-style).

Provides:
1. Per-trade net economics accounting for flat per-order commissions and capital gains tax deducted at source.
2. Portfolio capital allocation recommender tailored to small/medium/large cash balances.
3. Persistent personal monthly income/expense tracker and RiseUp-style financial insights.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional

from app_paths import atomic_write_json, get_user_data_dir


DEFAULT_CASHFLOW_PATH = os.path.join(get_user_data_dir(), "cashflow_data.json")


def compute_net_trade_economics(
    shares: int,
    entry_price: float,
    stop_loss: float,
    tp1: float,
    tp2: float,
    commission_per_order: float = 8.0,
    tax_rate_pct: float = 25.0,
) -> Dict[str, Any]:
    """Compute exact gross vs. net-after-fee & net-after-tax trade economics.

    Models Israeli brokerage constraints: flat fee per buy/sell execution and
    capital gains tax deducted at source on net profit after commissions.
    """
    shares = max(int(shares or 0), 0)
    entry_price = float(entry_price or 0.0)
    stop_loss = float(stop_loss or 0.0)
    tp1 = float(tp1 or 0.0)
    tp2 = float(tp2 or 0.0)
    commission_per_order = max(float(commission_per_order or 0.0), 0.0)
    tax_rate = max(min(float(tax_rate_pct or 0.0), 100.0), 0.0) / 100.0

    position_cost = round(shares * entry_price, 2)
    if shares <= 0 or position_cost <= 0:
        return {
            "commission_per_order": round(commission_per_order, 2),
            "tax_rate_pct": round(tax_rate * 100.0, 1),
            "execution_strategy_code": "none",
            "execution_strategy_hebrew": "סכום ההשקעה נמוך מדי לקניית מניה אחת שלמה",
            "num_orders_tp2": 0,
            "commission_round_trip": round(2.0 * commission_per_order, 2),
            "commission_total": 0.0,
            "commission_drag_pct": 0.0,
            "breakeven_move_pct": 0.0,
            "gross_profit_tp1": 0.0,
            "tax_amount_tp1": 0.0,
            "net_profit_tp1": 0.0,
            "net_profit_tp1_pct": 0.0,
            "gross_profit_tp2": 0.0,
            "tax_amount_tp2": 0.0,
            "net_profit_tp2": 0.0,
            "net_profit_tp2_pct": 0.0,
            "gross_loss_stop": 0.0,
            "net_loss_stop": 0.0,
            "net_rr_tp1": 0.0,
            "net_rr_ratio": 0.0,
            "is_fee_efficient": False,
            "fee_efficiency_note": "❌ לא ניתן לבצע עסקה במחיר המניה הנוכחי עם הסכום הזמין.",
        }

    # Optimize number of exit orders based on position size to protect against fee erosion
    if position_cost < 2500.0:
        num_orders_tp2 = 2
        strategy_code = "single_exit"
        strategy_he = (
            f"קנייה אחת + מכירה מלאה אחת ביעד (2 פקודות = ${2 * commission_per_order:.0f} עמלה) — חוסך שחיקת עמלות"
        )
    elif position_cost < 6000.0:
        num_orders_tp2 = 3
        strategy_code = "two_exits"
        strategy_he = (
            f"קנייה אחת + 2 מימושים: חצי ב-TP1 וחצי ב-TP2 (3 פקודות = ${3 * commission_per_order:.0f} עמלה)"
        )
    else:
        num_orders_tp2 = 4
        strategy_code = "three_exits"
        strategy_he = (
            f"קנייה אחת + 3 מימושים מדורגים: TP1, TP2 ונגרר (4 פקודות = ${4 * commission_per_order:.0f} עמלה)"
        )

    commission_round_trip = round(2.0 * commission_per_order, 2)
    commission_total = round(num_orders_tp2 * commission_per_order, 2)
    commission_drag_pct = round((commission_total / position_cost) * 100.0, 2)
    breakeven_move_pct = round((commission_round_trip / position_cost) * 100.0, 2)

    # TP1 full-exit comparison (always 2 orders: 1 buy + 1 sell)
    gross_profit_tp1 = round(shares * max(tp1 - entry_price, 0.0), 2)
    pretax_tp1 = gross_profit_tp1 - commission_round_trip
    tax_amount_tp1 = round(max(pretax_tp1, 0.0) * tax_rate, 2)
    net_profit_tp1 = round(pretax_tp1 - tax_amount_tp1, 2)
    net_profit_tp1_pct = round((net_profit_tp1 / position_cost) * 100.0, 2)

    # TP2 net calculation after multi-order commissions and tax at source
    gross_profit_tp2 = round(shares * max(tp2 - entry_price, 0.0), 2)
    pretax_tp2 = gross_profit_tp2 - commission_total
    tax_amount_tp2 = round(max(pretax_tp2, 0.0) * tax_rate, 2)
    net_profit_tp2 = round(pretax_tp2 - tax_amount_tp2, 2)
    net_profit_tp2_pct = round((net_profit_tp2 / position_cost) * 100.0, 2)

    # Stop loss includes 1 buy + 1 stop sell commission (tax credit not credited immediately in cashflow)
    risk_per_share = max(entry_price - stop_loss, 0.0)
    gross_loss_stop = round(shares * risk_per_share, 2)
    net_loss_stop = round(gross_loss_stop + commission_round_trip, 2)

    net_rr_tp1 = round(net_profit_tp1 / net_loss_stop, 2) if net_loss_stop > 0 else 0.0
    net_rr_ratio = round(net_profit_tp2 / net_loss_stop, 2) if net_loss_stop > 0 else 0.0

    round_trip_drag_pct = round((commission_round_trip / position_cost) * 100.0, 2)
    is_fee_efficient = round_trip_drag_pct <= 1.25 and position_cost >= 1300.0
    if position_cost < 900.0:
        fee_note = (
            f"🚨 שחיקת עמלות מסוכנת ({commission_drag_pct:.2f}%): עמלת קנייה+מכירה (${commission_round_trip:.0f}) "
            f"דורשת עלייה של +{breakeven_move_pct:.2f}% רק לנקודת האיזון. מומלץ להגדיל פוזיציה ללפחות $1,350."
        )
    elif round_trip_drag_pct > 1.25:
        fee_note = (
            f"⚠️ עמלות מעט יקרות ({commission_drag_pct:.2f}% מהפוזיציה): עדיף פוזיציה של $1,350+ "
            f"כדי שעלות העמלות תרד מתחת ל-1.2%."
        )
    else:
        fee_note = (
            f"✅ יעילות עמלות מעולה ({commission_drag_pct:.2f}% מסך העסקה): פוזיציה של ${position_cost:,.0f} "
            f"סופגת בקלות עמלה של ${commission_total:.0f}."
        )

    return {
        "commission_per_order": round(commission_per_order, 2),
        "tax_rate_pct": round(tax_rate * 100.0, 1),
        "execution_strategy_code": strategy_code,
        "execution_strategy_hebrew": strategy_he,
        "num_orders_tp2": num_orders_tp2,
        "commission_round_trip": commission_round_trip,
        "commission_total": commission_total,
        "commission_drag_pct": commission_drag_pct,
        "breakeven_move_pct": breakeven_move_pct,
        "gross_profit_tp1": gross_profit_tp1,
        "tax_amount_tp1": tax_amount_tp1,
        "net_profit_tp1": net_profit_tp1,
        "net_profit_tp1_pct": net_profit_tp1_pct,
        "gross_profit_tp2": gross_profit_tp2,
        "tax_amount_tp2": tax_amount_tp2,
        "net_profit_tp2": net_profit_tp2,
        "net_profit_tp2_pct": net_profit_tp2_pct,
        "gross_loss_stop": gross_loss_stop,
        "net_loss_stop": net_loss_stop,
        "net_rr_tp1": net_rr_tp1,
        "net_rr_ratio": net_rr_ratio,
        "is_fee_efficient": is_fee_efficient,
        "fee_efficiency_note": fee_note,
    }


def _parse_numeric_score(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.split("/")[0].strip())
        except Exception:
            return 0.0
    return 0.0


def recommend_capital_allocation(
    available_cash: float,
    candidates: List[Dict[str, Any]],
    market_cues: Optional[Dict[str, Any]] = None,
    commission: float = 8.0,
    tax_rate_pct: float = 25.0,
    min_net_profit_pct: float = 10.0,
    max_positions_override: Optional[int] = None,
    open_positions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Recommend exact stock picks, cash reserve, and net-after-fee/tax sizing for available cash."""
    from hedge_fund_engine import check_candidate_correlation, analyze_portfolio_heat, load_open_positions

    available_cash = max(float(available_cash or 0.0), 0.0)
    commission = max(float(commission or 0.0), 0.0)
    tax_rate_pct = max(min(float(tax_rate_pct or 0.0), 100.0), 0.0)
    min_net_profit_pct = max(float(min_net_profit_pct or 0.0), 0.0)
    active_positions = open_positions if open_positions is not None else load_open_positions()
    est_total_equity = max(available_cash + sum(float(p.get("shares", 0)) * float(p.get("entry_price", 0)) for p in active_positions), available_cash, 1000.0)
    heat_report = analyze_portfolio_heat(active_positions, account_size=est_total_equity, commission=commission)

    cues = market_cues or {}
    regime_mod = float(cues.get("regime_score_modifier", 0.0) or 0.0)
    market_stance = str(cues.get("market_stance") or "שוק ניטרלי")
    exposure_label = str(cues.get("minervini_exposure_level") or "50%-75%")

    # Determine Regime-Adjusted Capital Deployment Ratio
    if regime_mod <= -1.2 or "תיקון" in market_stance or "דובי" in market_stance:
        target_deploy_ratio = 0.35
        regime_note = "🛑 מצב שוק הגנתי/דובי: משקיעים עד ~35% מהמזומן ושומרים 65% מזומן להזדמנויות או הגנה."
    elif regime_mod < 0.0 or "זהיר" in market_stance or "מעורב" in market_stance:
        target_deploy_ratio = 0.70
        regime_note = "⚠️ מצב שוק זהיר: פורסים ~70% מהמזומן ומשאירים ~30% כרית מזומן."
    else:
        target_deploy_ratio = 0.92
        regime_note = "🟢 מצב שוק חיובי: ניתן לפרוס ~90%+ מהמזומן במניות המובילות עם R/R נטו גבוה."

    min_viable_ticket = max(1200.0, round((2.0 * commission) / 0.012, -1)) if commission > 0 else 500.0

    # If tiny cash & defensive market would force tiny ticket below min_viable_ticket, either raise ticket floor or advise wait
    if available_cash < 500.0:
        return {
            "available_cash": round(available_cash, 2),
            "commission": commission,
            "tax_rate_pct": tax_rate_pct,
            "min_net_profit_pct": min_net_profit_pct,
            "min_viable_ticket": min_viable_ticket,
            "market_stance": market_stance,
            "exposure_level": exposure_label,
            "recommended_positions_count": 0,
            "deployable_cash": 0.0,
            "cash_reserve": round(available_cash, 2),
            "allocations": [],
            "excluded_candidates": [],
            "summary_totals": {
                "total_invested": 0.0,
                "total_commissions": 0.0,
                "total_tax_at_tp2": 0.0,
                "total_gross_profit_tp2": 0.0,
                "total_net_profit_tp2": 0.0,
                "total_net_return_pct": 0.0,
                "total_net_risk_at_stop": 0.0,
                "portfolio_net_rr": 0.0,
            },
            "allocation_advice": (
                f"⏳ המתן עם הקנייה וצבור מזומן: עם ${available_cash:,.0f} זמינים, עמלת קנייה+מכירה (${2*commission:.0f}) "
                f"שוחקת {((2*commission)/max(available_cash,1))*100:.1f}% מההון עוד לפני שהמניה זזה. "
                f"צבור לפחות ${min_viable_ticket:,.0f} בקרן כספית לפני כניסה."
            ),
        }

    deployable_cash = round(available_cash * target_deploy_ratio, 2)
    # Keep minimum viable ticket if total available cash permits it
    if deployable_cash < min_viable_ticket and available_cash >= min_viable_ticket:
        deployable_cash = min(available_cash, min_viable_ticket)

    # Choose optimal position count minimizing $8 fee erosion
    if max_positions_override and max_positions_override > 0:
        optimal_count = int(max_positions_override)
    elif deployable_cash < 2700.0:
        optimal_count = 1
    elif deployable_cash < 5400.0:
        optimal_count = 2
    elif deployable_cash < 9000.0:
        optimal_count = 3
    else:
        optimal_count = min(5, max(3, int(deployable_cash // 2500.0)))

    # Ensure no split ticket drops below min_viable_ticket if possible
    while optimal_count > 1 and (deployable_cash / optimal_count) < min_viable_ticket:
        optimal_count -= 1

    approx_ticket = deployable_cash / max(optimal_count, 1)

    # Evaluate and rank every candidate on net-after-fee & net-after-tax attractiveness
    scored_candidates: List[Dict[str, Any]] = []
    excluded_candidates: List[Dict[str, str]] = []

    for c in candidates:
        sym = c.get("symbol", "")
        price = float(c.get("price") or 0.0)
        if not sym or price <= 0:
            continue

        score_val = _parse_numeric_score(c.get("score") if c.get("score") is not None else c.get("raw_score"))
        stop_loss = float(c.get("stop_loss") or 0.0)
        tp1 = float(c.get("tp1") or c.get("take_profit_1") or 0.0)
        tp2 = float(c.get("tp2") or c.get("take_profit_2") or 0.0)

        # Fallback structural levels if lightweight scanner entry lacks full stop/tp
        if stop_loss <= 0 or stop_loss >= price:
            stop_loss = round(price * 0.93, 2)
        if tp1 <= price:
            tp1 = round(price * 1.12, 2)
        if tp2 <= tp1:
            tp2 = round(price * 1.22, 2)

        action_str = str(c.get("action") or "")
        below_sma150 = bool(c.get("below_sma_150")) or (float(c.get("dist_sma_150") or 0.0) < -3.5)

        if score_val < 5.2 or "להימנע" in action_str or below_sma150:
            reason = "ציון טכני/מבני חלש או מתחת לממוצע 150"
            if below_sma150:
                reason = "מתחת ל-SMA 150 (חוק מיכה אוסר כניסה)"
            elif score_val < 5.2:
                reason = f"ציון משוקלל נמוך ({score_val:.1f}/10)"
            excluded_candidates.append({"symbol": sym, "reason": reason})
            continue

        # Sector Correlation & Already-Held Hedge Fund Guardrail
        corr = check_candidate_correlation(sym, active_positions)
        if corr["already_held"]:
            excluded_candidates.append({"symbol": sym, "reason": "כבר מוחזקת כפוזיציה פתוחה בתיק שלך"})
            continue
        if corr["is_crowded"]:
            excluded_candidates.append({"symbol": sym, "reason": corr["warning"]})
            continue

        # Simulate economics at approx_ticket
        buffer_for_fees = 2.0 * commission
        est_shares = int(max(approx_ticket - buffer_for_fees, 0.0) // price)
        if est_shares < 1:
            excluded_candidates.append({
                "symbol": sym,
                "reason": f"מחיר מניה (${price:,.2f}) גבוה מהתקציב למניה (${approx_ticket:,.0f})",
            })
            continue

        econ = compute_net_trade_economics(
            est_shares, price, stop_loss, tp1, tp2, commission, tax_rate_pct
        )
        net_tp2_pct = econ["net_profit_tp2_pct"]
        net_rr = econ["net_rr_ratio"]

        if net_tp2_pct < min_net_profit_pct:
            excluded_candidates.append({
                "symbol": sym,
                "reason": (
                    f"רווח נטו בכיס (+{net_tp2_pct:.1f}% אחרי עמלות ומס) נמוך מרף המינימום שלך (+{min_net_profit_pct:.0f}%)"
                ),
            })
            continue

        if net_rr < 1.35:
            excluded_candidates.append({
                "symbol": sym,
                "reason": f"יחס סיכוי/סיכון נטו נמוך ({net_rr:.2f}:1 אחרי עמלה ומס)",
            })
            continue

        # Composite Allocator Rank: prioritizes Score (55%), Net Profit % (25%), Net R/R (20%)
        mc_prob = float((c.get("monte_carlo") or {}).get("prob_tp1_pct") or 55.0)
        mc_bonus = 0.6 if mc_prob >= 55.0 else (-0.6 if mc_prob < 38.0 else 0.0)
        entry_bonus = 0.8 if ("כניסה" in action_str or "אגרסיבי" in action_str) else 0.0
        rank_metric = round(score_val * 1.4 + min(net_tp2_pct, 40.0) * 0.14 + min(net_rr, 4.0) * 1.1 + mc_bonus + entry_bonus, 2)

        scored_candidates.append({
            "raw": c,
            "symbol": sym,
            "name": c.get("name", sym),
            "price": round(price, 2),
            "stop_loss": round(stop_loss, 2),
            "tp1": round(tp1, 2),
            "tp2": round(tp2, 2),
            "score": round(score_val, 1),
            "action": action_str,
            "status_color": c.get("status_color", "yellow"),
            "source": c.get("source", "רשימת מעקב / סורק"),
            "rank_metric": rank_metric,
            "mc_prob": mc_prob,
        })

    scored_candidates.sort(key=lambda x: x["rank_metric"], reverse=True)
    selected = scored_candidates[:optimal_count]

    allocations: List[Dict[str, Any]] = []
    total_invested = 0.0
    total_commissions = 0.0
    total_tax = 0.0
    total_gross_tp2 = 0.0
    total_net_tp2 = 0.0
    total_net_risk = 0.0

    if selected:
        # Weight slightly toward higher-ranked candidates (1.15x top pick if >=2 picks)
        raw_weights = [1.15 if idx == 0 and len(selected) > 1 else 1.0 for idx in range(len(selected))]
        w_sum = sum(raw_weights)
        for idx, item in enumerate(selected):
            bucket_cash = deployable_cash * (raw_weights[idx] / w_sum)
            buy_plus_sell_fee = 2.0 * commission
            shares = int(max(bucket_cash - buy_plus_sell_fee, 0.0) // item["price"])
            if shares < 1:
                continue
            econ = compute_net_trade_economics(
                shares,
                item["price"],
                item["stop_loss"],
                item["tp1"],
                item["tp2"],
                commission,
                tax_rate_pct,
            )
            invested = round(shares * item["price"], 2)
            total_invested += invested
            total_commissions += econ["commission_total"]
            total_tax += econ["tax_amount_tp2"]
            total_gross_tp2 += econ["gross_profit_tp2"]
            total_net_tp2 += econ["net_profit_tp2"]
            total_net_risk += econ["net_loss_stop"]

            why_he = (
                f"ציון {item['score']}/10 • פוטנציאל נטו +{econ['net_profit_tp2_pct']:.1f}% בכיס "
                f"• יחס סיכוי/סיכון נטו {econ['net_rr_ratio']:.2f}:1"
            )
            if item.get("mc_prob"):
                why_he += f" • מונטה קרלו {item['mc_prob']:.0f}%"

            allocations.append({
                "symbol": item["symbol"],
                "name": item["name"],
                "source": item["source"],
                "score": item["score"],
                "action": item["action"],
                "status_color": item["status_color"],
                "price": item["price"],
                "stop_loss": item["stop_loss"],
                "tp1": item["tp1"],
                "tp2": item["tp2"],
                "shares": shares,
                "invested_usd": invested,
                "portfolio_weight_pct": round((invested / available_cash) * 100.0, 1) if available_cash > 0 else 0.0,
                "why_picked": why_he,
                **econ,
            })

    cash_reserve = round(max(available_cash - total_invested, 0.0), 2)
    total_net_return_pct = round((total_net_tp2 / total_invested) * 100.0, 2) if total_invested > 0 else 0.0
    portfolio_net_rr = round(total_net_tp2 / total_net_risk, 2) if total_net_risk > 0 else 0.0

    if not allocations:
        advice = (
            f"{regime_note} כרגע אף מניה מהמועמדות לא עברה את רף הרווח נטו (+{min_net_profit_pct:.0f}% בכיס אחרי "
            f"${commission:.0f} עמלה ו-{tax_rate_pct:.0f}% מס). שמור את ה-${available_cash:,.0f} כמזומן או חפש מניות חדשות בסורק השוק."
        )
    else:
        advice = (
            f"{regime_note} בתקציב של ${available_cash:,.0f} ועמלה של ${commission:.0f} לפעולה, "
            f"האסטרטגיה האופטימלית היא לרכז ב-{len(allocations)} עסקאות איכותיות (השקעה ${total_invested:,.0f}, "
            f"מזומן בצד ${cash_reserve:,.0f}). צפי רווח נקי בכיס ב-TP2: +${total_net_tp2:,.2f} (+{total_net_return_pct:.1f}%) "
            f"לאחר ${total_commissions:,.0f} עמלות ו-${total_tax:,.2f} מס."
        )

    if not heat_report.get("can_add_new_risk", True):
        advice = (
            f"🚨 מעקה בטיחות חום תיק (Portfolio Heat {heat_report['total_heat_pct']:.1f}% >= 6%): "
            f"התיק כבר חשוף למקסימום סיכון פתוח! אל תפתח עסקאות חדשות לפני נעילת רווחים או קידום סטופים ל-Breakeven. "
            + advice
        )

    return {
        "available_cash": round(available_cash, 2),
        "commission": commission,
        "tax_rate_pct": tax_rate_pct,
        "min_net_profit_pct": min_net_profit_pct,
        "min_viable_ticket": min_viable_ticket,
        "market_stance": market_stance,
        "exposure_level": exposure_label,
        "recommended_positions_count": len(allocations),
        "deployable_cash": round(deployable_cash, 2),
        "cash_reserve": cash_reserve,
        "allocations": allocations,
        "excluded_candidates": excluded_candidates[:10],
        "portfolio_heat": heat_report,
        "summary_totals": {
            "total_invested": round(total_invested, 2),
            "total_commissions": round(total_commissions, 2),
            "total_tax_at_tp2": round(total_tax, 2),
            "total_gross_profit_tp2": round(total_gross_tp2, 2),
            "total_net_profit_tp2": round(total_net_tp2, 2),
            "total_net_return_pct": total_net_return_pct,
            "total_net_risk_at_stop": round(total_net_risk, 2),
            "portfolio_net_rr": portfolio_net_rr,
        },
        "allocation_advice": advice,
    }


def _default_cashflow_data() -> Dict[str, Any]:
    return {
        "usd_ils_rate": 3.65,
        "emergency_fund_ils": 35000.0,
        "broker_commission_usd": 8.0,
        "tax_rate_pct": 25.0,
        "monthly_incomes": [
            {"id": "inc-1", "name": "משכורת נטו", "amount": 18000.0, "category": "משכורת"},
        ],
        "monthly_expenses": [
            {"id": "exp-1", "name": "דיור / משכנתא / שכ״ד", "amount": 5500.0, "category": "דיור", "fixed": True},
            {"id": "exp-2", "name": "סופר ומזון ביתי", "amount": 2600.0, "category": "מזון", "fixed": False},
            {"id": "exp-3", "name": "תחבורה, דלק וביטוח", "amount": 1200.0, "category": "תחבורה", "fixed": False},
            {"id": "exp-4", "name": "חשבונות ומיסים (חשמל/ארנונה/מים)", "amount": 1000.0, "category": "חשבונות", "fixed": True},
            {"id": "exp-5", "name": "מנויים, אינטרנט וסלולר", "amount": 380.0, "category": "מנויים", "fixed": True},
            {"id": "exp-6", "name": "מסעדות, קפה ובילויים", "amount": 1350.0, "category": "פנאי", "fixed": False},
        ],
    }


def load_cashflow_data(filepath: str = DEFAULT_CASHFLOW_PATH) -> Dict[str, Any]:
    if not os.path.exists(filepath):
        default = _default_cashflow_data()
        save_cashflow_data(default, filepath)
        return default
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _default_cashflow_data()
        return data
    except Exception:
        return _default_cashflow_data()


def save_cashflow_data(data: Dict[str, Any], filepath: str = DEFAULT_CASHFLOW_PATH) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    sanitized = {
        "usd_ils_rate": max(float(data.get("usd_ils_rate") or 3.65), 1.0),
        "emergency_fund_ils": max(float(data.get("emergency_fund_ils") or 0.0), 0.0),
        "broker_commission_usd": max(float(data.get("broker_commission_usd") or 8.0), 0.0),
        "tax_rate_pct": max(min(float(data.get("tax_rate_pct") or 25.0), 100.0), 0.0),
        "monthly_incomes": [
            {
                "id": str(item.get("id") or f"inc-{i+1}"),
                "name": str(item.get("name") or "הכנסה").strip(),
                "amount": max(float(item.get("amount") or 0.0), 0.0),
                "category": str(item.get("category") or "כללי").strip(),
            }
            for i, item in enumerate(data.get("monthly_incomes") or [])
            if str(item.get("name") or "").strip() or float(item.get("amount") or 0.0) > 0
        ],
        "monthly_expenses": [
            {
                "id": str(item.get("id") or f"exp-{i+1}"),
                "name": str(item.get("name") or "הוצאה").strip(),
                "amount": max(float(item.get("amount") or 0.0), 0.0),
                "category": str(item.get("category") or "כללי").strip(),
                "fixed": bool(item.get("fixed", False)),
            }
            for i, item in enumerate(data.get("monthly_expenses") or [])
            if str(item.get("name") or "").strip() or float(item.get("amount") or 0.0) > 0
        ],
    }
    atomic_write_json(filepath, sanitized)
    return sanitized


def analyze_personal_cashflow(data: Dict[str, Any]) -> Dict[str, Any]:
    """Produce RiseUp-style cashflow analytics, category breakdown, and broker batching advice."""
    usd_ils = max(float(data.get("usd_ils_rate") or 3.65), 1.0)
    emergency_fund = max(float(data.get("emergency_fund_ils") or 0.0), 0.0)
    commission_usd = max(float(data.get("broker_commission_usd") or 8.0), 0.0)
    tax_rate_pct = max(min(float(data.get("tax_rate_pct") or 25.0), 100.0), 0.0)

    incomes = data.get("monthly_incomes") or []
    expenses = data.get("monthly_expenses") or []

    total_income_ils = round(sum(max(float(x.get("amount") or 0.0), 0.0) for x in incomes), 2)
    total_expenses_ils = round(sum(max(float(x.get("amount") or 0.0), 0.0) for x in expenses), 2)
    fixed_expenses_ils = round(sum(max(float(x.get("amount") or 0.0), 0.0) for x in expenses if x.get("fixed")), 2)
    variable_expenses_ils = round(total_expenses_ils - fixed_expenses_ils, 2)

    free_cashflow_ils = round(total_income_ils - total_expenses_ils, 2)
    free_cashflow_usd = round(free_cashflow_ils / usd_ils, 2)
    savings_rate_pct = round((free_cashflow_ils / total_income_ils) * 100.0, 1) if total_income_ils > 0 else 0.0
    fixed_ratio_pct = round((fixed_expenses_ils / total_income_ils) * 100.0, 1) if total_income_ils > 0 else 0.0
    emergency_months = round(emergency_fund / total_expenses_ils, 1) if total_expenses_ils > 0 else 0.0

    # Category Breakdown
    cat_totals: Dict[str, float] = {}
    for exp in expenses:
        cat = str(exp.get("category") or "אחר")
        cat_totals[cat] = cat_totals.get(cat, 0.0) + max(float(exp.get("amount") or 0.0), 0.0)

    category_breakdown = []
    for cat, amt in sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True):
        category_breakdown.append({
            "category": cat,
            "amount_ils": round(amt, 2),
            "pct_of_expenses": round((amt / total_expenses_ils) * 100.0, 1) if total_expenses_ils > 0 else 0.0,
            "pct_of_income": round((amt / total_income_ils) * 100.0, 1) if total_income_ils > 0 else 0.0,
        })

    # Commission-Saving Batching Plan (tailored to $8 buy + $8 sell = $16)
    min_batch_usd = max(1350.0, round((2.0 * commission_usd) / 0.012, -1)) if commission_usd > 0 else 500.0
    if free_cashflow_usd <= 0:
        batching_plan = {
            "mode": "deficit",
            "months_per_trade": 0,
            "recommended_batch_usd": 0.0,
            "single_month_fee_drag_pct": 0.0,
            "batched_fee_drag_pct": 0.0,
            "annual_fee_savings_usd": 0.0,
            "headline": "🚨 תזרים חודשי שלילי — עצור הפקדות לבורסה",
            "details": (
                f"קיים גירעון חודשי של {abs(free_cashflow_ils):,.0f} ₪. לפני העברת כסף למסחר יש לסגור את הפער בתזרים ולבנות כרית ביטחון."
            ),
        }
    elif free_cashflow_usd < min_batch_usd:
        months_to_batch = max(2, int(math.ceil(min_batch_usd / free_cashflow_usd)))
        batched_usd = round(free_cashflow_usd * months_to_batch, 2)
        single_drag = round(((2.0 * commission_usd) / free_cashflow_usd) * 100.0, 2)
        batched_drag = round(((2.0 * commission_usd) / batched_usd) * 100.0, 2)
        trades_if_monthly = 12
        trades_if_batched = max(1, 12 // months_to_batch)
        annual_savings_usd = round((trades_if_monthly - trades_if_batched) * (2.0 * commission_usd), 2)
        batching_plan = {
            "mode": "batch_in_kaspit",
            "months_per_trade": months_to_batch,
            "recommended_batch_usd": batched_usd,
            "single_month_fee_drag_pct": single_drag,
            "batched_fee_drag_pct": batched_drag,
            "annual_fee_savings_usd": annual_savings_usd,
            "headline": f"💡 אגירת הפקדות חכם (כל {months_to_batch} חודשים לקניה)",
            "details": (
                f"התזרים החודשי הפנוי שלך (${free_cashflow_usd:,.0f}) נמוך מהרף היעיל (${min_batch_usd:,.0f}). "
                f"אם תקנה מניה כל חודש תשלם {single_drag:.1f}% בעמלות. במקום זאת, צבור בקרן כספית למשך {months_to_batch} חודשים "
                f"ומשוך מנות של ${batched_usd:,.0f} (שחיקה של {batched_drag:.2f}% בלבד — חיסכון של ${annual_savings_usd:,.0f} בשנה!)."
            ),
        }
    else:
        drag = round(((2.0 * commission_usd) / free_cashflow_usd) * 100.0, 2)
        batching_plan = {
            "mode": "monthly_ready",
            "months_per_trade": 1,
            "recommended_batch_usd": free_cashflow_usd,
            "single_month_fee_drag_pct": drag,
            "batched_fee_drag_pct": drag,
            "annual_fee_savings_usd": 0.0,
            "headline": "✅ תזרים פנוי מוכן להשקעה חודשית ישירה",
            "details": (
                f"העודף החודשי שלך (${free_cashflow_usd:,.0f}) גבוה מהמינימום (${min_batch_usd:,.0f}). "
                f"עלות קנייה+מכירה (${2*commission_usd:.0f}) היא {drag:.2f}% בלבד — ניתן לפתוח פוזיציה איכותית מדי חודש."
            ),
        }

    # RiseUp-Style Actionable Insights
    insights: List[Dict[str, str]] = []

    if savings_rate_pct >= 30.0:
        insights.append({
            "type": "positive",
            "title": f"🔥 קצב חיסכון מצוין: {savings_rate_pct:.1f}% מההכנסה",
            "text": (
                f"אתה מצליח להפריש {free_cashflow_ils:,.0f} ₪ בחודש (~${free_cashflow_usd:,.0f}). "
                f"זה ממקם אותך בעשירון העליון של בניית הון אישית."
            ),
        })
    elif savings_rate_pct >= 15.0:
        insights.append({
            "type": "info",
            "title": f"👍 קצב חיסכון סביר: {savings_rate_pct:.1f}% מההכנסה",
            "text": (
                f"נשאר לך עודף של {free_cashflow_ils:,.0f} ₪/חודש. העלאת החיסכון ב-5% תוספת תגדיל את ההון ההשקעתי שלך ב-{total_income_ils*0.05*12:,.0f} ₪ בשנה."
            ),
        })
    elif free_cashflow_ils > 0:
        insights.append({
            "type": "warning",
            "title": f"⚠️ שיעור חיסכון צפוף ({savings_rate_pct:.1f}%)",
            "text": "הפער בין ההכנסות להוצאות קטן מ-15%. כל חריגה קטנה תמנע ממך הפקדה לחשבון המסחר.",
        })
    else:
        insights.append({
            "type": "danger",
            "title": "🚨 אזהרת גירעון חודשי (RiseUp Alert)",
            "text": f"ההוצאות גבוהות מההכנסות ב-{abs(free_cashflow_ils):,.0f} ₪. כדאי לקצץ הוצאות משתנות מיידית.",
        })

    if fixed_ratio_pct > 55.0:
        insights.append({
            "type": "warning",
            "title": f"🧱 הוצאות קבועות כבדות ({fixed_ratio_pct:.0f}% מההכנסה)",
            "text": "יותר מ-55% מההכנסה נעול בהתחייבויות קבועות. בדוק הוזלת ביטוחים, תקשורת או מחזור תשלומים קבועים.",
        })

    if emergency_months < 3.0:
        missing_ef = max(total_expenses_ils * 3.0 - emergency_fund, 0.0)
        insights.append({
            "type": "warning",
            "title": f"🛡️ כרית ביטחון קצרה מדי ({emergency_months:.1f} חודשי מחיה)",
            "text": f"מומלץ להחזיק 3-6 חודשי הוצאות בקרן נזילה לפני מסחר אגרסיבי (חסרים כ-{missing_ef:,.0f} ₪ ליעד 3 חודשים).",
        })
    else:
        insights.append({
            "type": "positive",
            "title": f"🛡️ כרית ביטחון איתנה ({emergency_months:.1f} חודשי מחיה)",
            "text": "הכרית הפיננסית שלך מכוסה היטב, מה שמונע לחץ פסיכולוגי למכור מניות בהפסד בזמן ירידות בשוק.",
        })

    # Find highest discretionary/variable expense to suggest an actionable RiseUp cut
    variable_list = [e for e in expenses if not e.get("fixed")]
    if variable_list:
        top_var = max(variable_list, key=lambda e: float(e.get("amount") or 0.0))
        top_amt = float(top_var.get("amount") or 0.0)
        if top_amt >= 600:
            saved_15 = round(top_amt * 0.15, 0)
            saved_usd_yr = round((saved_15 * 12.0) / usd_ils, 0)
            insights.append({
                "type": "tip",
                "title": f"✂️ טיפ התייעלות RiseUp: '{top_var.get('name')}'",
                "text": (
                    f"קיצוץ מתון של 15% בסעיף זה ({top_amt:,.0f} ₪) יפנה עוד {saved_15:,.0f} ₪/חודש — "
                    f"שווה ערך לעוד ~${saved_usd_yr:,.0f} הון פנוי להשקעה בשנה!"
                ),
            })

    # 3-Year Wealth Compounding Forecast (with 25% tax on 10% net annual growth)
    annual_invest_usd = max(free_cashflow_usd, 0.0) * 12.0
    after_tax_yield = 0.10 * (1.0 - (tax_rate_pct / 100.0))
    projected_3y_usd = 0.0
    for _ in range(3):
        projected_3y_usd = (projected_3y_usd + annual_invest_usd) * (1.0 + after_tax_yield)
    projected_5y_usd = 0.0
    for _ in range(5):
        projected_5y_usd = (projected_5y_usd + annual_invest_usd) * (1.0 + after_tax_yield)

    return {
        "totals": {
            "total_income_ils": total_income_ils,
            "total_expenses_ils": total_expenses_ils,
            "fixed_expenses_ils": fixed_expenses_ils,
            "variable_expenses_ils": variable_expenses_ils,
            "free_cashflow_ils": free_cashflow_ils,
            "free_cashflow_usd": free_cashflow_usd,
            "savings_rate_pct": savings_rate_pct,
            "fixed_ratio_pct": fixed_ratio_pct,
            "emergency_fund_ils": emergency_fund,
            "emergency_months": emergency_months,
            "usd_ils_rate": usd_ils,
            "projected_3y_usd": round(projected_3y_usd, 0),
            "projected_5y_usd": round(projected_5y_usd, 0),
        },
        "category_breakdown": category_breakdown,
        "batching_plan": batching_plan,
        "insights": insights,
    }
