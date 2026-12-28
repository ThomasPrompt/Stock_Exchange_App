"""
Isolated HTTP REST Router for /api/portfolio-ytd/*
==================================================
Handles all GET and POST endpoints for the Portfolio YTD, Bank Reconciliation &
FIFO Trade Journal tab while keeping dashboard/server.py clean and untouched.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any, Dict, List

from portfolio_ytd_engine import evaluate_portfolio_ytd_report, format_iso_date, safe_num
from portfolio_ytd_store import (
    clear_real_data,
    compute_tx_dedup_hash,
    export_backup_json,
    import_backup_json,
    load_active_state,
    map_and_deduplicate_rows,
    parse_uploaded_table,
    save_active_state,
    set_demo_mode,
)


def _build_full_response(
    state: Dict[str, Any],
    start_date: str = "",
    end_date: str = "",
) -> Dict[str, Any]:
    report = evaluate_portfolio_ytd_report(
        state,
        start_date=start_date or None,
        end_date=end_date or None,
    )
    return {
        "success": True,
        "state": state,
        "report": report,
    }


def handle_portfolio_ytd_get(handler: Any, path: str, query: Dict[str, List[str]]) -> None:
    try:
        if path == "/api/portfolio-ytd/state":
            start_d = (query.get("start") or [""])[0].strip()
            end_d = (query.get("end") or [""])[0].strip()
            st = load_active_state()
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/backup/export":
            handler.send_json_response(200, export_backup_json())
            return

        handler.send_json_response(404, {"error": f"Unknown endpoint: {path}"})
    except Exception as exc:
        handler.send_json_response(500, {"error": str(exc)})


def handle_portfolio_ytd_post(handler: Any, path: str) -> None:
    content_length = int(handler.headers.get("Content-Length", 0))
    raw_body = handler.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
    try:
        body = json.loads(raw_body) if raw_body.strip() else {}
    except Exception:
        handler.send_json_response(400, {"error": "גוף הבקשה אינו JSON תקין."})
        return

    start_d = str(body.get("_periodStart") or "").strip()
    end_d = str(body.get("_periodEnd") or "").strip()

    try:
        if path == "/api/portfolio-ytd/demo":
            enabled = bool(body.get("enabled", False))
            st = set_demo_mode(enabled)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/clear":
            st = clear_real_data()
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/backup/import":
            backup_obj = body.get("backup") if isinstance(body.get("backup"), dict) else body
            st = import_backup_json(backup_obj)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/bank-summary":
            st = load_active_state()
            curr = dict(st.get("bank_summary") or {})
            for key in (
                "bankStartDate",
                "bankEndDate",
            ):
                if key in body and format_iso_date(body[key]):
                    curr[key] = format_iso_date(body[key])
            for num_key in ("bankV0_ILS", "bankNetFlow_ILS", "bankProfit_ILS", "bankV1_ILS", "bankTwrILS", "fxStart", "fxEnd"):
                if num_key in body:
                    curr[num_key] = safe_num(body[num_key], 0.0)
            if "is100PctUSD" in body:
                curr["is100PctUSD"] = bool(body["is100PctUSD"])
            if "fxSource" in body:
                curr["fxSource"] = str(body["fxSource"] or "boi").strip().lower()
            st["bank_summary"] = curr
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/transactions/upsert":
            st = load_active_state()
            txs = list(st.get("transactions") or [])
            d_iso = format_iso_date(body.get("date"))
            if not d_iso:
                handler.send_json_response(400, {"error": "תאריך העסקה חסר או אינו תקין."})
                return

            tx_id = str(body.get("id") or "").strip() or f"tx-{int(time.time() * 1000)}"
            tx_type = str(body.get("type") or "BUY").strip().upper()
            ticker = str(body.get("ticker") or "").strip().upper()
            qty = abs(safe_num(body.get("qty"), 0.0))
            price = abs(safe_num(body.get("price"), 0.0))
            ccy = str(body.get("currency") or "USD").strip().upper()
            fee = abs(safe_num(body.get("fee"), 0.0))
            fx_act = safe_num(body.get("fxRateActual"), 0.0)
            cf_ils = safe_num(body.get("cashflowILS"), 0.0)
            notes = str(body.get("notes") or "").strip()

            item = {
                "id": tx_id,
                "date": d_iso,
                "type": tx_type,
                "ticker": ticker,
                "qty": round(qty, 6),
                "price": round(price, 4),
                "currency": "ILS" if ccy == "ILS" else "USD",
                "fee": round(fee, 2),
                "fxRateActual": round(fx_act, 4) if fx_act > 0 else None,
                "cashflowILS": round(cf_ils, 2) if abs(cf_ils) > 0 else None,
                "notes": notes,
            }
            item["dedupHash"] = compute_tx_dedup_hash(item)

            replaced = False
            for idx, existing in enumerate(txs):
                if str(existing.get("id")) == tx_id:
                    txs[idx] = item
                    replaced = True
                    break
            if not replaced:
                txs.append(item)
            txs.sort(key=lambda x: x.get("date") or "")
            st["transactions"] = txs
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/transactions/delete":
            st = load_active_state()
            tx_id = str(body.get("id") or "").strip()
            st["transactions"] = [t for t in (st.get("transactions") or []) if str(t.get("id")) != tx_id]
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/snapshots/upsert":
            st = load_active_state()
            snaps = list(st.get("snapshots") or [])
            d_iso = format_iso_date(body.get("date"))
            if not d_iso:
                handler.send_json_response(400, {"error": "תאריך צילום השווי אינו תקין."})
                return
            sn_id = str(body.get("id") or "").strip() or f"sn-{int(time.time() * 1000)}"
            ticker = str(body.get("ticker") or "PORTFOLIO").strip().upper() or "PORTFOLIO"
            qty = abs(safe_num(body.get("qty"), 1.0))
            mkt_usd = abs(safe_num(body.get("marketPriceUSD"), 0.0))
            fx_r = abs(safe_num(body.get("fxRate"), 0.0))
            tot_ils = abs(safe_num(body.get("totalILS"), 0.0))
            tot_usd = abs(safe_num(body.get("totalUSD"), 0.0))

            item = {
                "id": sn_id,
                "date": d_iso,
                "ticker": ticker,
                "qty": round(qty, 6),
                "marketPriceUSD": round(mkt_usd, 4),
                "fxRate": round(fx_r, 4) if fx_r > 0 else None,
                "totalUSD": round(tot_usd, 2) if tot_usd > 0 else None,
                "totalILS": round(tot_ils, 2) if tot_ils > 0 else None,
            }
            replaced = False
            for idx, ex in enumerate(snaps):
                if str(ex.get("id")) == sn_id:
                    snaps[idx] = item
                    replaced = True
                    break
            if not replaced:
                snaps.append(item)
            snaps.sort(key=lambda x: (x.get("date") or "", x.get("ticker") or ""))
            st["snapshots"] = snaps
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/snapshots/delete":
            st = load_active_state()
            sn_id = str(body.get("id") or "").strip()
            st["snapshots"] = [s for s in (st.get("snapshots") or []) if str(s.get("id")) != sn_id]
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/fx/upsert":
            st = load_active_state()
            fx_list = list(st.get("fx_rates") or [])
            by_date = {r["date"]: dict(r) for r in fx_list if r.get("date")}

            # Support either single FX entry or CSV batch upload
            if body.get("content_base64"):
                raw_b = base64.b64decode(body["content_base64"])
                parsed = parse_uploaded_table(str(body.get("filename") or "fx.csv"), raw_b, str(body.get("encoding") or "auto"))
                hdrs = parsed["headers"]
                d_col = next((h for h in hdrs if "תאריך" in h or "date" in h.lower()), hdrs[0] if hdrs else "")
                r_col = next((h for h in hdrs if h != d_col and ("יציג" in h or "שער" in h or "rate" in h.lower() or "boi" in h.lower())), hdrs[1] if len(hdrs) > 1 else "")
                b_col = next((h for h in hdrs if h not in (d_col, r_col) and ("בנק" in h or "המרה" in h or "bank" in h.lower())), "")
                for row in parsed["all_rows"]:
                    d_iso = format_iso_date(row.get(d_col))
                    r_val = safe_num(row.get(r_col), 0.0)
                    b_val = safe_num(row.get(b_col), 0.0) if b_col else 0.0
                    if d_iso and r_val > 0:
                        existing = by_date.get(d_iso, {"date": d_iso, "boiRate": r_val, "marketCloseRate": r_val, "bankRate": None})
                        existing["boiRate"] = round(r_val, 4)
                        if b_val > 0:
                            existing["bankRate"] = round(b_val, 4)
                        by_date[d_iso] = existing
            else:
                d_iso = format_iso_date(body.get("date"))
                boi_r = safe_num(body.get("boiRate"), 0.0)
                mkt_r = safe_num(body.get("marketCloseRate"), 0.0)
                bank_r = safe_num(body.get("bankRate"), 0.0)
                if not d_iso or (boi_r <= 0 and mkt_r <= 0):
                    handler.send_json_response(400, {"error": "נא להזין תאריך ושער USD/ILS חיובי."})
                    return
                by_date[d_iso] = {
                    "date": d_iso,
                    "boiRate": round(boi_r if boi_r > 0 else mkt_r, 4),
                    "marketCloseRate": round(mkt_r if mkt_r > 0 else boi_r, 4),
                    "bankRate": round(bank_r, 4) if bank_r > 0 else None,
                }

            st["fx_rates"] = [by_date[k] for k in sorted(by_date.keys())]
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/fx/delete":
            st = load_active_state()
            d_iso = format_iso_date(body.get("date"))
            st["fx_rates"] = [r for r in (st.get("fx_rates") or []) if r.get("date") != d_iso]
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        if path == "/api/portfolio-ytd/import/parse":
            b64 = str(body.get("content_base64") or "").strip()
            if not b64:
                handler.send_json_response(400, {"error": "לא התקבל תוכן קובץ לפענוח."})
                return
            raw_bytes = base64.b64decode(b64)
            fname = str(body.get("filename") or "upload.csv")
            enc = str(body.get("encoding") or "auto")
            parsed = parse_uploaded_table(fname, raw_bytes, encoding_pref=enc)
            st = load_active_state()
            handler.send_json_response(
                200,
                {
                    "success": True,
                    **parsed,
                    "saved_presets": st.get("mapping_presets") or {},
                },
            )
            return

        if path == "/api/portfolio-ytd/import/preview-commit":
            st = load_active_state()
            rows = body.get("rows") or []
            mapping = body.get("mapping") or {}
            commit = bool(body.get("commit", False))
            preset_name = str(body.get("save_preset_name") or "").strip()
            default_ccy = str(body.get("default_currency") or "USD").upper()

            if preset_name:
                presets = dict(st.get("mapping_presets") or {})
                presets[preset_name] = mapping
                st["mapping_presets"] = presets

            res = map_and_deduplicate_rows(
                raw_rows=rows,
                column_mapping=mapping,
                existing_transactions=st.get("transactions") or [],
                default_currency=default_ccy,
            )

            if commit:
                merged_txs = list(st.get("transactions") or []) + res["new_transactions"]
                merged_txs.sort(key=lambda x: x.get("date") or "")
                st["transactions"] = merged_txs
                st = save_active_state(st)
                full = _build_full_response(st, start_d, end_d)
                handler.send_json_response(
                    200,
                    {
                        **full,
                        "imported_count": len(res["new_transactions"]),
                        "duplicate_count": len(res["duplicate_transactions"]),
                        "skipped_rows": res["skipped_rows"],
                    },
                )
            else:
                if preset_name:
                    st = save_active_state(st)
                handler.send_json_response(
                    200,
                    {
                        "success": True,
                        "new_count": len(res["new_transactions"]),
                        "duplicate_count": len(res["duplicate_transactions"]),
                        "skipped_rows": res["skipped_rows"],
                        "new_preview": res["new_transactions"][:10],
                        "duplicates_preview": res["duplicate_transactions"][:10],
                    },
                )
            return

        if path == "/api/portfolio-ytd/settings":
            st = load_active_state()
            cfg = dict(st.get("settings") or {})
            if "defaultBankFxSpreadPct" in body:
                cfg["defaultBankFxSpreadPct"] = max(safe_num(body["defaultBankFxSpreadPct"], 0.0), 0.0)
            if "dateFormat" in body:
                cfg["dateFormat"] = str(body["dateFormat"] or "DD/MM/YYYY")
            if "fxSource" in body:
                cfg["fxSource"] = str(body["fxSource"] or "boi").lower()
            if isinstance(body.get("targetAllocations"), list):
                cleaned_targets = []
                for row in body["targetAllocations"]:
                    b_name = str(row.get("bucket") or "").strip()
                    if not b_name:
                        continue
                    raw_t = row.get("tickers") or []
                    if isinstance(raw_t, str):
                        t_list = [s.strip().upper() for s in raw_t.split(",") if s.strip()]
                    else:
                        t_list = [str(s).strip().upper() for s in raw_t if str(s).strip()]
                    cleaned_targets.append(
                        {
                            "bucket": b_name,
                            "tickers": t_list,
                            "targetPct": max(safe_num(row.get("targetPct"), 0.0), 0.0),
                        }
                    )
                cfg["targetAllocations"] = cleaned_targets
            st["settings"] = cfg
            st = save_active_state(st)
            handler.send_json_response(200, _build_full_response(st, start_d, end_d))
            return

        handler.send_json_response(404, {"error": f"Unknown endpoint: {path}"})
    except ValueError as val_err:
        handler.send_json_response(400, {"error": str(val_err)})
    except Exception as exc:
        handler.send_json_response(500, {"error": str(exc)})
