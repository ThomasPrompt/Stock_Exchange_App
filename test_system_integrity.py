#!/usr/bin/env python3
"""
Trading Matrix Pro — Automated System Integrity & Coherence Test Suite
======================================================================
Protects all complex indicators, 7 agents, Monte Carlo, Backtest, Red Team,
pattern geometry, and thesis journal concurrency against silent regressions
or cross-layer contradictions.

Run anytime with:
  python test_system_integrity.py
"""

import os
import sys
import json
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

import multi_agent_analyzer as maa
import hedge_fund_engine as hfe
import thesis_tracker as tt


def _make_synthetic_hist(closes, spread_pct=0.015, vol=1_000_000):
    n = len(closes)
    dates = pd.bdate_range(end=datetime.now().date(), periods=n)
    c = np.array(closes, dtype=float)
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) * (1.0 + spread_pct / 2.0)
    l = np.minimum(o, c) * (1.0 - spread_pct / 2.0)
    v = np.full(n, vol, dtype=float)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=dates)


def test_1_pullback_depth_vs_uptrend_and_crash():
    """Invariant 4: Steady uptrend must NEVER be mislabeled as a wide/loose crash base; real crash MUST be caught."""
    # Steady +60% uptrend over 250 bars (tiny noise, no real drawdown)
    up_closes = np.linspace(50.0, 80.0, 250)
    spy_hist = _make_synthetic_hist(np.linspace(500.0, 520.0, 250))
    up_hist = _make_synthetic_hist(up_closes, spread_pct=0.01)
    tech_up = maa.calculate_technical_indicators(up_hist, spy_hist)
    pat_up = maa.detect_technical_pattern(up_hist, tech_up)
    assert tech_up["swing_20"] < 8.0, f"Steady uptrend misclassified as wide swing_20={tech_up['swing_20']:.1f}%"
    assert pat_up["depth_pct"] < 8.0, f"Steady uptrend misclassified as deep base depth={pat_up['depth_pct']:.1f}%"

    # Real 40% crash-and-bounce base inside last 30 bars
    crash_closes = list(np.linspace(90.0, 100.0, 220)) + list(np.linspace(100.0, 60.0, 15)) + list(np.linspace(60.0, 85.0, 15))
    crash_hist = _make_synthetic_hist(crash_closes, spread_pct=0.02)
    tech_cr = maa.calculate_technical_indicators(crash_hist, spy_hist)
    pat_cr = maa.detect_technical_pattern(crash_hist, tech_cr)
    assert pat_cr["depth_pct"] >= 35.0, f"Real 40% crash base missed! depth_pct={pat_cr['depth_pct']:.1f}%"
    print("  [PASS] 1. Pullback depth distinguishes uptrend rallies from wide/loose crash bases")


def test_2_intraday_high_no_self_contamination():
    """Invariant 5: Today's intraday surge high must NEVER be treated as unbroken prior overhead resistance."""
    closes = list(np.linspace(85.0, 98.0, 240)) + [99.0, 99.5, 98.8, 99.2, 99.8, 99.4, 99.9, 99.5, 99.0, 108.0]
    hist = _make_synthetic_hist(closes, spread_pct=0.01)
    # Set today's bar to gap open 102, intraday High 114, Close 108 (prior 15d high ~100.4)
    hist.iloc[-1, hist.columns.get_loc("Open")] = 102.0
    hist.iloc[-1, hist.columns.get_loc("High")] = 114.0
    hist.iloc[-1, hist.columns.get_loc("Low")] = 101.5
    hist.iloc[-1, hist.columns.get_loc("Close")] = 108.0
    spy_hist = _make_synthetic_hist(np.linspace(500.0, 510.0, len(closes)))
    tech = maa.calculate_technical_indicators(hist, spy_hist)
    piv_info = maa.compute_true_breakout_pivot(hist, tech)
    assert piv_info["pivot"] < 105.0, f"Intraday high $114 leaked into pivot={piv_info['pivot']}!"
    assert piv_info["is_active_breakout"] is True, f"Expected active breakout above ~$100, got {piv_info}"
    print("  [PASS] 2. Intraday surge high never contaminates prior resistance pivot")


