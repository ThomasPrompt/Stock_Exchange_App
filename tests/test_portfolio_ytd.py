"""
Comprehensive Unit & Integration Test Suite for Portfolio YTD, Bank Reconciliation & Trade Journal
==================================================================================================
Covers:
1. XIRR solver (known cash flows, zero deposits, negative returns, sub-year YTD period MWR).
2. FX Attribution exact identities (Vector 1, Vector 2 FX reversal, and Multi-Tranche DCA).
3. Bank TWR Telescoping Recovery (Vector 3 exact +13.4000% recovery & identity delta check).
4. FIFO Closed-Trade Matcher (partial fills, fee proration, FX reversal, missing opening lot).
5. Trade Journal KPIs (including 0-loss Profit Factor edge case).
6. Deterministic 3-Lessons Diagnostic Engine & PII-free anonymized Markdown export.
7. Bank CSV (Windows-1255 Hebrew), Bank Leumi HTML-disguised .xls, binary BIFF8 .xls guard,
   .xlsx ingestion, SHA-256 deduplication, and Demo vs Real storage isolation.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import portfolio_ytd_engine as eng  # noqa: E402
import portfolio_ytd_store as store  # noqa: E402


# ==============================================================================
# 1. XIRR SOLVER & SUB-YEAR PERIOD MWR TESTS
# ==============================================================================
def test_xirr_exact_one_year_zero_deposits():
    # -100,000 on 2026-01-01 -> +115,000 on 2027-01-01 (365 days) => +15.0000%
    rate = eng.solve_xirr([("2026-01-01", -100_000.0), ("2027-01-01", 115_000.0)])
    assert rate is not None
    assert abs(rate - 0.15) < 1e-7


def test_xirr_known_midyear_cashflows_npv_zero():
    flows = [
        ("2026-01-01", -200_000.0),
        ("2026-04-15", -50_000.0),
        ("2026-09-01", 25_000.0),
        ("2026-12-31", 262_500.0),
    ]
    rate = eng.solve_xirr(flows)
    assert rate is not None
    d0 = eng.parse_flexible_date("2026-01-01")
    npv = sum(
        amt / ((1.0 + rate) ** ((eng.parse_flexible_date(d) - d0).days / 365.0))
        for d, amt in flows
    )
    assert abs(npv) < 1e-4


def test_xirr_negative_return_and_sub_year_ytd():
    # -40% loss over 1 full year
    r_neg = eng.solve_xirr([("2026-01-01", -100_000.0), ("2027-01-01", 60_000.0)])
    assert r_neg is not None
    assert abs(r_neg - (-0.40)) < 1e-7

    # Short sub-year YTD (182.5 days -> +10% actual period gain)
    r_half = eng.solve_xirr([("2026-01-01", -100_000.0), ("2026-07-02", 110_000.0)])
    assert r_half is not None
    assert r_half > 0.20  # Annualized > +21%
    period_mwr = eng.compute_period_mwr_from_xirr(r_half, 182)
    assert period_mwr is not None
    assert abs(period_mwr - 0.10) < 1e-6

    # Edge case: all negative flows -> undefined (None, no crash)
    assert eng.solve_xirr([("2026-01-01", -50_000.0), ("2026-06-01", -10_000.0)]) is None
    assert eng.solve_xirr([]) is None


# ==============================================================================
# 2. FX ATTRIBUTION EXACT VECTOR TESTS (VECTOR 1, VECTOR 2 & DCA INVARIANT)
# ==============================================================================
def test_fx_attribution_vector_1_positive_usd_and_fx():
    """
    Vector 1:
    V0_ILS = 1_000_000, FX0 = 3.1856, FX1 = 3.2994, R_USD = +0.0976
    -> R_FX ≈ +3.5723%, pureAssetILS ≈ 97600.00, pureFxILS ≈ 35723.25,
       crossILS ≈ 3486.59, totalGainILS ≈ 136809.84 (R_ILS ≈ +13.6810%).
    """
    res = eng.compute_single_tranche_fx_attribution(
        v0_ils=1_000_000.0,
        fx0=3.1856,
        fx1=3.2994,
        r_usd=0.0976,
    )
    assert abs(res["r_fx_pct"] - 3.5723) < 0.001
    assert abs(res["r_ils_pct"] - 13.6810) < 0.001
    assert abs(res["pureAssetILS"] - 97_600.00) <= 0.01
    assert abs(res["pureFxILS"] - 35_723.25) <= 0.01
    assert abs(res["crossILS"] - 3_486.59) <= 0.01
    assert abs(res["totalGainILS"] - 136_809.84) <= 0.01
    # Exact additive invariant on the 3 multiplicative components
    assert abs((res["pureAssetILS"] + res["pureFxILS"] + res["crossILS"]) - res["totalGainILS"]) <= 0.01


def test_fx_attribution_vector_2_shekel_appreciation_reversal():
    """
    Vector 2 (FX Reversal):
    V0_ILS = 1_000_000, FX0 = 3.1856, FX1 = 2.8217, R_USD = +0.0976
    -> R_ILS ≈ -2.7782%, totalGainILS ≈ -27781.92.
    """
    res = eng.compute_single_tranche_fx_attribution(
        v0_ils=1_000_000.0,
        fx0=3.1856,
        fx1=2.8217,
        r_usd=0.0976,
    )
    assert abs(res["r_ils_pct"] - (-2.7782)) < 0.001
    assert abs(res["totalGainILS"] - (-27_781.92)) <= 0.01
    assert res["pureAssetILS"] == 97_600.00
    assert res["pureFxILS"] < 0
    assert abs((res["pureAssetILS"] + res["pureFxILS"] + res["crossILS"]) - res["totalGainILS"]) <= 0.01


def test_fx_attribution_multi_tranche_midyear_dca_invariant():
    flow_events = [
        {"signed_ils": 100_000.0, "signed_usd": 100_000.0 / 2.8110, "fx": 2.8110},
    ]
    res = eng.compute_portfolio_fx_attribution(
        v0_usd=500_000.0,
        fx0=3.1900,
        v1_usd=605_420.4909285,
        fx1=3.3090,
        flow_events=flow_events,
        xirr_ils=0.195,
        xirr_usd=0.138,
    )
    assert abs(res["invariant_diff_ils"]) <= 0.01
    assert abs((res["pureAssetILS"] + res["pureFxILS"] + res["crossILS"]) - res["totalGainILS"]) <= 0.01
    assert res["pureFxFlowsILS"] > 17_000.0  # Trough deposit @ 2.8110 gained ~17.7% pure FX to 3.3090!
    assert res["residual_fx_xirr"] is not None


# ==============================================================================
# 3. BANK TWR TELESCOPING RECOVERY TEST (VECTOR 3)
# ==============================================================================
def test_bank_twr_telescoping_recovery_vector_3():
    """
    Vector 3:
    100% USD portfolio starting at 500_000 USD (FX0 = 3.1900, V0_ILS = 1_595_000),
    gaining +5% USD before a mid-year deposit of 100_000 ILS at trough FX_mid = 2.8110,
    then gaining +8% USD to FX1 = 3.3090 (V1_ILS ≈ 2_003_336.40, bankTwrILS ≈ +17.6303%,
    R_FX ≈ +3.7304%). Assert derivedTwrUSD recovers exact trueTwrUSD = +13.4000% (within 1e-6).
    """
    v0_usd = 500_000.0
    fx0 = 3.1900
    v0_ils = v0_usd * fx0  # 1,595,000.00

    # Sub-period 1: +5% USD, FX drops to 2.8110
    fx_mid = 2.8110
    deposit_ils = 100_000.0
    deposit_usd = deposit_ils / fx_mid
    post_flow_usd = (v0_usd * 1.05) + deposit_usd
    eod_mid_ils = post_flow_usd * fx_mid  # 1,575,775.00

    # Sub-period 2: +8% USD, FX rises to 3.3090
    fx1 = 3.3090
    v1_usd = post_flow_usd * 1.08
    v1_ils = v1_usd * fx1  # 2,003,336.4000...
    profit_ils = v1_ils - v0_ils - deposit_ils

    # Verify chain-linked ILS TWR from our own engine matches the bank's ~17.630282%
    twr_ils = eng.compute_twr(
        start_date="2026-01-01",
        end_date="2026-12-24",
        v0=v0_ils,
        v1=v1_ils,
        dated_flows=[("2026-06-30", deposit_ils)],
        valuation_points={"2026-06-30": eod_mid_ils},
    )
    assert twr_ils["method"] == "CHAIN_LINKED"
    assert abs(twr_ils["twr"] - 0.1763028213) < 1e-7

    # Mode A Bank Summary reconciliation & USD TWR recovery
    rec = eng.reconcile_bank_summary(
        {
            "bankStartDate": "2026-01-01",
            "bankEndDate": "2026-12-24",
            "bankV0_ILS": round(v0_ils, 2),
            "bankNetFlow_ILS": deposit_ils,
            "bankProfit_ILS": round(profit_ils, 2),
            "bankV1_ILS": round(v1_ils, 2),
            "bankTwrILS": twr_ils["twr"] * 100.0,  # +17.630282%
            "is100PctUSD": True,
            "fxSource": "boi",
            "fxStart": fx0,
            "fxEnd": fx1,
        }
    )
    assert rec["identity_holds"] is True
    assert abs(rec["r_fx"] - 0.0373040752) < 1e-6
    assert abs(rec["derived_twr_usd"] - 0.134000) < 1e-6

    # Even when user enters 4-decimal rounded 17.6303% from bank screen, error is < 1e-6!
    rec_rounded = eng.reconcile_bank_summary(
        {
            "bankStartDate": "2026-01-01",
            "bankEndDate": "2026-12-24",
            "bankV0_ILS": 1_595_000.0,
            "bankNetFlow_ILS": 100_000.0,
            "bankProfit_ILS": 308_336.40,
            "bankV1_ILS": 2_003_336.40,
            "bankTwrILS": 17.6303,
            "is100PctUSD": True,
            "fxSource": "boi",
            "fxStart": 3.1900,
            "fxEnd": 3.3090,
        }
    )
    assert abs(rec_rounded["derived_twr_usd"] - 0.134000) < 1e-6


def test_bank_identity_discrepancy_warning():
    rec = eng.reconcile_bank_summary(
        {
            "bankV0_ILS": 100_000.0,
            "bankNetFlow_ILS": 20_000.0,
            "bankProfit_ILS": 10_000.0,
            "bankV1_ILS": 131_250.0,  # +1,250 ILS unexplained gap
            "bankTwrILS": 9.5,
        }
    )
    assert rec["identity_holds"] is False
    assert abs(rec["identity_delta_ils"] - 1250.0) < 0.01
    assert rec["identity_warning_he"] is not None


# ==============================================================================
# 4. FIFO MATCHER, FX REVERSAL, MISSING LOT & 0-LOSS PROFIT FACTOR TESTS
# ==============================================================================
def test_fifo_partial_fills_fee_proration_fx_reversal_and_missing_lot():
    txs = [
        # Lot 1: Buy 10 QQQ @ $400, fee $10, FX 3.30
        {"id": "b1", "date": "2026-01-10", "type": "BUY", "ticker": "QQQ", "qty": 10, "price": 400.0, "currency": "USD", "fee": 10.0, "fxRateActual": 3.30},
        # Lot 2: Buy 10 QQQ @ $420, fee $10, FX 3.20
        {"id": "b2", "date": "2026-02-10", "type": "BUY", "ticker": "QQQ", "qty": 10, "price": 420.0, "currency": "USD", "fee": 10.0, "fxRateActual": 3.20},
        # Partial Sell: 15 QQQ @ $415, fee $15, FX 2.80 -> consumes all 10 of Lot 1 (+USD, -ILS FX Reversal!) + 5 of Lot 2
        {"id": "s1", "date": "2026-06-20", "type": "SELL", "ticker": "QQQ", "qty": 15, "price": 415.0, "currency": "USD", "fee": 15.0, "fxRateActual": 2.80},
        # Unmatched Sell on NVDA without prior BUY -> must NOT crash, must flag missingOpeningLot!
        {"id": "s2", "date": "2026-07-15", "type": "SELL", "ticker": "NVDA", "qty": 8, "price": 130.0, "currency": "USD", "fee": 8.0, "fxRateActual": 3.00},
    ]
    res = eng.match_closed_trades_fifo(txs)
    closed = res["closed_trades"]
    assert len(closed) == 3

    # Slice 1 (from Lot 1: 10 shares): buy_fee = $10, prorated sell_fee = (10/15)*$15 = $10 -> total feesUSD = $20
    c1 = closed[0]
    assert c1["ticker"] == "QQQ" and c1["qty"] == 10
    assert abs(c1["feesUSD"] - 20.0) < 0.01
    assert c1["pnlUSD"] > 0  # (4150 - 10) - (4000 + 10) = +$130 USD gain
    assert c1["pnlILS"] < 0  # 4140*2.80 (11,592) - 4010*3.30 (13,233) = -1,641 ILS loss!
    assert c1["fxReversal"] is True
    assert c1["fxReversalType"] == "USD_GAIN_ILS_LOSS"

    # Slice 2 (from Lot 2: 5 shares): buy_fee = $5, prorated sell_fee = (5/15)*$15 = $5 -> total feesUSD = $10
    c2 = closed[1]
    assert c2["ticker"] == "QQQ" and c2["qty"] == 5
    assert abs(c2["feesUSD"] - 10.0) < 0.01

    # Slice 3 (NVDA unmatched sell)
    c3 = closed[2]
    assert c3["ticker"] == "NVDA"
    assert c3["missingOpeningLot"] is True
    assert c3["warningHe"] == "חסרה שכבת קנייה פותחת"

    # Remaining open lot: 5 shares of QQQ from Lot 2
    open_lots = res["open_lots"]
    assert len(open_lots) == 1
    assert open_lots[0]["ticker"] == "QQQ" and open_lots[0]["qty"] == 5


def test_journal_metrics_zero_losses_profit_factor():
    txs = [
        {"id": "1", "date": "2026-02-01", "type": "BUY", "ticker": "SPY", "qty": 10, "price": 500.0, "currency": "USD", "fee": 5.0, "fxRateActual": 3.15},
        {"id": "2", "date": "2026-04-01", "type": "SELL", "ticker": "SPY", "qty": 10, "price": 560.0, "currency": "USD", "fee": 5.0, "fxRateActual": 3.20},
    ]
    res = eng.match_closed_trades_fifo(txs)
    m = res["metrics"]
    assert m["total_trades"] == 1
    assert m["wins_count"] == 1 and m["losses_count"] == 0
    assert m["win_rate_pct"] == 100.0
    assert m["profit_factor"] is None
    assert "∞" in m["profit_factor_display"]


# ==============================================================================
# 5. DETERMINISTIC 3-LESSONS ENGINE & ANONYMIZED MARKDOWN EXPORT TESTS
# ==============================================================================
def test_three_lessons_deterministic_and_anonymized_summary():
    demo_state = store.build_demo_2026_state()
    # Inject a private note to verify anonymized markdown never leaks personal notes
    demo_state["transactions"][0]["notes"] = "SECRET_ACCOUNT_998877_JOHN_DOE"
    report = eng.evaluate_portfolio_ytd_report(demo_state)

    lessons = report["lessons"]
    assert len(lessons) == 3
    rule_codes = {l["rule_code"] for l in lessons}
    # Demo state deterministically triggers real behavioral/friction rules with linked trade IDs
    assert len(rule_codes) == 3
    for les in lessons:
        assert isinstance(les["trade_ids"], list) and len(les["trade_ids"]) >= 1
        assert les["impact_ils"] > 0

    md = report["anonymized_markdown"]
    assert "SECRET_ACCOUNT_998877_JOHN_DOE" not in md
    assert "TWR" in md and "FIFO" in md


# ==============================================================================
# 6. ISRAELI BANK INGESTION (CP1255 CSV, HTML-DISGUISED .XLS, BIFF8, DEDUP, DEMO)
# ==============================================================================
def test_cp1255_hebrew_csv_and_sha256_deduplication():
    csv_he = (
        "חשבון ניירות ערך - בנק לאומי\n"
        "תאריך הפקה: 25/12/2026\n"
        'תאריך ביצוע,סוג פעולה,סימול,כמות,שער ביצוע,מטבע,עמלה,תמורה בש"ח\n'
        "15/01/2026,קנייה,SPY,10,550.00,USD,8.00,17565.00\n"
        "20/06/2026,הפקדה,,1,25000.00,ש״ח,0.00,25000.00\n"
        "10/11/2026,מכירה,SPY,10,605.00,USD,8.00,19880.00\n"
    )
    raw_cp1255 = csv_he.encode("cp1255")

    parsed = store.parse_uploaded_table("leumi_2026.csv", raw_cp1255, encoding_pref="auto")
    assert parsed["detected_format"] == "csv"
    assert parsed["detected_encoding"] == "windows-1255"
    assert parsed["total_rows"] == 3
    mapping = parsed["suggested_mapping"]
    assert mapping["date"] == "תאריך ביצוע"
    assert mapping["type"] == "סוג פעולה"

    first_pass = store.map_and_deduplicate_rows(parsed["all_rows"], mapping, existing_transactions=[])
    assert len(first_pass["new_transactions"]) == 3
    assert len(first_pass["duplicate_transactions"]) == 0
    types = [t["type"] for t in first_pass["new_transactions"]]
    assert types == ["BUY", "DEPOSIT", "SELL"]

    # Net external cash flow must count ONLY the 25,000 ILS deposit (excluding BUY & SELL)
    cf = eng.compute_net_cashflow(first_pass["new_transactions"])
    assert cf["net_cashflow_ils"] == 25_000.00

    # Re-importing the exact same file must detect all 3 as SHA-256 duplicates
    second_pass = store.map_and_deduplicate_rows(
        parsed["all_rows"], mapping, existing_transactions=first_pass["new_transactions"]
    )
    assert len(second_pass["new_transactions"]) == 0
    assert len(second_pass["duplicate_transactions"]) == 3


def test_bank_leumi_html_disguised_xls_and_biff8_guard():
    html_xls = """
    <html>
    <head><meta http-equiv="Content-Type" content="text/html; charset=windows-1255"></head>
    <body>
      <table><tr><td>שם לקוח: ישראל ישראלי</td></tr></table>
      <table>
        <tr><th>תאריך ביצוע</th><th>סוג פעולה</th><th>נייר</th><th>כמות</th><th>שער ביצוע</th><th>עמלה</th><th>תמורה בש"ח</th></tr>
        <tr><td>05/02/2026</td><td>קניה</td><td>QQQ</td><td>5</td><td>480.50</td><td>12.00</td><td>7710.00</td></tr>
        <tr><td>19/08/2026</td><td>דיבידנד</td><td>QQQ</td><td>5</td><td>0.65</td><td>0.81</td><td>7.26</td></tr>
      </table>
    </body>
    </html>
    """.encode("cp1255")

    parsed = store.parse_uploaded_table("LeumiTrade_Export.xls", html_xls, encoding_pref="auto")
    assert parsed["detected_format"] == "html-xls"
    assert parsed["total_rows"] == 2
    mapped = store.map_and_deduplicate_rows(parsed["all_rows"], parsed["suggested_mapping"], [])
    assert len(mapped["new_transactions"]) == 2
    assert mapped["new_transactions"][0]["type"] == "BUY"
    assert mapped["new_transactions"][1]["type"] == "DIVIDEND"

    # Binary BIFF8 OLE2 .xls must raise a clean Hebrew ValueError
    biff8_bytes = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
    try:
        store.parse_uploaded_table("legacy_biff8.xls", biff8_bytes)
        raise AssertionError("Expected ValueError for binary BIFF8 .xls")
    except ValueError as exc:
        assert ".xlsx" in str(exc)


def test_minimal_ooxml_xlsx_parsing_and_demo_isolation():
    # Build a minimal valid .xlsx (OOXML ZIP) in memory so test works with or without openpyxl installed
    buf_path = tempfile.mktemp(suffix=".xlsx")
    try:
        with zipfile.ZipFile(buf_path, "w") as zf:
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>",
            )
            zf.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1"><c r="A1" t="inlineStr"><is><t>תאריך ביצוע</t></is></c><c r="B1" t="inlineStr"><is><t>סוג פעולה</t></is></c><c r="C1" t="inlineStr"><is><t>סימול</t></is></c><c r="D1" t="inlineStr"><is><t>כמות</t></is></c><c r="E1" t="inlineStr"><is><t>שער ביצוע</t></is></c></row>'
                '<row r="2"><c r="A2" t="inlineStr"><is><t>2026-03-10</t></is></c><c r="B2" t="inlineStr"><is><t>קנייה</t></is></c><c r="C2" t="inlineStr"><is><t>IBIT</t></is></c><c r="D2"><v>50</v></c><c r="E2"><v>58.25</v></c></row>'
                "</sheetData></worksheet>",
            )
        with open(buf_path, "rb") as f:
            xlsx_bytes = f.read()

        parsed = store.parse_uploaded_table("bank_export.xlsx", xlsx_bytes)
        assert parsed["detected_format"] == "xlsx"
        assert parsed["total_rows"] == 1
        assert parsed["all_rows"][0]["סימול"] == "IBIT"
    finally:
        if os.path.exists(buf_path):
            os.remove(buf_path)

    # Verify Demo Mode never overwrites or pollutes Real User Data
    tmp_dir = tempfile.mkdtemp(prefix="pytd_iso_")
    old_env = os.environ.get("TRADING_MATRIX_DATA_DIR")
    os.environ["TRADING_MATRIX_DATA_DIR"] = tmp_dir
    try:
        store.set_demo_mode(False)
        real_initial = store.load_active_state()
        assert real_initial["demo_mode"] is False
        assert len(real_initial["transactions"]) == 0

        demo_st = store.set_demo_mode(True)
        assert demo_st["demo_mode"] is True
        assert len(demo_st["transactions"]) > 5

        restored_real = store.set_demo_mode(False)
        assert restored_real["demo_mode"] is False
        assert len(restored_real["transactions"]) == 0
    finally:
        if old_env is None:
            os.environ.pop("TRADING_MATRIX_DATA_DIR", None)
        else:
            os.environ["TRADING_MATRIX_DATA_DIR"] = old_env
        shutil.rmtree(tmp_dir, ignore_errors=True)
