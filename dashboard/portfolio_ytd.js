/**
 * Portfolio YTD Performance, Bank Reconciliation & FIFO Trade Journal Client
 * ==========================================================================
 * 100% Local-First, RTL Hebrew, Offline Inline SVG Charts (Zero CDN Dependencies).
 */

(function () {
  "use strict";

  const PYTD = {
    initialized: false,
    activeSubTab: "overview",
    state: null,
    report: null,
    periodPreset: "2026_ytd",
    customStart: "2026-01-01",
    customEnd: "2026-12-24",
    tradeFilterMode: "all", // all | wins | losses | fx_reversal | missing_lot | lesson_ids
    lessonFilterIds: null,
    lessonFilterTitle: "",
    tradeSearch: "",
    tradeSortKey: "closeDate",
    tradeSortAsc: false,
    parsedUpload: null, // Holds /api/portfolio-ytd/import/parse output
    dedupPreview: null,
    editingTxId: null,
  };

  const ACTION_LABELS_HE = {
    BUY: "קנייה (BUY)",
    SELL: "מכירה (SELL)",
    DEPOSIT: "הפקדה (DEPOSIT)",
    WITHDRAW: "משיכה (WITHDRAW)",
    DIVIDEND: "דיבידנד (DIVIDEND)",
    FEE: "עמלה (FEE)",
    FX_CONVERT: "המרת מט״ח (FX)",
  };

  const CANONICAL_IMPORT_FIELDS = [
    { key: "date", label: "תאריך ביצוע *" },
    { key: "type", label: "סוג פעולה (קניה/מכירה/הפקדה)" },
    { key: "ticker", label: "סימול / נייר ערך" },
    { key: "qty", label: "כמות יחידות" },
    { key: "price", label: "שער / מחיר ביצוע" },
    { key: "currency", label: "מטבע (USD / ILS)" },
    { key: "fee", label: "עמלה" },
    { key: "fxRateActual", label: "שער מט״ח בפועל" },
    { key: "cashflowILS", label: "תמורה / סכום בש״ח" },
    { key: "notes", label: "פרטים / הערות" },
  ];

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtILS(val, signed = false) {
    const n = Number(val || 0);
    const sign = signed && n > 0 ? "+" : n < 0 ? "-" : "";
    return `${sign}₪${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtILSCompact(val, signed = false) {
    const n = Number(val || 0);
    const sign = signed && n > 0 ? "+" : n < 0 ? "-" : "";
    return `${sign}₪${Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  }

  function fmtUSD(val, signed = false) {
    const n = Number(val || 0);
    const sign = signed && n > 0 ? "+" : n < 0 ? "-" : "";
    return `${sign}$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtPct(val, digits = 2, signed = true) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "--";
    const n = Number(val);
    const sign = signed && n > 0 ? "+" : "";
    return `${sign}${n.toFixed(digits)}%`;
  }

  function fmtDateDisplay(isoStr) {
    if (!isoStr) return "--";
    const pref = (PYTD.state && PYTD.state.settings && PYTD.state.settings.dateFormat) || "DD/MM/YYYY";
    const parts = String(isoStr).split("-");
    if (parts.length === 3 && pref === "DD/MM/YYYY") {
      return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }
    return isoStr;
  }

  function notify(msg) {
    if (typeof window.showToastNotification === "function") {
      window.showToastNotification(msg);
    } else {
      console.info("[PortfolioYTD]", msg);
    }
  }

  function getActivePeriodParams() {
    if (PYTD.periodPreset === "2026_full") {
      return { start: "2026-01-01", end: "2026-12-31" };
    }
    if (PYTD.periodPreset === "custom") {
      return { start: PYTD.customStart || "2026-01-01", end: PYTD.customEnd || "2026-12-24" };
    }
    const bs = (PYTD.state && PYTD.state.bank_summary) || {};
    return {
      start: bs.bankStartDate || "2026-01-01",
      end: bs.bankEndDate || "2026-12-24",
    };
  }

  async function apiGet(path) {
    const res = await fetch(path);
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(path, payload = {}) {
    const p = getActivePeriodParams();
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({}, payload, { _periodStart: p.start, _periodEnd: p.end })),
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function initPortfolioYtdTab() {
    if (!PYTD.initialized) {
      PYTD.initialized = true;
      await refreshPortfolioYtdState();
    } else {
      renderAll();
    }
  }
  window.initPortfolioYtdTab = initPortfolioYtdTab;

  async function refreshPortfolioYtdState() {
    try {
      const p = getActivePeriodParams();
      const qs = `?start=${encodeURIComponent(p.start)}&end=${encodeURIComponent(p.end)}`;
      const res = await apiGet(`/api/portfolio-ytd/state${qs}`);
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
    } catch (err) {
      const root = document.getElementById("pytd-root");
      if (root) {
        root.innerHTML = `<div class="pytd-card"><div class="pytd-alert-box pytd-alert-red">שגיאה בטעינת מודול פיוס בנק ויומן YTD: ${escHtml(err.message)}</div></div>`;
      }
    }
  }

  function switchSubTab(subTabId) {
    PYTD.activeSubTab = subTabId;
    renderAll();
  }

  // ==========================================================================
  // 100% OFFLINE INLINE SVG CHARTS (ZERO EXTERNAL CDN)
  // ==========================================================================
  function renderFxAttributionSvg(fxAttr) {
    const items = [
      { label: "רווח מהנכס בדולר", val: Number(fxAttr.pureAssetILS || 0), color: "#38bdf8" },
      { label: "אפקט שער USD/ILS", val: Number(fxAttr.pureFxILS || 0), color: "#a855f7" },
      { label: "אפקט צולב (שער×רווח)", val: Number(fxAttr.crossILS || 0), color: "#f59e0b" },
      {
        label: "סה״כ שינוי בשקלים",
        val: Number(fxAttr.totalGainILS || 0),
        color: Number(fxAttr.totalGainILS || 0) >= 0 ? "#10b981" : "#ef4444",
      },
    ];

    const W = 560;
    const H = 265;
    const padTop = 34;
    const padBot = 54;
    const padSide = 36;
    const plotH = H - padTop - padBot;

    const maxPos = Math.max(100, ...items.map((i) => Math.max(i.val, 0)));
    const maxNeg = Math.max(0, ...items.map((i) => Math.max(-i.val, 0)));
    const span = maxPos + maxNeg || 100;
    const zeroY = padTop + (maxPos / span) * plotH;

    const colW = (W - padSide * 2) / items.length;
    const barW = Math.min(68, colW * 0.56);

    const barsSvg = items
      .map((item, idx) => {
        // RTL visual order: index 0 on the right, index 3 on the left
        const rtlIdx = items.length - 1 - idx;
        const cx = padSide + rtlIdx * colW + colW / 2;
        const barH = Math.max(Math.abs(item.val / span) * plotH, item.val !== 0 ? 3 : 1);
        const y = item.val >= 0 ? zeroY - barH : zeroY;
        const valLbl = fmtILSCompact(item.val, true);
        const lblY = item.val >= 0 ? Math.max(y - 8, 16) : Math.min(y + barH + 15, H - padBot + 14);

        return `
          <g>
            <title>${escHtml(item.label)}: ${escHtml(fmtILS(item.val, true))}</title>
            <rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="6" fill="${item.color}" fill-opacity="0.88" />
            <text x="${cx.toFixed(1)}" y="${lblY.toFixed(1)}" text-anchor="middle" fill="#f1f5f9" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="700" direction="ltr">${escHtml(valLbl)}</text>
            <text x="${cx.toFixed(1)}" y="${H - 20}" text-anchor="middle" fill="#cbd5e1" font-family="Heebo, sans-serif" font-size="12" font-weight="700">${escHtml(item.label)}</text>
          </g>
        `;
      })
      .join("");

    return `
      <div class="pytd-svg-box">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="תרשים ייחוס מט״ח שקל-דולר">
          <line x1="${padSide - 8}" y1="${zeroY.toFixed(1)}" x2="${W - padSide + 8}" y2="${zeroY.toFixed(1)}" stroke="#475569" stroke-width="1.4" stroke-dasharray="4 3" />
          <text x="${padSide - 10}" y="${(zeroY + 4).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-family="JetBrains Mono, monospace" font-size="10">0</text>
          ${barsSvg}
        </svg>
      </div>
    `;
  }

  function renderTimeseriesSvg(series) {
    if (!series || series.length < 2) {
      return `<div class="pytd-alert-box pytd-alert-amber">הוסף לפחות 2 צילומי שווי תקופתיים (או הזן סיכום בנק) כדי להציג עקומת שווי תיק מול הפקדות נטו.</div>`;
    }

    const W = 560;
    const H = 265;
    const padL = 74;
    const padR = 26;
    const padT = 26;
    const padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const allVals = [];
    series.forEach((p) => {
      allVals.push(Number(p.portfolio_ils || 0), Number(p.invested_basis_ils || 0));
    });
    const minV = Math.min(...allVals) * 0.96;
    const maxV = Math.max(...allVals) * 1.04 || 100;
    const spanV = Math.max(maxV - minV, 1);

    const xAt = (i) => padL + (i / (series.length - 1)) * plotW;
    const yAt = (v) => padT + (1 - (v - minV) / spanV) * plotH;

    const portPts = series.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.portfolio_ils).toFixed(1)}`);
    const basePts = series.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.invested_basis_ils).toFixed(1)}`);

    const areaPolygon = [...portPts, ...series.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.invested_basis_ils).toFixed(1)}`).reverse()].join(" ");

    const yTicks = [0, 0.5, 1].map((frac) => {
      const val = minV + frac * spanV;
      const y = yAt(val);
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#1f293d" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-family="JetBrains Mono, monospace" font-size="10.5" direction="ltr">${escHtml(fmtILSCompact(val))}</text>
      `;
    }).join("");

    const dots = series.map((p, i) => {
      const x = xAt(i);
      const yp = yAt(p.portfolio_ils);
      const yb = yAt(p.invested_basis_ils);
      const gap = Number(p.portfolio_ils || 0) - Number(p.invested_basis_ils || 0);
      const showLbl = i === 0 || i === series.length - 1 || series.length <= 6;
      return `
        <g>
          <title>${escHtml(fmtDateDisplay(p.date))} | שווי תיק: ${escHtml(fmtILS(p.portfolio_ils))} | הון מושקע: ${escHtml(fmtILS(p.invested_basis_ils))} | רווח מצטבר: ${escHtml(fmtILS(gap, true))}</title>
          <circle cx="${x.toFixed(1)}" cy="${yb.toFixed(1)}" r="3.5" fill="#f59e0b" />
          <circle cx="${x.toFixed(1)}" cy="${yp.toFixed(1)}" r="4.5" fill="#06b6d4" stroke="#0a0d14" stroke-width="1.5" />
          ${showLbl ? `<text x="${x.toFixed(1)}" y="${H - 18}" text-anchor="middle" fill="#cbd5e1" font-family="JetBrains Mono, monospace" font-size="10.5" direction="ltr">${escHtml(fmtDateDisplay(p.date))}</text>` : ""}
        </g>
      `;
    }).join("");

    return `
      <div class="pytd-svg-box">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="שווי תיק מול הון מושקע מצטבר">
          ${yTicks}
          <polygon points="${areaPolygon}" fill="#06b6d4" fill-opacity="0.13" />
          <polyline points="${basePts.join(" ")}" fill="none" stroke="#f59e0b" stroke-width="2.2" stroke-dasharray="6 4" />
          <polyline points="${portPts.join(" ")}" fill="none" stroke="#06b6d4" stroke-width="3" />
          ${dots}
          <g transform="translate(${padL + 8}, 14)">
            <rect x="0" y="-8" width="12" height="4" fill="#06b6d4" rx="2" />
            <text x="18" y="-3" fill="#e2e8f0" font-family="Heebo, sans-serif" font-size="11.5" font-weight="700" text-anchor="start" direction="ltr">שווי תיק (₪)</text>
            <rect x="125" y="-8" width="12" height="4" fill="#f59e0b" rx="2" />
            <text x="143" y="-3" fill="#cbd5e1" font-family="Heebo, sans-serif" font-size="11.5" text-anchor="start" direction="ltr">קרן + הפקדות נטו (₪)</text>
          </g>
        </svg>
      </div>
    `;
  }

  function renderAllocationChart(allocation) {
    const rows = (allocation && allocation.rows) || [];
    if (!rows.length) {
      return `<div class="pytd-alert-box pytd-alert-amber">לא הוגדרו יעדי הקצאת נכסים.</div>`;
    }

    const rowH = 54;
    const W = 560;
    const H = Math.max(rows.length * rowH + 38, 150);
    const labelRightX = W - 14;
    const barRightX = W - 175;
    const maxBarW = 275;

    const bars = rows.map((r, idx) => {
      const yTop = 26 + idx * rowH;
      const tW = Math.min(Math.max(Number(r.targetPct || 0), 0), 100) / 100 * maxBarW;
      const aW = Math.min(Math.max(Number(r.actualPct || 0), 0), 100) / 100 * maxBarW;
      const drift = Number(r.driftPct || 0);
      const driftStr = `${drift > 0 ? "+" : ""}${drift.toFixed(1)}%`;

      return `
        <g>
          <title>${escHtml(r.bucket)} | יעד: ${r.targetPct}% | בפועל: ${r.actualPct}% (${escHtml(fmtILS(r.actualILS))})</title>
          <text x="${labelRightX}" y="${yTop + 13}" text-anchor="end" fill="#f1f5f9" font-family="Heebo, sans-serif" font-size="12.5" font-weight="700">${escHtml(r.bucket)}</text>
          <text x="${labelRightX}" y="${yTop + 29}" text-anchor="end" fill="#94a3b8" font-family="JetBrains Mono, monospace" font-size="10.5" direction="ltr">${escHtml((r.tickers || []).slice(0, 3).join(", "))}</text>

          <!-- Target Bar (amber outline/fill) -->
          <rect x="${(barRightX - tW).toFixed(1)}" y="${yTop + 2}" width="${Math.max(tW, 2).toFixed(1)}" height="11" rx="4" fill="#f59e0b" fill-opacity="0.55" />
          <text x="${(barRightX - tW - 8).toFixed(1)}" y="${yTop + 11}" text-anchor="end" fill="#fde68a" font-family="JetBrains Mono, monospace" font-size="10.5" direction="ltr">יעד ${r.targetPct}%</text>

          <!-- Actual Bar (cyan/emerald) -->
          <rect x="${(barRightX - aW).toFixed(1)}" y="${yTop + 17}" width="${Math.max(aW, 2).toFixed(1)}" height="13" rx="4" fill="#10b981" />
          <text x="${(barRightX - aW - 8).toFixed(1)}" y="${yTop + 28}" text-anchor="end" fill="#6ee7b7" font-family="JetBrains Mono, monospace" font-size="11" font-weight="700" direction="ltr">בפועל ${r.actualPct}% (${driftStr})</text>
        </g>
      `;
    }).join("");

    return `
      <div class="pytd-svg-box">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="הקצאת יעד מול הקצאה בפועל">
          <line x1="${barRightX}" y1="16" x2="${barRightX}" y2="${H - 12}" stroke="#334155" stroke-width="1.5" />
          ${bars}
        </svg>
      </div>
    `;
  }

  // ==========================================================================
  // SUB-TAB 1: OVERVIEW, BANK RECONCILIATION & CHARTS
  // ==========================================================================
  function renderOverviewSubTab() {
    const r = PYTD.report;
    const b = r.bank_reconciliation;
    const k = r.kpis;
    const fx = r.fx_attribution;

    const reconRowsHtml = b.has_csv_comparison && b.reconciliation_rows.length
      ? `
        <div style="margin-top: 1rem;">
          <h4 style="font-size: 0.92rem; margin-bottom: 0.55rem; color: #e2e8f0;">🔍 טבלת פיוס: נתוני סיכום הבנק מול חישוב המערכת (CSV / יומן)</h4>
          <div class="pytd-table-wrap">
            <table class="pytd-table">
              <thead>
                <tr>
                  <th>סעיף מאזני</th>
                  <th class="num-col">סיכום בנק (₪)</th>
                  <th class="num-col">חישוב מערכת (₪)</th>
                  <th class="num-col">פער פיוס (₪)</th>
                  <th>סטטוס</th>
                </tr>
              </thead>
              <tbody>
                ${b.reconciliation_rows.map((row) => `
                  <tr>
                    <td><strong>${escHtml(row.label_he)}</strong></td>
                    <td class="num-col"><span class="pytd-num">${escHtml(fmtILS(row.bank_ils))}</span></td>
                    <td class="num-col"><span class="pytd-num">${escHtml(fmtILS(row.csv_ils))}</span></td>
                    <td class="num-col"><span class="pytd-num ${row.has_gap ? "pytd-warn" : "pytd-pos"}">${escHtml(fmtILS(row.diff_ils, true))}</span></td>
                    <td>${row.has_gap ? `<span class="pytd-badge pytd-badge-amber">פער פיוס</span>` : `<span class="pytd-badge pytd-badge-green">תואם ✓</span>`}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
          ${b.reconciliation_causes_he && b.reconciliation_causes_he.length ? `
            <div class="pytd-alert-box pytd-alert-amber" style="margin-top: 0.65rem;">
              <strong>סיבות נפוצות לפערי פיוס מול בנק ישראלי:</strong>
              <ul style="margin: 0.35rem 1.2rem 0 0;">
                ${b.reconciliation_causes_he.map((c) => `<li>${escHtml(c)}</li>`).join("")}
              </ul>
            </div>
          ` : ""}
        </div>
      `
      : "";

    return `
      <!-- Mode A: Bank Summary Quick Reconciliation -->
      <div class="pytd-card">
        <div class="pytd-card-header">
          <div>
            <h3>🏦 השוואה מול סיכום הבנק — שחזור TWR דולרי מדויק (מצב A)</h3>
            <p class="pytd-card-subtitle">הזן את 5 מספרי סיכום ה-YTD ממסך הבנק (למשל לאומי) כדי לחלץ מיד את התשואה הדולרית האמיתית לפני ייבוא עסקאות</p>
          </div>
          <span class="pytd-badge pytd-badge-cyan">${escHtml(b.accuracy_badge_he)}</span>
        </div>

        <div class="pytd-bank-grid">
          <div class="pytd-field">
            <label>תאריך התחלה בבנק</label>
            <input type="date" id="pytd-bank-start" class="pytd-input mono" value="${escHtml(b.bankStartDate)}">
          </div>
          <div class="pytd-field">
            <label>תאריך סיום בבנק</label>
            <input type="date" id="pytd-bank-end" class="pytd-input mono" value="${escHtml(b.bankEndDate)}">
          </div>
          <div class="pytd-field">
            <label>שווי לתחילת תקופה (₪)</label>
            <input type="number" step="0.01" id="pytd-bank-v0" class="pytd-input mono" value="${b.bankV0_ILS}">
          </div>
          <div class="pytd-field">
            <label>תזרים ניירות ערך (₪)</label>
            <input type="number" step="0.01" id="pytd-bank-flow" class="pytd-input mono" value="${b.bankNetFlow_ILS}">
          </div>
          <div class="pytd-field">
            <label>רווח בשקלים בבנק (₪)</label>
            <input type="number" step="0.01" id="pytd-bank-profit" class="pytd-input mono" value="${b.bankProfit_ILS}">
          </div>
          <div class="pytd-field">
            <label>שווי לסוף תקופה (₪)</label>
            <input type="number" step="0.01" id="pytd-bank-v1" class="pytd-input mono" value="${b.bankV1_ILS}">
          </div>
          <div class="pytd-field">
            <label>תשואת TWR שקלית בבנק (%)</label>
            <input type="number" step="0.0001" id="pytd-bank-twr" class="pytd-input mono" value="${b.bank_twr_ils_pct}">
          </div>
        </div>

        <div class="pytd-toolbar-row" style="padding-top: 0.35rem; border-top: 1px solid rgba(31,41,61,0.7);">
          <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 0.85rem;">
            <label style="display: inline-flex; align-items: center; gap: 0.4rem; font-size: 0.84rem; font-weight: 700; cursor: pointer;">
              <input type="checkbox" id="pytd-bank-100usd" ${b.is100PctUSD ? "checked" : ""}>
              <span>תיק 100% דולרי</span>
            </label>
            <div style="display: inline-flex; align-items: center; gap: 0.4rem;">
              <span style="font-size: 0.8rem; color: var(--text-secondary);">מקור שער USD/ILS:</span>
              <select id="pytd-bank-fx-source" class="pytd-select" style="width: auto;" onchange="window.PYTD_onFxSourceChange()">
                <option value="boi" ${b.fxSource === "boi" ? "selected" : ""}>שער יציג בנק ישראל (3.1900 ⬅️ 3.3090)</option>
                <option value="market_close" ${b.fxSource === "market_close" ? "selected" : ""}>שער סגירה שוק רציף (3.1856 ⬅️ 3.2994)</option>
                <option value="manual" ${b.fxSource === "manual" ? "selected" : ""}>הזנה ידנית</option>
              </select>
            </div>
            <div style="display: inline-flex; align-items: center; gap: 0.35rem;">
              <span style="font-size: 0.78rem; color: var(--text-secondary);">FX פתיחה:</span>
              <input type="number" step="0.0001" id="pytd-bank-fx0" class="pytd-input mono" style="width: 92px;" value="${b.fxStart}">
              <span style="font-size: 0.78rem; color: var(--text-secondary);">FX סיום:</span>
              <input type="number" step="0.0001" id="pytd-bank-fx1" class="pytd-input mono" style="width: 92px;" value="${b.fxEnd}">
            </div>
          </div>
          <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_saveBankSummary()">💾 חשב ושמור פיוס בנק</button>
        </div>

        ${b.usd_only_warning_he ? `<div class="pytd-alert-box pytd-alert-amber">⚠️ ${escHtml(b.usd_only_warning_he)}</div>` : ""}
        ${b.identity_warning_he ? `<div class="pytd-alert-box pytd-alert-red">🚨 ${escHtml(b.identity_warning_he)}</div>` : (b.has_bank_input ? `<div class="pytd-alert-box pytd-alert-green">✅ בדיקת זהות מאזנית תקינה: <span class="pytd-num">V1 = V0 + Flow + Profit</span> (הפרש: <span class="pytd-num">${escHtml(fmtILS(b.identity_delta_ils, true))}</span>)</div>` : "")}

        <div class="pytd-bank-results-strip">
          <div>
            <div class="pytd-bank-stat-lbl">תשואת TWR דולרית משוחזרת (מצטברת לתקופה)</div>
            <div class="pytd-bank-stat-val"><span class="pytd-num ${b.derived_twr_usd_pct >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtPct(b.derived_twr_usd_pct, 2))}</span></div>
            <div class="pytd-bank-stat-sub">מוצגת מצטברת תחילה (${r.period.days} ימים) • מונח שנתי אופציונלי: <span class="pytd-num">${escHtml(fmtPct(b.annualized_twr_usd_pct, 2))}</span></div>
          </div>
          <div>
            <div class="pytd-bank-stat-lbl">תשואת TWR שקלית מדווחת בבנק (מצטברת)</div>
            <div class="pytd-bank-stat-val"><span class="pytd-num ${b.bank_twr_ils_pct >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtPct(b.bank_twr_ils_pct, 2))}</span></div>
            <div class="pytd-bank-stat-sub">מונח שנתי אופציונלי: <span class="pytd-num">${escHtml(fmtPct(b.annualized_twr_ils_pct, 2))}</span></div>
          </div>
          <div>
            <div class="pytd-bank-stat-lbl">שינוי שער הדולר/שקל בתקופה (rFX)</div>
            <div class="pytd-bank-stat-val"><span class="pytd-num ${b.r_fx_pct >= 0 ? "pytd-cyan" : "pytd-purple"}">${escHtml(fmtPct(b.r_fx_pct, 2))}</span></div>
            <div class="pytd-bank-stat-sub">שער התחלה <span class="pytd-num">${b.fxStart.toFixed(4)}</span> ⬅️ סיום <span class="pytd-num">${b.fxEnd.toFixed(4)}</span></div>
          </div>
        </div>

        ${reconRowsHtml}
      </div>

      <!-- 5 KPI Cards -->
      <div class="pytd-kpi-grid">
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">1. שווי תיק בסוף תקופה</div>
          <div class="pytd-kpi-main"><span class="pytd-num">${escHtml(fmtILS(k.ending_value_ils))}</span></div>
          <div class="pytd-kpi-sub">שווי דולרי משוערך: <span class="pytd-num">${escHtml(fmtUSD(k.ending_value_usd))}</span></div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">2. הפקדות נטו לתיק (חיצוני)</div>
          <div class="pytd-kpi-main"><span class="pytd-num">${escHtml(fmtILS(k.net_deposits_ils, true))}</span></div>
          <div class="pytd-kpi-sub">הפקדות פחות משיכות בלבד (ללא קניות/דיבידנד) • <span class="pytd-num">${escHtml(fmtUSD(k.net_deposits_usd, true))}</span></div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">3. תשואה דולרית מול שקלית</div>
          <div class="pytd-kpi-main">
            <span class="pytd-num ${k.twr_usd_pct >= 0 ? "pytd-pos" : "pytd-neg"}">USD ${escHtml(fmtPct(k.twr_usd_pct))}</span>
            <span style="color:#475569;"> | </span>
            <span class="pytd-num ${k.twr_ils_pct >= 0 ? "pytd-cyan" : "pytd-neg"}">ILS ${escHtml(fmtPct(k.twr_ils_pct))}</span>
          </div>
          <div class="pytd-kpi-sub">
            ${escHtml(k.twr_method_badge)}<br>
            ${k.xirr_usd_pct !== null ? `MWR תקופתי: <span class="pytd-num">USD ${fmtPct(k.period_mwr_usd_pct)} / ILS ${fmtPct(k.period_mwr_ils_pct)}</span> (XIRR שנתי: <span class="pytd-num">${fmtPct(k.xirr_usd_pct)} / ${fmtPct(k.xirr_ils_pct)}</span>)` : "יובאו תנועות לחישוב XIRR"}
          </div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">4. תרומת שער הדולר/שקל</div>
          <div class="pytd-kpi-main"><span class="pytd-num ${k.fx_contribution_ils >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtILS(k.fx_contribution_ils, true))}</span></div>
          <div class="pytd-kpi-sub">
            שינוי שער בתקופה: <span class="pytd-num">${escHtml(fmtPct(k.fx_rate_change_pct))}</span>
            ${fx.residual_fx_xirr_pct !== null && fx.residual_fx_xirr_pct !== undefined ? ` • פקטור מט״ח משוקלל (XIRR): <span class="pytd-num">${fmtPct(fx.residual_fx_xirr_pct)}</span>` : ""}
          </div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">5. טריידים סגורים ושחיקת עמלות</div>
          <div class="pytd-kpi-main"><span class="pytd-num ${k.closed_pnl_ils >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtILS(k.closed_pnl_ils, true))}</span></div>
          <div class="pytd-kpi-sub">ב-USD: <span class="pytd-num">${escHtml(fmtUSD(k.closed_pnl_usd, true))}</span> • עמלות ומרווח מט״ח: <span class="pytd-num">${escHtml(fmtILS(k.total_fees_and_spread_ils))}</span> (<span class="pytd-num">${k.fee_drag_pct.toFixed(1)}%</span>)</div>
        </div>
      </div>

      <!-- Charts Row 1: FX Attribution & Portfolio Value vs Net Deposits -->
      <div class="pytd-charts-grid">
        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>📊 פירוק רווח שקלי: נכס דולרי מול אפקט מט״ח</h3>
              <p class="pytd-card-subtitle">זהות כפלית מדויקת: <span class="pytd-num">Pure Asset + Pure FX + Cross = ${escHtml(fmtILS(fx.totalGainILS, true))}</span></p>
            </div>
          </div>
          ${renderFxAttributionSvg(fx)}
        </div>

        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>📈 שווי תיק בפועל מול הון מושקע מצטבר (₪)</h3>
              <p class="pytd-card-subtitle">המרווח המוצלל מייצג את הרווח השקלי המצטבר מעבר לקרן הפתיחה וההפקדות נטו</p>
            </div>
          </div>
          ${renderTimeseriesSvg(r.timeseries)}
        </div>
      </div>

      <!-- Chart Row 2: Target vs Actual Allocation -->
      <div class="pytd-card">
        <div class="pytd-card-header">
          <div>
            <h3>🎯 הקצאת נכסים: יעד אסטרטגי מול אחזקה בפועל</h3>
            <p class="pytd-card-subtitle">ניתן לערוך את משקלי היעד בלשונית 'הגדרות וסיכום מס'</p>
          </div>
          <button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_switchSubTab('settings')">⚙️ ערוך משקלי יעד</button>
        </div>
        ${renderAllocationChart(r.allocation)}
      </div>
    `;
  }

  // ==========================================================================
  // SUB-TAB 2: FIFO TRADE JOURNAL & 3 DETERMINISTIC LESSONS
  // ==========================================================================
  function getFilteredSortedTrades() {
    const all = ((PYTD.report && PYTD.report.journal && PYTD.report.journal.closed_trades) || []).slice();
    const q = (PYTD.tradeSearch || "").trim().toUpperCase();

    const filtered = all.filter((t) => {
      if (q && !String(t.ticker || "").toUpperCase().includes(q)) return false;
      if (PYTD.tradeFilterMode === "wins") return !t.missingOpeningLot && t.pnlILS > 0;
      if (PYTD.tradeFilterMode === "losses") return !t.missingOpeningLot && t.pnlILS < 0;
      if (PYTD.tradeFilterMode === "fx_reversal") return Boolean(t.fxReversal);
      if (PYTD.tradeFilterMode === "missing_lot") return Boolean(t.missingOpeningLot);
      if (PYTD.tradeFilterMode === "lesson_ids" && Array.isArray(PYTD.lessonFilterIds)) {
        return PYTD.lessonFilterIds.includes(t.id);
      }
      return true;
    });

    const k = PYTD.tradeSortKey || "closeDate";
    const dir = PYTD.tradeSortAsc ? 1 : -1;
    filtered.sort((a, b) => {
      const va = a[k];
      const vb = b[k];
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * dir;
      return String(va || "").localeCompare(String(vb || "")) * dir;
    });
    return filtered;
  }

  function renderJournalSubTab() {
    const jm = PYTD.report.journal.metrics;
    const lessons = PYTD.report.lessons || [];
    const rows = getFilteredSortedTrades();

    const lessonsHtml = lessons.length
      ? `
        <div class="pytd-lessons-grid">
          ${lessons.map((les, idx) => `
            <div class="pytd-lesson-card sev-${escHtml(les.severity || "cyan")}">
              <div>
                <div style="display:flex; justify-content:space-between; align-items:center; gap:0.4rem; margin-bottom:0.45rem;">
                  <span class="pytd-badge pytd-badge-${escHtml(les.severity === "red" ? "red" : les.severity === "purple" ? "purple" : les.severity === "green" ? "green" : "amber")}">לקח #${idx + 1} • ${escHtml(les.badge_he)}</span>
                </div>
                <div class="pytd-lesson-title">${escHtml(les.title_he)}</div>
                <p class="pytd-lesson-body" style="margin-top:0.4rem;">${escHtml(les.body_he)}</p>
              </div>
              <div>
                <button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_filterByLessonIdx(${idx})">
                  🔍 סנן ${les.trade_ids ? les.trade_ids.length : 0} עסקאות קשורות בטבלה
                </button>
              </div>
            </div>
          `).join("")}
        </div>
      `
      : `<div class="pytd-alert-box pytd-alert-amber">אין עדיין טריידים סגורים (FIFO) בתקופה זו להפקת 3 לקחים כמותיים. ניתן לייבא CSV/XLSX או לטעון נתוני דוגמה.</div>`;

    return `
      <div class="pytd-toolbar-row">
        <div>
          <h3 style="font-size:1.1rem; font-weight:800;">📓 יומן טריידים סגורים (FIFO) ו-3 לקחים מבוססי-נתונים</h3>
          <p class="pytd-card-subtitle">חישוב שכבות קנייה FIFO אוטומטי עם פיצול עמלות יחסי וזיהוי היפוכי דולר/שקל</p>
        </div>
        <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_copyAnonymizedMarkdown()">
          📋 העתק סיכום מואנם ל-AI
        </button>
      </div>

      <!-- Journal KPI Strip -->
      <div class="pytd-kpi-grid">
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">אחוז הצלחה (Win Rate)</div>
          <div class="pytd-kpi-main"><span class="pytd-num">${jm.win_rate_pct.toFixed(1)}%</span></div>
          <div class="pytd-kpi-sub">${jm.wins_count} מנצחות / ${jm.losses_count} מפסידות (ב-USD: <span class="pytd-num">${jm.win_rate_usd_pct.toFixed(1)}%</span>)</div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">רווח ממוצע מול הפסד ממוצע</div>
          <div class="pytd-kpi-main"><span class="pytd-num pytd-pos">${escHtml(fmtILSCompact(jm.avg_win_ils, true))}</span> / <span class="pytd-num pytd-neg">-${escHtml(fmtILSCompact(jm.avg_loss_ils))}</span></div>
          <div class="pytd-kpi-sub">יחס סיכוי/סיכון בפועל (R/R): <span class="pytd-num">${escHtml(jm.risk_reward_display)}</span></div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">מכפיל רווח (Profit Factor)</div>
          <div class="pytd-kpi-main"><span class="pytd-num">${escHtml(jm.profit_factor_display)}</span></div>
          <div class="pytd-kpi-sub">סך רווחים חלקי סך הפסדים בש״ח</div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">תוחלת נטו לטרייד (Expectancy)</div>
          <div class="pytd-kpi-main"><span class="pytd-num ${jm.expectancy_ils >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtILS(jm.expectancy_ils, true))}</span></div>
          <div class="pytd-kpi-sub">תוחלת דולרית לטרייד: <span class="pytd-num">${escHtml(fmtUSD(jm.expectancy_usd, true))}</span></div>
        </div>
        <div class="pytd-kpi-card">
          <div class="pytd-kpi-title">עמלות + מרווח מט״ח (Fee Drag)</div>
          <div class="pytd-kpi-main"><span class="pytd-num pytd-warn">${jm.fee_drag_pct.toFixed(1)}%</span></div>
          <div class="pytd-kpi-sub">סה״כ <span class="pytd-num">${escHtml(fmtILS(jm.total_fees_and_spread_ils))}</span> מתוך הרווח הגולמי</div>
        </div>
      </div>

      <!-- 3 Lessons -->
      ${lessonsHtml}

      <!-- Closed Trades Table -->
      <div class="pytd-card">
        <div class="pytd-toolbar-row" style="margin-bottom: 0.85rem;">
          <div class="pytd-filter-pills">
            <button type="button" class="pytd-pill ${PYTD.tradeFilterMode === "all" ? "active" : ""}" onclick="window.PYTD_setTradeFilter('all')">הכל (${PYTD.report.journal.closed_trades.length})</button>
            <button type="button" class="pytd-pill ${PYTD.tradeFilterMode === "wins" ? "active" : ""}" onclick="window.PYTD_setTradeFilter('wins')">מרוויחות ב-₪ (${jm.wins_count})</button>
            <button type="button" class="pytd-pill ${PYTD.tradeFilterMode === "losses" ? "active" : ""}" onclick="window.PYTD_setTradeFilter('losses')">מפסידות ב-₪ (${jm.losses_count})</button>
            <button type="button" class="pytd-pill ${PYTD.tradeFilterMode === "fx_reversal" ? "active" : ""}" onclick="window.PYTD_setTradeFilter('fx_reversal')">⚡ היפוך מט״ח (${jm.fx_reversals_count})</button>
            ${jm.unmatched_sells_count > 0 ? `<button type="button" class="pytd-pill ${PYTD.tradeFilterMode === "missing_lot" ? "active" : ""}" onclick="window.PYTD_setTradeFilter('missing_lot')">⚠️ חסרה שכבת פתיחה (${jm.unmatched_sells_count})</button>` : ""}
            ${PYTD.tradeFilterMode === "lesson_ids" ? `<button type="button" class="pytd-pill active" onclick="window.PYTD_setTradeFilter('all')">✕ מסונן לפי לקח: ${escHtml(PYTD.lessonFilterTitle)} (לחץ לאיפוס)</button>` : ""}
          </div>
          <div>
            <input type="text" class="pytd-input" style="width: 190px;" placeholder="סנן לפי סימול (SPY...)" value="${escHtml(PYTD.tradeSearch)}" oninput="window.PYTD_onTradeSearch(this.value)">
          </div>
        </div>

        <div class="pytd-table-wrap">
          <table class="pytd-table">
            <thead>
              <tr>
                <th class="sortable" onclick="window.PYTD_sortTrades('ticker')">נייר ⇅</th>
                <th class="sortable" onclick="window.PYTD_sortTrades('openDate')">תאריך פתיחה ⇅</th>
                <th class="sortable" onclick="window.PYTD_sortTrades('closeDate')">תאריך סגירה ⇅</th>
                <th class="sortable num-col" onclick="window.PYTD_sortTrades('holdingDays')">ימים ⇅</th>
                <th class="num-col">כמות</th>
                <th class="sortable num-col" onclick="window.PYTD_sortTrades('pnlUSD')">רווח/הפסד ($) ⇅</th>
                <th class="sortable num-col" onclick="window.PYTD_sortTrades('pnlILS')">רווח/הפסד (₪) ⇅</th>
                <th class="sortable num-col" onclick="window.PYTD_sortTrades('fxImpactILS')">השפעת מט״ח (₪) ⇅</th>
                <th class="sortable num-col" onclick="window.PYTD_sortTrades('feesILS')">עמלות (₪) ⇅</th>
                <th>תיוג / אבחון</th>
              </tr>
            </thead>
            <tbody>
              ${rows.length === 0 ? `<tr><td colspan="10" style="text-align:center; padding:1.4rem; color:var(--text-secondary);">לא נמצאו טריידים התואמים לסינון הנוכחי.</td></tr>` : rows.map((t) => {
                if (t.missingOpeningLot) {
                  return `
                    <tr>
                      <td><strong>${escHtml(t.ticker)}</strong></td>
                      <td>--</td>
                      <td><span class="pytd-num">${escHtml(fmtDateDisplay(t.closeDate))}</span></td>
                      <td class="num-col">--</td>
                      <td class="num-col"><span class="pytd-num">${t.qty}</span></td>
                      <td class="num-col"><span class="pytd-num">${escHtml(fmtUSD(t.proceedsUSD))} (תמורה)</span></td>
                      <td class="num-col"><span class="pytd-num">${escHtml(fmtILS(t.proceedsILS))} (תמורה)</span></td>
                      <td class="num-col">--</td>
                      <td class="num-col"><span class="pytd-num">${escHtml(fmtILS(t.feesILS))}</span></td>
                      <td>
                        <span class="pytd-badge pytd-badge-amber">⚠️ חסרה שכבת קנייה פותחת</span>
                        <button type="button" class="pytd-btn pytd-btn-sm" style="margin-right:0.35rem;" onclick="window.PYTD_prefillOpeningLot('${escHtml(t.ticker)}', '${escHtml(t.closeDate)}', ${Number(t.qty)})">+ הוסף שכבה</button>
                      </td>
                    </tr>
                  `;
                }
                let badge = `<span class="pytd-badge ${t.pnlILS >= 0 ? "pytd-badge-green" : "pytd-badge-red"}">${t.pnlILS >= 0 ? "רווח שקלי" : "הפסד שקלי"}</span>`;
                if (t.fxReversal) {
                  const revTxt = t.fxReversalType === "USD_GAIN_ILS_LOSS" ? "⚡ רווח ב-USD / הפסד ב-ILS" : "⚡ הפסד ב-USD / רווח ב-ILS";
                  badge = `<span class="pytd-badge pytd-badge-purple">${revTxt}</span>`;
                }
                return `
                  <tr>
                    <td><strong>${escHtml(t.ticker)}</strong></td>
                    <td><span class="pytd-num">${escHtml(fmtDateDisplay(t.openDate))}</span></td>
                    <td><span class="pytd-num">${escHtml(fmtDateDisplay(t.closeDate))}</span></td>
                    <td class="num-col"><span class="pytd-num">${t.holdingDays}</span></td>
                    <td class="num-col"><span class="pytd-num">${t.qty}</span></td>
                    <td class="num-col"><span class="pytd-num ${t.pnlUSD >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtUSD(t.pnlUSD, true))} (${fmtPct(t.returnUSD_pct, 1)})</span></td>
                    <td class="num-col"><span class="pytd-num ${t.pnlILS >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtILS(t.pnlILS, true))} (${fmtPct(t.returnILS_pct, 1)})</span></td>
                    <td class="num-col"><span class="pytd-num ${t.fxImpactILS >= 0 ? "pytd-cyan" : "pytd-purple"}">${escHtml(fmtILS(t.fxImpactILS, true))}</span></td>
                    <td class="num-col"><span class="pytd-num">${escHtml(fmtILS(t.feesILS))}</span></td>
                    <td>${badge}</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ==========================================================================
  // SUB-TAB 3: DATA MANAGEMENT & BANK CSV / XLSX / HTML-.XLS IMPORT WIZARD
  // ==========================================================================
  function renderImportWizardBox() {
    const up = PYTD.parsedUpload;
    const presets = (PYTD.state && PYTD.state.mapping_presets) || {};
    const presetNames = Object.keys(presets);

    if (!up) {
      return `
        <div class="pytd-bank-grid" style="align-items: end;">
          <div class="pytd-field">
            <label>בחר קובץ תנועות מהבנק (.csv / .xlsx / .xls)</label>
            <input type="file" id="pytd-import-file" class="pytd-input" accept=".csv,.xlsx,.xls,.tsv,.txt,.html">
          </div>
          <div class="pytd-field">
            <label>קידוד קובץ (עבור CSV עברי מהבנק)</label>
            <select id="pytd-import-encoding" class="pytd-select">
              <option value="auto">זיהוי אוטומטי (UTF-8 / Windows-1255)</option>
              <option value="utf-8">UTF-8</option>
              <option value="windows-1255">Windows-1255 (עברית בנקים ישנה)</option>
            </select>
          </div>
          <div>
            <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_parseSelectedFile()">📂 טען קובץ לתצוגה מקדימה ומיפוי</button>
          </div>
        </div>
        <p style="font-size:0.79rem; color:var(--text-muted); margin-top:0.35rem;">
          תומך בייצוא בנק לאומי / לאומי טרייד (כולל קובצי <code>.xls</code> המיוצאים כטבלת HTML, קובצי <code>.xlsx</code> וקובצי CSV בקידוד Windows-1255).
        </p>
      `;
    }

    const headers = up.headers || [];
    const curMap = up.active_mapping || up.suggested_mapping || {};

    return `
      <div class="pytd-alert-box pytd-alert-green" style="margin-bottom: 0.9rem;">
        ✅ הקובץ <strong>${escHtml(up.filename)}</strong> פוענח בהצלחה (${up.total_rows} שורות • פורמט: <span class="pytd-num">${escHtml(up.detected_format)}</span> • קידוד: <span class="pytd-num">${escHtml(up.detected_encoding)}</span>).
        <button type="button" class="pytd-btn pytd-btn-sm" style="margin-right: 0.6rem;" onclick="window.PYTD_resetUploadWizard()">בחר קובץ אחר</button>
      </div>

      <div class="pytd-toolbar-row" style="margin-bottom: 0.8rem;">
        <div style="display:flex; flex-wrap:wrap; align-items:center; gap:0.5rem;">
          <span style="font-size:0.82rem; font-weight:700;">תבנית מיפוי שמורה:</span>
          <select id="pytd-preset-select" class="pytd-select" style="width:auto;" onchange="window.PYTD_applyPreset(this.value)">
            <option value="">-- מיפוי אוטומטי שזוהה --</option>
            ${presetNames.map((n) => `<option value="${escHtml(n)}">${escHtml(n)}</option>`).join("")}
          </select>
        </div>
        <div style="display:flex; align-items:center; gap:0.45rem;">
          <input type="text" id="pytd-save-preset-name" class="pytd-input" style="width:190px;" placeholder="שם לשמירת תבנית מיפוי...">
        </div>
      </div>

      <!-- Column Mappers -->
      <div class="pytd-bank-grid">
        ${CANONICAL_IMPORT_FIELDS.map((f) => `
          <div class="pytd-field">
            <label>${escHtml(f.label)}</label>
            <select class="pytd-select pytd-col-mapper" data-field="${escHtml(f.key)}" onchange="window.PYTD_onMapperChange('${escHtml(f.key)}', this.value)">
              <option value="">-- ללא --</option>
              ${headers.map((h) => `<option value="${escHtml(h)}" ${curMap[f.key] === h ? "selected" : ""}>${escHtml(h)}</option>`).join("")}
            </select>
          </div>
        `).join("")}
      </div>

      <!-- 10-Row Live Preview -->
      <h4 style="font-size:0.88rem; margin: 0.7rem 0 0.45rem;">תצוגה מקדימה (10 שורות ראשונות מהקובץ):</h4>
      <div class="pytd-table-wrap" style="margin-bottom: 0.85rem;">
        <table class="pytd-table">
          <thead>
            <tr>${headers.map((h) => `<th>${escHtml(h)}</th>`).join("")}</tr>
          </thead>
          <tbody>
            ${(up.preview_rows || []).map((r) => `<tr>${headers.map((h) => `<td>${escHtml(r[h] || "")}</td>`).join("")}</tr>`).join("")}
          </tbody>
        </table>
      </div>

      <div class="pytd-toolbar-row">
        <button type="button" class="pytd-btn" onclick="window.PYTD_runDedupPreview(false)">🔍 בדוק כפילויות לפני ייבוא</button>
        <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_runDedupPreview(true)">✅ אשר וייבא עסקאות חדשות</button>
      </div>

      ${PYTD.dedupPreview ? `
        <div class="pytd-alert-box ${PYTD.dedupPreview.duplicate_count > 0 ? "pytd-alert-amber" : "pytd-alert-green"}" style="margin-top:0.8rem;">
          <strong>תוצאת בדיקת כפילויות (SHA-256):</strong>
          נמצאו <strong>${PYTD.dedupPreview.new_count}</strong> תנועות חדשות לייבוא,
          <strong>${PYTD.dedupPreview.duplicate_count}</strong> תנועות כפולות שידולגו אוטומטית,
          ו-<strong>${PYTD.dedupPreview.skipped_rows}</strong> שורות ללא תאריך תקין.
        </div>
      ` : ""}
    `;
  }

  function renderDataSubTab() {
    const st = PYTD.state;
    const txs = (st.transactions || []).slice().reverse();
    const snaps = (st.snapshots || []).slice().reverse();
    const fxRows = (st.fx_rates || []).slice().reverse();

    const editingTx = PYTD.editingTxId
      ? (st.transactions || []).find((x) => x.id === PYTD.editingTxId)
      : null;

    return `
      <!-- 1. CSV / XLSX / HTML-XLS Import Wizard -->
      <div class="pytd-card">
        <div class="pytd-card-header">
          <div>
            <h3>📥 אשף ייבוא תנועות בנק (CSV / Excel XLSX / לאומי XLS)</h3>
            <p class="pytd-card-subtitle">מיפוי עמודות גמיש, תמיכה ב-Windows-1255 ומניעת כפילויות אוטומטית</p>
          </div>
        </div>
        ${renderImportWizardBox()}
      </div>

      <!-- 2. Manual Transaction CRUD -->
      <div class="pytd-card" id="pytd-manual-tx-card">
        <div class="pytd-card-header">
          <h3>✍️ ${editingTx ? "עריכת תנועה קיימת" : "הוספת תנועה / שכבת פתיחה ידנית"}</h3>
          ${editingTx ? `<button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_cancelEditTx()">ביטול עריכה</button>` : ""}
        </div>
        <div class="pytd-bank-grid">
          <div class="pytd-field">
            <label>תאריך</label>
            <input type="date" id="pytd-tx-date" class="pytd-input mono" value="${escHtml(editingTx ? editingTx.date : "2026-01-15")}">
          </div>
          <div class="pytd-field">
            <label>סוג פעולה</label>
            <select id="pytd-tx-type" class="pytd-select">
              ${Object.keys(ACTION_LABELS_HE).map((k) => `<option value="${k}" ${editingTx && editingTx.type === k ? "selected" : ""}>${escHtml(ACTION_LABELS_HE[k])}</option>`).join("")}
            </select>
          </div>
          <div class="pytd-field">
            <label>סימול (ריק להפקדה/משיכה)</label>
            <input type="text" id="pytd-tx-ticker" class="pytd-input mono" placeholder="SPY / QQQ / IBIT" value="${escHtml(editingTx ? editingTx.ticker : "")}">
          </div>
          <div class="pytd-field">
            <label>כמות</label>
            <input type="number" step="0.0001" id="pytd-tx-qty" class="pytd-input mono" value="${editingTx ? editingTx.qty : 10}">
          </div>
          <div class="pytd-field">
            <label>מחיר יחידה / סכום</label>
            <input type="number" step="0.0001" id="pytd-tx-price" class="pytd-input mono" value="${editingTx ? editingTx.price : 500}">
          </div>
          <div class="pytd-field">
            <label>מטבע</label>
            <select id="pytd-tx-ccy" class="pytd-select">
              <option value="USD" ${!editingTx || editingTx.currency === "USD" ? "selected" : ""}>USD ($)</option>
              <option value="ILS" ${editingTx && editingTx.currency === "ILS" ? "selected" : ""}>ILS (₪)</option>
            </select>
          </div>
          <div class="pytd-field">
            <label>עמלה (במטבע העסקה)</label>
            <input type="number" step="0.01" id="pytd-tx-fee" class="pytd-input mono" value="${editingTx ? editingTx.fee : 8}">
          </div>
          <div class="pytd-field">
            <label>שער USD/ILS בפועל (אופציונלי)</label>
            <input type="number" step="0.0001" id="pytd-tx-fx" class="pytd-input mono" placeholder="יציג אוטומטי אם ריק" value="${editingTx && editingTx.fxRateActual ? editingTx.fxRateActual : ""}">
          </div>
          <div class="pytd-field">
            <label>תמורה בש״ח (אופציונלי)</label>
            <input type="number" step="0.01" id="pytd-tx-cfils" class="pytd-input mono" value="${editingTx && editingTx.cashflowILS ? editingTx.cashflowILS : ""}">
          </div>
          <div class="pytd-field">
            <label>הערה</label>
            <input type="text" id="pytd-tx-notes" class="pytd-input" value="${escHtml(editingTx ? editingTx.notes : "")}">
          </div>
        </div>
        <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_saveManualTx()">
          ${editingTx ? "💾 שמור שינויים בתנועה" : "➕ הוסף תנועה ליומן"}
        </button>

        <div class="pytd-table-wrap" style="margin-top: 1rem; max-height: 320px; overflow-y: auto;">
          <table class="pytd-table">
            <thead>
              <tr>
                <th>תאריך</th>
                <th>סוג</th>
                <th>סימול</th>
                <th class="num-col">כמות</th>
                <th class="num-col">מחיר</th>
                <th>מטבע</th>
                <th class="num-col">עמלה</th>
                <th class="num-col">שער מט״ח</th>
                <th>הערות</th>
                <th>פעולות</th>
              </tr>
            </thead>
            <tbody>
              ${txs.length === 0 ? `<tr><td colspan="10" style="text-align:center; padding:1rem; color:var(--text-secondary);">אין תנועות רשומות.</td></tr>` : txs.map((t) => `
                <tr>
                  <td><span class="pytd-num">${escHtml(fmtDateDisplay(t.date))}</span></td>
                  <td>${escHtml(ACTION_LABELS_HE[t.type] || t.type)}</td>
                  <td><strong>${escHtml(t.ticker || "--")}</strong></td>
                  <td class="num-col"><span class="pytd-num">${t.qty}</span></td>
                  <td class="num-col"><span class="pytd-num">${t.price}</span></td>
                  <td>${escHtml(t.currency)}</td>
                  <td class="num-col"><span class="pytd-num">${t.fee || 0}</span></td>
                  <td class="num-col"><span class="pytd-num">${t.fxRateActual || "יציג"}</span></td>
                  <td>${escHtml(t.notes || "")}</td>
                  <td>
                    <button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_startEditTx('${escHtml(t.id)}')">✏️</button>
                    <button type="button" class="pytd-btn pytd-btn-sm pytd-btn-danger" onclick="window.PYTD_deleteTx('${escHtml(t.id)}')">🗑️</button>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <!-- 3. Valuation Snapshots & Historical USD/ILS FX Table -->
      <div class="pytd-charts-grid">
        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>📸 צילומי שווי תיק (Snapshots ללא תלות בציטוט חי)</h3>
              <p class="pytd-card-subtitle">הזן שווי כולל (<code>PORTFOLIO</code>) או שווי לפי נייר לתחילת/סוף תקופה ותאריכי הפקדה</p>
            </div>
          </div>
          <div class="pytd-bank-grid">
            <div class="pytd-field">
              <label>תאריך צילום</label>
              <input type="date" id="pytd-sn-date" class="pytd-input mono" value="2026-12-24">
            </div>
            <div class="pytd-field">
              <label>סימול (או PORTFOLIO)</label>
              <input type="text" id="pytd-sn-ticker" class="pytd-input mono" value="PORTFOLIO">
            </div>
            <div class="pytd-field">
              <label>כמות יחידות</label>
              <input type="number" step="0.0001" id="pytd-sn-qty" class="pytd-input mono" value="1">
            </div>
            <div class="pytd-field">
              <label>מחיר יחידה / שווי ($)</label>
              <input type="number" step="0.01" id="pytd-sn-usd" class="pytd-input mono" placeholder="0.00">
            </div>
            <div class="pytd-field">
              <label>שער USD/ILS</label>
              <input type="number" step="0.0001" id="pytd-sn-fx" class="pytd-input mono" value="3.3090">
            </div>
            <div class="pytd-field">
              <label>או סה״כ שווי בש״ח (₪)</label>
              <input type="number" step="0.01" id="pytd-sn-ils" class="pytd-input mono" placeholder="אופציונלי">
            </div>
          </div>
          <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_addSnapshot()">➕ הוסף צילום שווי</button>

          <div class="pytd-table-wrap" style="margin-top:0.85rem; max-height:220px; overflow-y:auto;">
            <table class="pytd-table">
              <thead>
                <tr><th>תאריך</th><th>נייר</th><th class="num-col">כמות</th><th class="num-col">מחיר ($)</th><th class="num-col">שער</th><th class="num-col">שווי (₪)</th><th></th></tr>
              </thead>
              <tbody>
                ${snaps.length === 0 ? `<tr><td colspan="7" style="text-align:center; color:var(--text-secondary);">אין צילומי שווי.</td></tr>` : snaps.map((s) => `
                  <tr>
                    <td><span class="pytd-num">${escHtml(fmtDateDisplay(s.date))}</span></td>
                    <td><strong>${escHtml(s.ticker)}</strong></td>
                    <td class="num-col"><span class="pytd-num">${s.qty}</span></td>
                    <td class="num-col"><span class="pytd-num">${s.marketPriceUSD || "--"}</span></td>
                    <td class="num-col"><span class="pytd-num">${s.fxRate || "--"}</span></td>
                    <td class="num-col"><span class="pytd-num">${s.totalILS ? fmtILS(s.totalILS) : "--"}</span></td>
                    <td><button type="button" class="pytd-btn pytd-btn-sm pytd-btn-danger" onclick="window.PYTD_deleteSnapshot('${escHtml(s.id)}')">🗑️</button></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>💱 טבלת שערי USD/ILS היסטוריים (יציג מול בנק)</h3>
              <p class="pytd-card-subtitle">משמשת להמרת תנועות ולהערכת עלות מרווח המרת מט״ח סמוי בבנק</p>
            </div>
          </div>
          <div class="pytd-bank-grid">
            <div class="pytd-field">
              <label>תאריך</label>
              <input type="date" id="pytd-fx-date" class="pytd-input mono" value="2026-12-24">
            </div>
            <div class="pytd-field">
              <label>שער יציג בנק ישראל</label>
              <input type="number" step="0.0001" id="pytd-fx-boi" class="pytd-input mono" value="3.3090">
            </div>
            <div class="pytd-field">
              <label>שער סגירה רציף</label>
              <input type="number" step="0.0001" id="pytd-fx-mkt" class="pytd-input mono" value="3.2994">
            </div>
            <div class="pytd-field">
              <label>שער המרה בבנק (אופציונלי)</label>
              <input type="number" step="0.0001" id="pytd-fx-bank" class="pytd-input mono" placeholder="3.3310">
            </div>
          </div>
          <div class="pytd-toolbar-row">
            <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_saveFxRow()">💾 הוסף / עדכן שער</button>
            <label class="pytd-btn pytd-btn-sm" style="cursor:pointer;">
              📄 ייבא CSV שערים
              <input type="file" accept=".csv,.xlsx,.xls" style="display:none;" onchange="window.PYTD_importFxCsv(this)">
            </label>
          </div>

          <div class="pytd-table-wrap" style="margin-top:0.85rem; max-height:220px; overflow-y:auto;">
            <table class="pytd-table">
              <thead>
                <tr><th>תאריך</th><th class="num-col">יציג BOI</th><th class="num-col">סגירה רציף</th><th class="num-col">שער בנק</th><th></th></tr>
              </thead>
              <tbody>
                ${fxRows.map((r) => `
                  <tr>
                    <td><span class="pytd-num">${escHtml(fmtDateDisplay(r.date))}</span></td>
                    <td class="num-col"><span class="pytd-num">${Number(r.boiRate || 0).toFixed(4)}</span></td>
                    <td class="num-col"><span class="pytd-num">${r.marketCloseRate ? Number(r.marketCloseRate).toFixed(4) : "--"}</span></td>
                    <td class="num-col"><span class="pytd-num">${r.bankRate ? Number(r.bankRate).toFixed(4) : "--"}</span></td>
                    <td><button type="button" class="pytd-btn pytd-btn-sm pytd-btn-danger" onclick="window.PYTD_deleteFxRow('${escHtml(r.date)}')">🗑️</button></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- 4. Local Backup Export / Import & Clear -->
      <div class="pytd-card">
        <div class="pytd-toolbar-row">
          <div>
            <h3>🛡️ גיבוי מקומי מלא (JSON) ואיפוס נתונים</h3>
            <p class="pytd-card-subtitle">כל הנתונים נשמרים 100% מקומית על המחשב שלך בלבד. מומלץ לשמור קובץ גיבוי תקופתי.</p>
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:0.6rem;">
            <button type="button" class="pytd-btn" onclick="window.PYTD_exportBackupJson()">⬇️ ייצוא גיבוי מלא (.json)</button>
            <label class="pytd-btn" style="cursor:pointer;">
              ⬆️ שחזור מגיבוי (.json)
              <input type="file" accept=".json" style="display:none;" onchange="window.PYTD_importBackupFile(this)">
            </label>
            <button type="button" class="pytd-btn pytd-btn-danger" onclick="window.PYTD_confirmClearData()">🗑️ נקה את כל הנתונים האמיתיים</button>
          </div>
        </div>
      </div>
    `;
  }

  // ==========================================================================
  // SUB-TAB 4: SETTINGS & INFORMATIVE TAX NOTE
  // ==========================================================================
  function renderSettingsSubTab() {
    const cfg = (PYTD.state && PYTD.state.settings) || {};
    const targets = cfg.targetAllocations || [];
    const tax = PYTD.report.tax_summary || {};

    return `
      <div class="pytd-charts-grid">
        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>⚙️ יעדי הקצאת נכסים והעדפות חישוב</h3>
              <p class="pytd-card-subtitle">הגדר את משקלי היעד להשוואה מול האחזקות בפועל ואת מרווח ההמרה המשוער של הבנק</p>
            </div>
          </div>

          <div class="pytd-bank-grid">
            <div class="pytd-field">
              <label>מרווח המרת מט״ח משוער בבנק (%)</label>
              <input type="number" step="0.05" id="pytd-cfg-spread" class="pytd-input mono" value="${cfg.defaultBankFxSpreadPct != null ? cfg.defaultBankFxSpreadPct : 0.7}">
            </div>
            <div class="pytd-field">
              <label>פורמט תצוגת תאריכים</label>
              <select id="pytd-cfg-datefmt" class="pytd-select">
                <option value="DD/MM/YYYY" ${cfg.dateFormat !== "YYYY-MM-DD" ? "selected" : ""}>DD/MM/YYYY (ישראלי)</option>
                <option value="YYYY-MM-DD" ${cfg.dateFormat === "YYYY-MM-DD" ? "selected" : ""}>YYYY-MM-DD (ISO)</option>
              </select>
            </div>
          </div>

          <h4 style="font-size:0.88rem; margin: 0.75rem 0 0.45rem;">משקלי הקצאת יעד (%):</h4>
          <div id="pytd-targets-rows" style="display:flex; flex-direction:column; gap:0.5rem; margin-bottom:0.8rem;">
            ${targets.map((t, i) => `
              <div class="pytd-target-edit-row" style="display:grid; grid-template-columns: 1.2fr 1.6fr 0.8fr auto; gap:0.45rem; align-items:center;">
                <input type="text" class="pytd-input t-bucket" placeholder="שם פלח" value="${escHtml(t.bucket)}">
                <input type="text" class="pytd-input mono t-tickers" placeholder="SPY, VOO" value="${escHtml((t.tickers || []).join(", "))}">
                <input type="number" step="1" class="pytd-input mono t-pct" placeholder="%" value="${t.targetPct}">
                <button type="button" class="pytd-btn pytd-btn-sm pytd-btn-danger" onclick="this.parentElement.remove()">✕</button>
              </div>
            `).join("")}
          </div>
          <div class="pytd-toolbar-row">
            <button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_addTargetRow()">+ הוסף פלח יעד</button>
            <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_saveSettings()">💾 שמור הגדרות</button>
          </div>
        </div>

        <div class="pytd-card">
          <div class="pytd-card-header">
            <div>
              <h3>🧾 סיכום רווח/הפסד ממומש אינפורמטיבי לשנת המס ${tax.tax_year || 2026}</h3>
              <p class="pytd-card-subtitle">מבוסס על שכבות ה-FIFO שנסגרו בשנת המס הנבחרת</p>
            </div>
            <span class="pytd-badge pytd-badge-amber">אינפורמטיבי בלבד</span>
          </div>

          <div class="pytd-kpi-grid" style="margin-bottom: 0.9rem;">
            <div class="pytd-kpi-card">
              <div class="pytd-kpi-title">רווחי הון ממומשים (${tax.closed_count || 0} עסקאות)</div>
              <div class="pytd-kpi-main"><span class="pytd-num pytd-pos">${escHtml(fmtILS(tax.realized_gains_ils, true))}</span></div>
            </div>
            <div class="pytd-kpi-card">
              <div class="pytd-kpi-title">הפסדי הון ממומשים לקיזוז</div>
              <div class="pytd-kpi-main"><span class="pytd-num pytd-neg">-${escHtml(fmtILS(tax.realized_losses_ils))}</span></div>
            </div>
            <div class="pytd-kpi-card">
              <div class="pytd-kpi-title">רווח ממומש נטו בש״ח</div>
              <div class="pytd-kpi-main"><span class="pytd-num ${tax.net_realized_ils >= 0 ? "pytd-pos" : "pytd-neg"}">${escHtml(fmtILS(tax.net_realized_ils, true))}</span></div>
              <div class="pytd-kpi-sub">אומדן ייחוס נומינלי 25%: <span class="pytd-num">${escHtml(fmtILS(tax.estimated_25pct_tax_ils))}</span> • דיבידנדים: <span class="pytd-num">${escHtml(fmtILS(tax.dividends_ils))}</span></div>
            </div>
          </div>

          <div class="pytd-alert-box pytd-alert-amber">
            <strong>⚠️ הבהרה חשובה (אינו מהווה ייעוץ מס או תחליף לטופס 867):</strong><br>
            חישוב זה מוצג לצורכי בקרה ומעקב אישי בלבד ואינו מהווה תחליף ל<strong>טופס 867</strong> הרשמי המונפק על ידי הבנק או לייעוץ של רואה חשבון / יועץ מס מוסמך.
            שים לב כי בניירות ערך זרים הנסחרים במט״ח, פקודת מס הכנסה בישראל מחשבת את הרווח הריאלי לפי <strong>שער המט״ח כמדד (בסיס מט״ח ריאלי)</strong> — כך שעליית שער הדולר כשלעצמה פטורה לרוב ממס רווחי הון ריאלי, וירידת שער עשויה שלא ליצור הפסד בר-קיזוז זהה לחישוב השקלי הנומינלי.
          </div>
        </div>
      </div>
    `;
  }

  // ==========================================================================
  // MASTER RENDER
  // ==========================================================================
  function renderAll() {
    const root = document.getElementById("pytd-root");
    if (!root || !PYTD.report || !PYTD.state) return;
    const r = PYTD.report;

    const demoBannerHtml = r.is_demo
      ? `
        <div class="pytd-demo-banner">
          <div class="pytd-demo-banner-text">
            <span>🧪</span>
            <span>מצב נתוני דוגמה (2026) — הנתונים המוצגים הם נתונים סינתטיים להדגמה בלבד ואינם מתערבבים עם התיק האמיתי שלך.</span>
          </div>
          <button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_toggleDemo(false)">↩️ צא ממצב דוגמה וחזור לתיק האמיתי</button>
        </div>
      `
      : "";

    const onboardingHtml = r.is_empty && !r.is_demo
      ? `
        <div class="pytd-onboarding-card">
          <div class="pytd-onboarding-info">
            <h3>👋 ברוך הבא למודול פיוס בנק, תשואת YTD ויומן טריידים (100% מקומי ופרטי)</h3>
            <p>התיק שלך ריק ומוכן לעבודה. כל המידע נשמר מקומית על המחשב שלך בלבד ללא שליחה לענן. תוכל להזין מיד את 5 מספרי סיכום הבנק למטה, לייבא קובץ תנועות, או לבחון את המערכת עם נתוני דוגמה לשנת 2026.</p>
          </div>
          <div class="pytd-onboarding-actions">
            <button type="button" class="pytd-btn pytd-btn-primary" onclick="window.PYTD_toggleDemo(true)">🧪 טען נתוני דוגמה (2026)</button>
            <button type="button" class="pytd-btn" onclick="window.PYTD_switchSubTab('data')">📥 ייבא CSV / Excel מהבנק</button>
          </div>
        </div>
      `
      : "";

    root.innerHTML = `
      <div class="pytd-wrap">
        ${demoBannerHtml}
        ${onboardingHtml}

        <!-- Sub-Navigation & Period Toolbar -->
        <div class="pytd-topbar">
          <div class="pytd-subtabs">
            <button type="button" class="pytd-subtab-btn ${PYTD.activeSubTab === "overview" ? "active" : ""}" onclick="window.PYTD_switchSubTab('overview')">📊 סקירת YTD ופיוס בנק</button>
            <button type="button" class="pytd-subtab-btn ${PYTD.activeSubTab === "journal" ? "active" : ""}" onclick="window.PYTD_switchSubTab('journal')">📓 יומן טריידים ו-3 לקחים</button>
            <button type="button" class="pytd-subtab-btn ${PYTD.activeSubTab === "data" ? "active" : ""}" onclick="window.PYTD_switchSubTab('data')">📥 ניהול נתונים וייבוא</button>
            <button type="button" class="pytd-subtab-btn ${PYTD.activeSubTab === "settings" ? "active" : ""}" onclick="window.PYTD_switchSubTab('settings')">⚙️ הגדרות וסיכום מס</button>
          </div>

          <div class="pytd-period-controls">
            <span style="color:var(--text-secondary); font-weight:700;">תקופה:</span>
            <select class="pytd-select" style="width:auto;" onchange="window.PYTD_onPeriodPresetChange(this.value)">
              <option value="2026_ytd" ${PYTD.periodPreset === "2026_ytd" ? "selected" : ""}>2026 YTD (לפי תאריכי בנק)</option>
              <option value="2026_full" ${PYTD.periodPreset === "2026_full" ? "selected" : ""}>שנת 2026 מלאה</option>
              <option value="custom" ${PYTD.periodPreset === "custom" ? "selected" : ""}>טווח מותאם אישית</option>
            </select>
            ${PYTD.periodPreset === "custom" ? `
              <input type="date" class="pytd-input mono" style="width:138px;" value="${escHtml(PYTD.customStart)}" onchange="window.PYTD_onCustomDateChange('start', this.value)">
              <span>עד</span>
              <input type="date" class="pytd-input mono" style="width:138px;" value="${escHtml(PYTD.customEnd)}" onchange="window.PYTD_onCustomDateChange('end', this.value)">
            ` : ""}
            ${!r.is_demo ? `<button type="button" class="pytd-btn pytd-btn-sm" onclick="window.PYTD_toggleDemo(true)">🧪 נתוני דוגמה</button>` : ""}
          </div>
        </div>

        <div class="pytd-subpanel ${PYTD.activeSubTab === "overview" ? "active" : ""}">
          ${PYTD.activeSubTab === "overview" ? renderOverviewSubTab() : ""}
        </div>
        <div class="pytd-subpanel ${PYTD.activeSubTab === "journal" ? "active" : ""}">
          ${PYTD.activeSubTab === "journal" ? renderJournalSubTab() : ""}
        </div>
        <div class="pytd-subpanel ${PYTD.activeSubTab === "data" ? "active" : ""}">
          ${PYTD.activeSubTab === "data" ? renderDataSubTab() : ""}
        </div>
        <div class="pytd-subpanel ${PYTD.activeSubTab === "settings" ? "active" : ""}">
          ${PYTD.activeSubTab === "settings" ? renderSettingsSubTab() : ""}
        </div>
      </div>
    `;
  }

  // ==========================================================================
  // INTERACTIVE ACTION HANDLERS
  // ==========================================================================
  window.PYTD_switchSubTab = switchSubTab;

  window.PYTD_toggleDemo = async function (enabled) {
    try {
      const res = await apiPost("/api/portfolio-ytd/demo", { enabled: Boolean(enabled) });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify(enabled ? "🧪 נטענו נתוני דוגמה סינתטיים לשנת 2026" : "↩️ חזרת לתיק האמיתי המקומי שלך");
    } catch (err) {
      alert("שגיאה בהחלפת מצב דוגמה: " + err.message);
    }
  };

  window.PYTD_onPeriodPresetChange = async function (preset) {
    PYTD.periodPreset = preset;
    await refreshPortfolioYtdState();
  };

  window.PYTD_onCustomDateChange = async function (which, val) {
    if (which === "start") PYTD.customStart = val;
    else PYTD.customEnd = val;
    await refreshPortfolioYtdState();
  };

  window.PYTD_onFxSourceChange = function () {
    const sel = document.getElementById("pytd-bank-fx-source");
    const fx0In = document.getElementById("pytd-bank-fx0");
    const fx1In = document.getElementById("pytd-bank-fx1");
    if (!sel || !fx0In || !fx1In) return;
    if (sel.value === "boi") {
      fx0In.value = "3.1900";
      fx1In.value = "3.3090";
    } else if (sel.value === "market_close") {
      fx0In.value = "3.1856";
      fx1In.value = "3.2994";
    }
  };

  window.PYTD_saveBankSummary = async function () {
    try {
      const payload = {
        bankStartDate: document.getElementById("pytd-bank-start").value,
        bankEndDate: document.getElementById("pytd-bank-end").value,
        bankV0_ILS: parseFloat(document.getElementById("pytd-bank-v0").value || "0"),
        bankNetFlow_ILS: parseFloat(document.getElementById("pytd-bank-flow").value || "0"),
        bankProfit_ILS: parseFloat(document.getElementById("pytd-bank-profit").value || "0"),
        bankV1_ILS: parseFloat(document.getElementById("pytd-bank-v1").value || "0"),
        bankTwrILS: parseFloat(document.getElementById("pytd-bank-twr").value || "0"),
        is100PctUSD: document.getElementById("pytd-bank-100usd").checked,
        fxSource: document.getElementById("pytd-bank-fx-source").value,
        fxStart: parseFloat(document.getElementById("pytd-bank-fx0").value || "3.1900"),
        fxEnd: parseFloat(document.getElementById("pytd-bank-fx1").value || "3.3090"),
      };
      const res = await apiPost("/api/portfolio-ytd/bank-summary", payload);
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("✅ נתוני סיכום הבנק ושחזור ה-TWR הדולרי עודכנו!");
    } catch (err) {
      alert("שגיאה בשמירת סיכום בנק: " + err.message);
    }
  };

  window.PYTD_setTradeFilter = function (mode) {
    PYTD.tradeFilterMode = mode;
    if (mode !== "lesson_ids") {
      PYTD.lessonFilterIds = null;
      PYTD.lessonFilterTitle = "";
    }
    renderAll();
  };

  window.PYTD_filterByLesson = function (tradeIds, title) {
    PYTD.tradeFilterMode = "lesson_ids";
    PYTD.lessonFilterIds = tradeIds || [];
    PYTD.lessonFilterTitle = title || "";
    renderAll();
  };

  window.PYTD_filterByLessonIdx = function (idx) {
    const lessons = (PYTD.report && PYTD.report.lessons) || [];
    const les = lessons[idx];
    if (!les) return;
    window.PYTD_filterByLesson(les.trade_ids || [], les.title_he || "");
  };

  window.PYTD_onTradeSearch = function (val) {
    PYTD.tradeSearch = val;
    renderAll();
  };

  window.PYTD_sortTrades = function (key) {
    if (PYTD.tradeSortKey === key) {
      PYTD.tradeSortAsc = !PYTD.tradeSortAsc;
    } else {
      PYTD.tradeSortKey = key;
      PYTD.tradeSortAsc = false;
    }
    renderAll();
  };

  window.PYTD_copyAnonymizedMarkdown = async function () {
    const md = (PYTD.report && PYTD.report.anonymized_markdown) || "";
    if (!md) return;
    try {
      await navigator.clipboard.writeText(md);
      notify("📋 הסיכום המואנם (ללא פרטים מזהים) הועתק ללוח!");
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = md;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      notify("📋 הסיכום המואנם הועתק ללוח!");
    }
  };

  window.PYTD_prefillOpeningLot = function (ticker, closeDate, qty) {
    PYTD.editingTxId = null;
    PYTD.activeSubTab = "data";
    renderAll();
    setTimeout(() => {
      const dEl = document.getElementById("pytd-tx-date");
      const tEl = document.getElementById("pytd-tx-type");
      const symEl = document.getElementById("pytd-tx-ticker");
      const qEl = document.getElementById("pytd-tx-qty");
      if (dEl) dEl.value = "2025-12-31";
      if (tEl) tEl.value = "BUY";
      if (symEl) symEl.value = ticker;
      if (qEl) qEl.value = qty;
      const card = document.getElementById("pytd-manual-tx-card");
      if (card) card.scrollIntoView({ behavior: "smooth" });
      notify(`השלם את מחיר הקנייה עבור שכבת הפתיחה של ${ticker}`);
    }, 50);
  };

  // File -> Base64 helper
  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const res = String(reader.result || "");
        const commaIdx = res.indexOf(",");
        resolve(commaIdx >= 0 ? res.slice(commaIdx + 1) : res);
      };
      reader.onerror = () => reject(new Error("קריאת הקובץ נכשלה"));
      reader.readAsDataURL(file);
    });
  }

  window.PYTD_parseSelectedFile = async function () {
    const fileIn = document.getElementById("pytd-import-file");
    const encIn = document.getElementById("pytd-import-encoding");
    if (!fileIn || !fileIn.files || !fileIn.files[0]) {
      alert("אנא בחר קובץ CSV או Excel תחילה.");
      return;
    }
    const file = fileIn.files[0];
    try {
      const b64 = await readFileAsBase64(file);
      const res = await apiPost("/api/portfolio-ytd/import/parse", {
        filename: file.name,
        content_base64: b64,
        encoding: encIn ? encIn.value : "auto",
      });
      res.active_mapping = Object.assign({}, res.suggested_mapping || {});
      PYTD.parsedUpload = res;
      PYTD.dedupPreview = null;
      renderAll();
    } catch (err) {
      alert("שגיאה בפענוח הקובץ:\n" + err.message);
    }
  };

  window.PYTD_resetUploadWizard = function () {
    PYTD.parsedUpload = null;
    PYTD.dedupPreview = null;
    renderAll();
  };

  window.PYTD_onMapperChange = function (field, colName) {
    if (!PYTD.parsedUpload) return;
    PYTD.parsedUpload.active_mapping = PYTD.parsedUpload.active_mapping || {};
    PYTD.parsedUpload.active_mapping[field] = colName;
  };

  window.PYTD_applyPreset = function (presetName) {
    if (!PYTD.parsedUpload) return;
    const presets = (PYTD.state && PYTD.state.mapping_presets) || {};
    if (presetName && presets[presetName]) {
      PYTD.parsedUpload.active_mapping = Object.assign({}, presets[presetName]);
    } else {
      PYTD.parsedUpload.active_mapping = Object.assign({}, PYTD.parsedUpload.suggested_mapping || {});
    }
    renderAll();
  };

  window.PYTD_runDedupPreview = async function (commit) {
    if (!PYTD.parsedUpload) return;
    const presetInput = document.getElementById("pytd-save-preset-name");
    const presetName = presetInput ? presetInput.value.trim() : "";
    try {
      const res = await apiPost("/api/portfolio-ytd/import/preview-commit", {
        rows: PYTD.parsedUpload.all_rows || [],
        mapping: PYTD.parsedUpload.active_mapping || {},
        commit: Boolean(commit),
        save_preset_name: presetName,
      });
      if (commit) {
        PYTD.state = res.state;
        PYTD.report = res.report;
        PYTD.parsedUpload = null;
        PYTD.dedupPreview = null;
        renderAll();
        notify(`✅ יובאו ${res.imported_count} תנועות חדשות (${res.duplicate_count} כפילויות דולגו)!`);
      } else {
        PYTD.dedupPreview = res;
        renderAll();
      }
    } catch (err) {
      alert("שגיאה בייבוא נתונים: " + err.message);
    }
  };

  window.PYTD_saveManualTx = async function () {
    try {
      const payload = {
        id: PYTD.editingTxId || "",
        date: document.getElementById("pytd-tx-date").value,
        type: document.getElementById("pytd-tx-type").value,
        ticker: document.getElementById("pytd-tx-ticker").value,
        qty: parseFloat(document.getElementById("pytd-tx-qty").value || "0"),
        price: parseFloat(document.getElementById("pytd-tx-price").value || "0"),
        currency: document.getElementById("pytd-tx-ccy").value,
        fee: parseFloat(document.getElementById("pytd-tx-fee").value || "0"),
        fxRateActual: parseFloat(document.getElementById("pytd-tx-fx").value || "0"),
        cashflowILS: parseFloat(document.getElementById("pytd-tx-cfils").value || "0"),
        notes: document.getElementById("pytd-tx-notes").value,
      };
      const res = await apiPost("/api/portfolio-ytd/transactions/upsert", payload);
      PYTD.editingTxId = null;
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("✅ התנועה נשמרה בהצלחה!");
    } catch (err) {
      alert("שגיאה בשמירת תנועה: " + err.message);
    }
  };

  window.PYTD_startEditTx = function (txId) {
    PYTD.editingTxId = txId;
    renderAll();
  };

  window.PYTD_cancelEditTx = function () {
    PYTD.editingTxId = null;
    renderAll();
  };

  window.PYTD_deleteTx = async function (txId) {
    try {
      const res = await apiPost("/api/portfolio-ytd/transactions/delete", { id: txId });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("🗑️ התנועה נמחקה");
    } catch (err) {
      alert("שגיאה במחיקת תנועה: " + err.message);
    }
  };

  window.PYTD_addSnapshot = async function () {
    try {
      const payload = {
        date: document.getElementById("pytd-sn-date").value,
        ticker: document.getElementById("pytd-sn-ticker").value,
        qty: parseFloat(document.getElementById("pytd-sn-qty").value || "1"),
        marketPriceUSD: parseFloat(document.getElementById("pytd-sn-usd").value || "0"),
        fxRate: parseFloat(document.getElementById("pytd-sn-fx").value || "0"),
        totalILS: parseFloat(document.getElementById("pytd-sn-ils").value || "0"),
      };
      const res = await apiPost("/api/portfolio-ytd/snapshots/upsert", payload);
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("📸 צילום השווי נשמר!");
    } catch (err) {
      alert("שגיאה בשמירת צילום שווי: " + err.message);
    }
  };

  window.PYTD_deleteSnapshot = async function (snId) {
    try {
      const res = await apiPost("/api/portfolio-ytd/snapshots/delete", { id: snId });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
    } catch (err) {
      alert("שגיאה במחיקה: " + err.message);
    }
  };

  window.PYTD_saveFxRow = async function () {
    try {
      const payload = {
        date: document.getElementById("pytd-fx-date").value,
        boiRate: parseFloat(document.getElementById("pytd-fx-boi").value || "0"),
        marketCloseRate: parseFloat(document.getElementById("pytd-fx-mkt").value || "0"),
        bankRate: parseFloat(document.getElementById("pytd-fx-bank").value || "0"),
      };
      const res = await apiPost("/api/portfolio-ytd/fx/upsert", payload);
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("💱 שער המט״ח נשמר!");
    } catch (err) {
      alert("שגיאה בשמירת שער מט״ח: " + err.message);
    }
  };

  window.PYTD_importFxCsv = async function (inputEl) {
    if (!inputEl.files || !inputEl.files[0]) return;
    try {
      const f = inputEl.files[0];
      const b64 = await readFileAsBase64(f);
      const res = await apiPost("/api/portfolio-ytd/fx/upsert", {
        filename: f.name,
        content_base64: b64,
      });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("💱 טבלת שערי המט״ח יובאה בהצלחה!");
    } catch (err) {
      alert("שגיאה בייבוא שערי מט״ח: " + err.message);
    }
  };

  window.PYTD_deleteFxRow = async function (dateStr) {
    try {
      const res = await apiPost("/api/portfolio-ytd/fx/delete", { date: dateStr });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
    } catch (err) {
      alert("שגיאה במחיקת שער: " + err.message);
    }
  };

  window.PYTD_exportBackupJson = async function () {
    try {
      const data = await apiGet("/api/portfolio-ytd/backup/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `trading_matrix_portfolio_ytd_backup_${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      notify("⬇️ קובץ הגיבוי המקומי ירד למחשב שלך!");
    } catch (err) {
      alert("שגיאה בייצוא גיבוי: " + err.message);
    }
  };

  window.PYTD_importBackupFile = async function (inputEl) {
    if (!inputEl.files || !inputEl.files[0]) return;
    try {
      const txt = await inputEl.files[0].text();
      const parsed = JSON.parse(txt);
      const res = await apiPost("/api/portfolio-ytd/backup/import", { backup: parsed });
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("✅ הגיבוי שוחזר בהצלחה!");
    } catch (err) {
      alert("שגיאה בשחזור קובץ הגיבוי: " + err.message);
    }
  };

  window.PYTD_confirmClearData = function () {
    const modal = document.getElementById("confirm-action-modal");
    const titleEl = document.getElementById("confirm-modal-title");
    const msgEl = document.getElementById("confirm-modal-message");
    const okBtn = document.getElementById("confirm-modal-ok-btn");
    if (modal && msgEl && okBtn) {
      if (titleEl) titleEl.textContent = "🗑️ אישור איפוס נתוני פיוס בנק ויומן YTD";
      msgEl.textContent = "האם למחוק את כל נתוני התנועות, צילומי השווי וסיכום הבנק במודול זה? (רשימת המעקב והטאבים האחרים בתוכנה לא ייפגעו כלל).";
      okBtn.textContent = "🗑️ מחק ואפס נתונים";
      okBtn.onclick = async () => {
        window.closeConfirmActionModal();
        const res = await apiPost("/api/portfolio-ytd/clear", {});
        PYTD.state = res.state;
        PYTD.report = res.report;
        renderAll();
        notify("🗑️ נתוני המודול אופסו למצב התחלתי נקי");
      };
      modal.classList.remove("hidden");
    }
  };

  window.PYTD_addTargetRow = function () {
    const wrap = document.getElementById("pytd-targets-rows");
    if (!wrap) return;
    const div = document.createElement("div");
    div.className = "pytd-target-edit-row";
    div.style.cssText = "display:grid; grid-template-columns: 1.2fr 1.6fr 0.8fr auto; gap:0.45rem; align-items:center;";
    div.innerHTML = `
      <input type="text" class="pytd-input t-bucket" placeholder="שם פלח">
      <input type="text" class="pytd-input mono t-tickers" placeholder="TICKER1, TICKER2">
      <input type="number" step="1" class="pytd-input mono t-pct" placeholder="%" value="10">
      <button type="button" class="pytd-btn pytd-btn-sm pytd-btn-danger" onclick="this.parentElement.remove()">✕</button>
    `;
    wrap.appendChild(div);
  };

  window.PYTD_saveSettings = async function () {
    try {
      const rows = Array.from(document.querySelectorAll("#pytd-targets-rows .pytd-target-edit-row")).map((el) => ({
        bucket: el.querySelector(".t-bucket").value.trim(),
        tickers: el.querySelector(".t-tickers").value.trim(),
        targetPct: parseFloat(el.querySelector(".t-pct").value || "0"),
      })).filter((x) => x.bucket);

      const payload = {
        defaultBankFxSpreadPct: parseFloat(document.getElementById("pytd-cfg-spread").value || "0"),
        dateFormat: document.getElementById("pytd-cfg-datefmt").value,
        targetAllocations: rows,
      };
      const res = await apiPost("/api/portfolio-ytd/settings", payload);
      PYTD.state = res.state;
      PYTD.report = res.report;
      renderAll();
      notify("✅ הגדרות ההקצאה והתצוגה נשמרו!");
    } catch (err) {
      alert("שגיאה בשמירת הגדרות: " + err.message);
    }
  };
})();