def test_3_monte_carlo_rr_breakeven_math():
    """Invariant 9: Monte Carlo breakeven must match exact 1/(1+R) math — never penalize positive-expectancy 1.8R setups."""
    # Mild upward drift stock so 1.8R TP1 hits ~42-55% of time (positive expectancy)
    rng = np.random.default_rng(42)
    rets = rng.normal(0.0025, 0.014, size=120)
    closes = 100.0 * np.cumprod(1.0 + rets)
    hist = _make_synthetic_hist(closes, spread_pct=0.015)
    mc = maa.run_monte_carlo_simulation("SYN", hist, entry_price=100.0, stop_loss=95.0, tp1=109.0, tp2=118.0, weighted_score=7.5)
    assert mc["executed"] is True
    assert abs(mc["target_r"] - 1.8) < 0.05
    assert abs(mc["breakeven_win_rate"] - 35.7) < 0.5, f"Wrong breakeven_wr: {mc['breakeven_win_rate']}"
    if mc["expectancy_r"] > 0.05:
        assert mc["badge_color"] != "red", f"Positive expectancy ({mc['expectancy_r']}R) wrongly marked red!"
    print(f"  [PASS] 3. Monte Carlo R:R math verified (target_r={mc['target_r']}, be_wr={mc['breakeven_win_rate']}%, exp={mc['expectancy_r']:+.2f}R)")


def test_4_red_team_altman_per_line_and_no_double_penalty():
    """Invariant 10: Red Team checks Altman/Beneish per line and never double-penalizes already-priced score_breakdown items."""
    fake_agents = [
        {
            "agent": "סוכן ניתוח פונדמנטלי ואיכות פיננסית",
            "key_findings": [
                "❌ תשואה נמוכה על ההון ושולי רווח צרים",
                "⚠️ Altman Z-Score = 2.34 (אזור אפור 1.81-2.99 — מעקב חוב נדרש)",
                "✅ אימות איכות הכנסות (Beneish DSRI = 1.05x <= 1.25x)",
            ],
        }
    ]
    fake_master = {
        "stop_loss": 94.0,
        "risk_pct": 6.0,
        "tp2_gain_pct": 20.0,
        "pattern": {"depth_pct": 36.0},
        "score_breakdown": {
            "market_regime_mod": -1.2,
            "base_geometry_mod": -0.6,
            "backtest_mod": -0.2,
            "monte_carlo_mod": 0.0,
        },
    }
    fake_tech = {"price": 100.0, "sma_150": 90.0, "dist_from_sma_150_pct": 11.1, "rvol": 1.6, "is_vdu": False}
    fake_cues = {"vix": 24.0, "market_top_detector": {"risk_score": 70}}
    fake_bt = {"executed": True, "total_trades": 3, "win_rate_pct": 33.3}
    rt = hfe.agent_red_team(
        symbol="SYN",
        data={"info": {}, "earnings_days": 50},
        tech=fake_tech,
        agent_reports=fake_agents,
        master=fake_master,
        market_cues=fake_cues,
        monte_carlo=None,
        backtest=fake_bt,
        open_positions=[],
    )
    assert not any("Altman Z-Score < 1.81" in kf for kf in rt["key_findings"]), f"False Altman flag! {rt['key_findings']}"
    assert float(rt["veto_penalty"]) == 0.0, f"Already-priced risks were double-penalized: {rt['veto_penalty']}"
    print("  [PASS] 4. Red Team per-line forensic check & zero double-penalty verified")


def test_5_thesis_lifecycle_toggle_chase_and_stops():
    """Invariants 6, 7, 8: Unordered vs Ordered, Extended No-Chase Guard, Stop-Hit & Stop-Move lifecycle."""
    orig_file = tt.JOURNAL_FILE
    tmp_dir = tempfile.mkdtemp()
    tt.JOURNAL_FILE = os.path.join(tmp_dir, "journal_test.json")
    try:
        def mk(price, pivot, stop, tp1=None, tp2=None, score=7.8, bo=False, ema10=98.0, dist150=10.0, rvol=1.6, low=None, high=None):
            tp1_v = tp1 if tp1 is not None else round(pivot * 1.12, 2)
            tp2_v = tp2 if tp2 is not None else round(pivot * 1.25, 2)
            return {
                "current_price": price,
                "master_decision": {
                    "composite_score": score,
                    "entry_price": pivot,
                    "stop_loss": stop,
                    "take_profit_1": tp1_v,
                    "take_profit_2": tp2_v,
                    "take_profit_3": round(pivot * 1.4, 2),
                    "status_color": "🟡",
                    "action": "WATCHLIST",
                    "pattern": {"name": "VCP", "resistance": pivot, "is_active_breakout": bo, "support": stop},
                },
                "technical_summary": {
                    "today_low": low if low is not None else price * 0.99,
                    "today_high": high if high is not None else price * 1.01,
                    "ema_10": ema10,
                    "ema_20": ema10 * 0.98,
                    "dist_from_sma_150_pct": dist150,
                    "rvol": rvol,
                    "recent_breakout_rvol": rvol,
                },
                "agent_reports": [],
            }

        # 5a. Below locked pivot while unordered -> WATCHLIST_PENDING, and anchor MUST STAY LOCKED even if live pivot drifts!
        r = tt.get_or_create_thesis("AAA", mk(price=294.5, pivot=300.0, stop=280.0, bo=False, ema10=290.0))
        assert r["lifecycle_code"] == "WATCHLIST_PENDING" and r["baseline_pivot"] == 300.0, r
        r_drift = tt.get_or_create_thesis("AAA", mk(price=295.0, pivot=312.0, stop=285.0, bo=False, ema10=291.0))
        assert r_drift["baseline_pivot"] == 300.0, f"Unordered anchor drifted! Got {r_drift['baseline_pivot']}"

        # 5b. Crossing locked pivot within +4% & not extended -> ENTRY_RECOMMENDED (blue, NOT active broker trade!)
        r = tt.get_or_create_thesis("AAA", mk(price=302.0, pivot=305.0, stop=282.0, bo=True, ema10=294.0, rvol=1.7))
        assert r["lifecycle_code"] == "ENTRY_RECOMMENDED" and r["order_placed"] is False and r["baseline_pivot"] == 300.0, r

        # 5c. Thesis ran far past locked pivot (+19%) while unordered -> THESIS_RUNNING_MISSED (purple!)
        r_run = tt.get_or_create_thesis("AAA", mk(price=357.0, pivot=350.0, stop=325.0, bo=True, ema10=320.0, dist150=40.0, rvol=1.5))
        assert r_run["lifecycle_code"] == "THESIS_RUNNING_MISSED" and r_run["status_color"] == "purple" and r_run["baseline_pivot"] == 300.0, r_run

        # 5c2. Explicit reset ('🔄 ניתוח מאפס') unlocks fresh live baseline!
        r_reset = tt.get_or_create_thesis("AAA", mk(price=357.0, pivot=365.0, stop=340.0, bo=False, ema10=350.0), reset=True)
        assert r_reset["baseline_pivot"] == 365.0 and r_reset["lifecycle_code"] == "WATCHLIST_PENDING", r_reset

        # 5c3. Unordered thesis hits stop after trigger -> THESIS_STOPPED_OUT (red, keeps locked levels until manual reset)
        tt.get_or_create_thesis("BBB", mk(price=100.5, pivot=100.0, stop=94.0, bo=True, ema10=98.0))
        r_fail = tt.get_or_create_thesis("BBB", mk(price=93.0, pivot=96.0, stop=90.0, bo=False, ema10=95.0))
        assert r_fail["lifecycle_code"] == "THESIS_STOPPED_OUT" and r_fail["baseline_pivot"] == 100.0, r_fail

        # 5d. Toggle ON -> locks levels, tracks active trade, detects TP1 stop move, confirms stop move, detects stop hit
        tt.update_thesis_levels("CCC", 100.0, 94.0, mk(price=101.0, pivot=100.0, stop=94.0, tp1=110.8, tp2=120.0))
        r_tp1 = tt.get_or_create_thesis("CCC", mk(price=112.0, pivot=100.0, stop=94.0, tp1=110.8, tp2=120.0, ema10=106.0))
        assert r_tp1["order_placed"] is True and r_tp1["lifecycle_code"] == "TP1_HIT"
        assert r_tp1["stop_update_needed"] and r_tp1["stop_update_needed"]["required"] is True
        rec_s = r_tp1["stop_update_needed"]["recommended_stop"]
        r_moved = tt.confirm_stop_update("CCC", rec_s, mk(price=112.0, pivot=100.0, stop=94.0, tp1=110.8, tp2=120.0, ema10=106.0))
        assert abs(r_moved["active_stop"] - rec_s) < 0.01 and r_moved["stop_update_needed"] is None
        r_stopped = tt.get_or_create_thesis("CCC", mk(price=rec_s - 0.5, pivot=100.0, stop=94.0, tp1=110.8, tp2=120.0))
        assert r_stopped["lifecycle_code"] == "STOPPED_OUT" and r_stopped["stop_hit"] is True

        # 5e. Multi-threaded concurrency stress test (16 concurrent writers -> 0 lost writes!)
        syms = [f"CONC{i:02d}" for i in range(16)]
        with ThreadPoolExecutor(max_workers=16) as ex:
            list(ex.map(lambda s: tt.get_or_create_thesis(s, mk(price=95.0, pivot=100.0, stop=90.0)), syms))
        j = tt.load_journal()
        missing = [s for s in syms if s not in j]
        assert not missing, f"Concurrency lost tickers: {missing}"
        print("  [PASS] 5. Lifecycle, extended guard, stop-hit/move, and 16-thread concurrency verified")
    finally:
        tt.JOURNAL_FILE = orig_file


def test_6_live_full_watchlist_coherence():
    """Invariants 1, 2, 3, 6, 7, 12: Live end-to-end coherence across ALL real watchlist tickers on localhost:5050."""
    from dashboard.server import get_saved_watchlist
    wl = get_saved_watchlist()
    port = int(os.environ.get("TRADING_MATRIX_PORT", "5050"))

    failures = []
    for sym in wl:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/analyze?ticker={sym}&refresh=true", timeout=60) as r:
            assert r.status == 200
            d = json.loads(r.read().decode("utf-8"))
        m = d["master_decision"]
        t = d["technical_summary"]
        th = d["thesis_tracking"]
        sb = m["score_breakdown"]
        ps = m["plain_summary"]

        score_num = float(m["composite_score"].split("/")[0])
        final_sb = float(sb["final_score"])
        p = float(t["price"])
        ep = float(m["entry_price"])
        sl = float(m["stop_loss"])
        tp1 = float(m["take_profit_1"])
        tp2 = float(m["take_profit_2"])
        tp3 = float(m["take_profit_3"])
        pat_res = float((m.get("pattern") or {}).get("resistance") or ep)

        # 1. Score-to-headline sync
        if abs(score_num - final_sb) > 0.05:
            failures.append(f"{sym}: composite_score {score_num} != breakdown {final_sb}")
        if f"{score_num:.1f}" not in ps.get("headline", ""):
            failures.append(f"{sym}: score {score_num:.1f} missing from headline '{ps.get('headline')}'")

        # 2. Price ladder geometry (when not stopped out)
        if not (0 < sl < ep < tp1 < tp2 < tp3):
            failures.append(f"{sym}: broken price ladder sl={sl}, ep={ep}, tp1={tp1}, tp2={tp2}, tp3={tp3}")

        # 3. Unordered stock must NEVER claim Active Trade, EXECUTE LONG, or ENTRY_RECOMMENDED below pivot
        if not th.get("order_placed"):
            if "בטרייד פעיל" in m["action"]:
                failures.append(f"{sym}: unordered stock claims active trade: {m['action']}")
            if p < pat_res:
                if th["lifecycle_code"] == "ENTRY_RECOMMENDED":
                    failures.append(f"{sym}: ENTRY_RECOMMENDED while price ${p:.2f} < pivot ${pat_res:.2f}")
                if "EXECUTE" in m["action"] or "כניסה מומלצת" in m["action"] or m["status_color"] == "🟢":
                    failures.append(f"{sym}: green/EXECUTE LONG shown while price ${p:.2f} < pivot ${pat_res:.2f}: {m['action']}")
            ema10 = float(t.get("ema_10") or p)
            dist_e10 = ((p - ema10) / ema10 * 100.0) if ema10 > 0 else 0.0
            if th["lifecycle_code"] == "ENTRY_RECOMMENDED" and dist_e10 >= 8.0:
                failures.append(f"{sym}: ENTRY_RECOMMENDED while extended +{dist_e10:.1f}% above EMA-10")

        # 4. No double '/10/10' typo in alert text
        al = m.get("action_alert") or {}
        if "/10/10" in json.dumps(al, ensure_ascii=False):
            failures.append(f"{sym}: double '/10/10' typo in action_alert")

        print(f"    ✓ {sym:5s} | ${p:7.2f} | score={score_num:4.1f} | ord={str(th.get('order_placed')):5s} | {m['status_color']} {th['lifecycle_code']:22s} | piv=${pat_res:.2f} sl=${sl:.2f}")

    assert not failures, "LIVE COHERENCE FAILURES:\n  - " + "\n  - ".join(failures)
    print(f"  [PASS] 6. All {len(wl)} live watchlist tickers passed 100% coherence invariants")


if __name__ == "__main__":
    print("=== Running Trading Matrix Pro Integrity & Coherence Suite ===")
    test_1_pullback_depth_vs_uptrend_and_crash()
    test_2_intraday_high_no_self_contamination()
    test_3_monte_carlo_rr_breakeven_math()
    test_4_red_team_altman_per_line_and_no_double_penalty()
    test_5_thesis_lifecycle_toggle_chase_and_stops()
    test_6_live_full_watchlist_coherence()
    print("=== ALL 6 INTEGRITY TEST GROUPS PASSED (100% COHERENT) ===")
