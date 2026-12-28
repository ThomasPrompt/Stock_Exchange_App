/**
 * Trading Matrix Dashboard Client Logic
 * Multi-Agent Watchlist Hub & Grounded Knowledge Base
 */

let currentTicker = "NVDA";
let frameworksData = null;
let currentAnalysisData = null;


const DOC_TITLES = {
  "01_Fundamental_and_Forensic_Valuation_Framework.md": "01. מחקר פונדמנטלי & פורנזי (M-Score, Z-Score, חפיר)",
  "02_Technical_Momentum_and_Systematic_Execution_Framework.md": "02. מומנטום, תבניות & מודל זמנים ומהירות הון",
  "03_Master_Execution_Checklist.md": "03. צ'ק-ליסט ביצוע מאסטר לסוחר",
  "04_Mark_Minervini_Master_Summary.md": "04. מארק מינרוויני - מדריך מאסטר מלא (SEPA, VCP)",
  "05_Thomas_Bulkowski_Encyclopedia_Patterns_Guide.md": "05. תומס בולקובסקי - אנציקלופדיית התבניות המלאה",
  "06_MIT_and_Academic_Papers_Foundations.md": "06. מחקרי MIT & סנטה פה - התיקוף המתמטי והאקדמי",
  "07_Micha_Stocks_Complete_Methodology_and_Transcript.md": "07. שיטת מיכוש - מתודולוגיה מלאה ועקרונות",
  "תמלול שיטת מיכוש - מיכה סטוקס.txt": "📄 תמלול מלא של שיטת מיכוש (טקסט מקור מקורי)"
};

document.addEventListener("DOMContentLoaded", () => {
  // Desktop window enhancements: show "Open in Browser" button & route external links cleanly
  const isDesktopWindow = new URLSearchParams(window.location.search).get("desktop") === "1";
  if (isDesktopWindow) {
    const extBtn = document.getElementById("btn-open-external-browser");
    if (extBtn) extBtn.classList.remove("hidden");

    document.addEventListener("click", (ev) => {
      const anchor = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
      if (!anchor) return;
      const href = anchor.getAttribute("href") || "";
      if ((anchor.target === "_blank" || /^https?:\/\//i.test(href)) && !href.startsWith(window.location.origin)) {
        ev.preventDefault();
        fetch("/api/system/open-external", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: href }),
        }).catch(() => window.open(href, "_blank"));
      }
    });
  }

  // Initialize Global Portfolio Budget & Sizing Toolbar
  initGlobalBudget();
  // Load Watchlist cards by default on home screen
  loadWatchlistCards();
  // Check AI engine status
  checkAIStatus();
  // Preload frameworks in background
  fetchFrameworks();
});

let _cachedAIConfigMeta = null;

async function openInSystemBrowser() {
  const cleanUrl = window.location.origin + "/";
  try {
    await fetch("/api/system/open-external", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: cleanUrl }),
    });
  } catch (e) {
    window.open(cleanUrl, "_blank");
  }
}
window.openInSystemBrowser = openInSystemBrowser;

async function checkAIStatus() {
  try {
    const res = await fetch("/api/ai/status");
    const st = await res.json();
    const textEl = document.getElementById("engine-status-text");
    const badgeEl = document.getElementById("header-engine-badge");
    if (textEl && badgeEl) {
      if (st.is_connected) {
        textEl.textContent = `🤖 ${st.display_name}`;
        badgeEl.title = `מודל AI מחובר: ${st.display_name}. לחץ לשינוי הגדרות AI`;
      } else {
        textEl.textContent = `⚡ מנוע: עצמאי (ללא תלות)`;
        badgeEl.title = `המערכת פועלת 100% במצב עצמאי מקומי ללא עלות. לחץ לחיבור מודל AI אישי`;
      }
    }
  } catch (e) {
    console.debug("AI status fetch error:", e);
  }
}

async function openAISettingsModal() {
  const modal = document.getElementById("ai-settings-modal");
  if (!modal) return;
  try {
    const res = await fetch("/api/ai/config");
    _cachedAIConfigMeta = await res.json();
  } catch (e) {
    _cachedAIConfigMeta = { provider: "none", model_name: "", ollama_base_url: "http://localhost:11434" };
  }

  const sel = document.getElementById("ai-provider-select");
  const modelIn = document.getElementById("ai-model-name-input");
  const ollamaIn = document.getElementById("ai-ollama-url-input");
  const keyIn = document.getElementById("ai-api-key-input");

  if (sel) sel.value = (_cachedAIConfigMeta.provider || "none").toLowerCase();
  if (modelIn) modelIn.value = _cachedAIConfigMeta.model_name || "";
  if (ollamaIn) ollamaIn.value = _cachedAIConfigMeta.ollama_base_url || "http://localhost:11434";
  if (keyIn) keyIn.value = "";

  onAIProviderChange();
  modal.classList.remove("hidden");
}
window.openAISettingsModal = openAISettingsModal;

function closeAISettingsModal() {
  const modal = document.getElementById("ai-settings-modal");
  if (modal) modal.classList.add("hidden");
}
window.closeAISettingsModal = closeAISettingsModal;

function onAIProviderChange() {
  const sel = document.getElementById("ai-provider-select");
  const provider = sel ? sel.value : "none";
  const keyGroup = document.getElementById("ai-key-group");
  const ollamaGroup = document.getElementById("ai-ollama-group");
  const modelGroup = document.getElementById("ai-model-group");
  const keyLabel = document.getElementById("ai-key-label");
  const keyIn = document.getElementById("ai-api-key-input");
  const keyHint = document.getElementById("ai-key-saved-hint");

  const meta = _cachedAIConfigMeta || {};
  const needsKey = ["openai", "anthropic", "gemini"].includes(provider);

  if (keyGroup) keyGroup.classList.toggle("hidden", !needsKey);
  if (ollamaGroup) ollamaGroup.classList.toggle("hidden", provider !== "ollama");
  if (modelGroup) modelGroup.classList.toggle("hidden", provider === "none");

  if (needsKey && keyLabel && keyIn && keyHint) {
    const labels = {
      openai: ["מפתח OpenAI API:", "sk-proj-...", meta.has_openai_key, meta.openai_key_masked],
      anthropic: ["מפתח Anthropic API:", "sk-ant-...", meta.has_anthropic_key, meta.anthropic_key_masked],
      gemini: ["מפתח Google Gemini API:", "AIza...", meta.has_gemini_key, meta.gemini_key_masked],
    }[provider];
    keyLabel.textContent = labels[0];
    keyIn.placeholder = labels[2] ? "השאר ריק לשמירת המפתח הקיים" : labels[1];
    keyHint.textContent = labels[2] ? `✅ מפתח שמור במערכת (${labels[3]})` : "";
    keyIn.value = "";
  }
}
window.onAIProviderChange = onAIProviderChange;

async function saveAISettingsForm() {
  const sel = document.getElementById("ai-provider-select");
  const provider = sel ? sel.value : "none";
  const modelIn = document.getElementById("ai-model-name-input");
  const ollamaIn = document.getElementById("ai-ollama-url-input");
  const keyIn = document.getElementById("ai-api-key-input");
  const meta = _cachedAIConfigMeta || {};

  const payload = {
    provider,
    model_name: modelIn ? modelIn.value.trim() : "",
    ollama_base_url: ollamaIn ? ollamaIn.value.trim() : "http://localhost:11434",
  };

  const typedKey = keyIn ? keyIn.value.trim() : "";
  if (provider === "openai") {
    payload.openai_api_key = typedKey || (meta.has_openai_key ? "__KEEP__" : "");
  } else if (provider === "anthropic") {
    payload.anthropic_api_key = typedKey || (meta.has_anthropic_key ? "__KEEP__" : "");
  } else if (provider === "gemini") {
    payload.gemini_api_key = typedKey || (meta.has_gemini_key ? "__KEEP__" : "");
  }

  try {
    const res = await fetch("/api/ai/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!data.success) throw new Error(data.error || "שמירת ההגדרות נכשלה");
    closeAISettingsModal();
    await checkAIStatus();
    if (typeof showToastNotification === "function") {
      showToastNotification("✅ הגדרות מנוע ה-AI נשמרו בהצלחה!");
    }
  } catch (err) {
    alert("שגיאה בשמירת הגדרות AI: " + err.message);
  }
}
window.saveAISettingsForm = saveAISettingsForm;

function switchTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach(btn => btn.classList.remove("active"));
  document.querySelectorAll(".tab-content").forEach(content => content.classList.remove("active"));

  const targetBtn = document.getElementById(`tab-btn-${tabId}`);
  const targetContent = document.getElementById(`tab-${tabId}`);
  
  if (targetBtn) targetBtn.classList.add("active");
  if (targetContent) targetContent.classList.add("active");

  if (tabId === "watchlist") {
    const activeSort = localStorage.getItem("watchlist_active_sort") || "custom";
    applyWatchlistSort(activeSort, false);
    initWatchlistDragAndDrop();
  } else if (tabId === "scanner") {
    loadScannerResults();
  } else if (tabId === "wealth") {
    loadPortfolioHeat();
    loadCapitalAllocator();
    loadCashflowDashboard();
    loadPostmortemDashboard();
  } else if (tabId === "frameworks" && !frameworksData) {
    fetchFrameworks();
  } else if (tabId === "portfolio-ytd" && typeof window.initPortfolioYtdTab === "function") {
    window.initPortfolioYtdTab();
  }
}

// ==========================================
// WATCHLIST CARDS HUB (המסך הראשי)
// ==========================================
window.currentWatchlistCards = [];
window.watchlistSortable = null;

async function loadWatchlistCards(forceRefresh = false) {
  const loading = document.getElementById("watchlist-loading");
  const grid = document.getElementById("watchlist-cards-grid");

  loading.classList.remove("hidden");
  if (forceRefresh || grid.children.length === 0) {
    grid.classList.add("hidden");
  }

  try {
    const minProfit = localStorage.getItem("global_min_profit") || "10";
    const refreshParam = forceRefresh ? "refresh=true&" : "";
    const url = `/api/watchlist/cards?${refreshParam}min_profit=${encodeURIComponent(minProfit)}`;
    const res = await fetch(url);
    const data = await res.json();
    window.currentWatchlistCards = data.cards || [];
    
    // Apply user's last saved sort mode (defaults to 'custom')
    const activeSort = localStorage.getItem("watchlist_active_sort") || "custom";
    applyWatchlistSort(activeSort, false);
    
    grid.classList.remove("hidden");
  } catch (err) {
    console.error("Watchlist error:", err);
    grid.innerHTML = `<div class="empty-state">שגיאה בטעינת כרטיסיות המעקב: ${err.message}</div>`;
    grid.classList.remove("hidden");
  } finally {
    loading.classList.add("hidden");
  }
}

function renderWatchlistCards(cards) {
  const grid = document.getElementById("watchlist-cards-grid");
  grid.innerHTML = "";

  const countBadge = document.getElementById("watchlist-count-badge");
  if (countBadge) {
    countBadge.textContent = `${(cards || []).length} מניות`;
  }

  if (!cards || cards.length === 0) {
    grid.innerHTML = `<div class="empty-state">אין מניות ברשימת המעקב. הוסף סימול ראשון למעלה!</div>`;
    return;
  }

  cards.forEach(card => {
    if (card.error) {
      const errCard = document.createElement("div");
      errCard.className = "stock-card";
      errCard.dataset.symbol = card.symbol;
      errCard.innerHTML = `
        <div class="card-top">
          <div class="card-symbol-box">
            <div class="card-symbol-row">
              <span class="card-drag-handle" title="גרור כדי לשנות סדר כרטיסיות">⋮⋮</span>
              <span class="card-symbol">${card.symbol}</span>
            </div>
          </div>
          <button class="card-delete-btn" title="הסר ממעקב" onclick="promptDeleteTicker('${card.symbol}', event)">✕</button>
        </div>
        <p style="color: #f87171; font-size: 0.85rem; margin: 1rem 0;">שגיאה במשיכת נתונים: ${card.error}</p>
        <!-- Delete Confirmation Overlay -->
        <div class="card-delete-confirm-overlay hidden" id="del-overlay-${card.symbol}">
          <span class="del-confirm-text">להסיר את ${card.symbol} מרשימת המעקב?</span>
          <div class="del-confirm-actions">
            <button class="btn-confirm-delete" onclick="confirmDeleteTicker('${card.symbol}', event)">כן, הסר</button>
            <button class="btn-cancel-delete" onclick="cancelDeleteTicker('${card.symbol}', event)">ביטול</button>
          </div>
        </div>
      `;
      grid.appendChild(errCard);
      return;
    }

    const isGreen = card.status_color.includes("🟢");
    const isBlue = card.status_color.includes("🔵");
    const isPurple = card.status_color.includes("🟣");
    const isAmber = card.status_color.includes("🟡");
    const badgeClass = isGreen ? "badge-green" : (isPurple ? "badge-purple" : (isBlue ? "badge-blue" : (isAmber ? "badge-amber" : "badge-red")));

    const tt = card.thesis_tracking || {};
    const isOrderPlaced = Boolean(tt.order_placed);
    const lcCode = tt.lifecycle_code || "";
    const stopUpd = tt.stop_update_needed || null;
    const isStopHit = Boolean(tt.stop_hit || lcCode === "STOPPED_OUT");

    let shortActionBadge = `${card.action.split(" ")[0]} ${card.action.split(" ")[1] || ""}`.trim();
    if (isOrderPlaced && isStopHit) {
      shortActionBadge = "🚨 הסטופ שלך נפרץ!";
    } else if (isOrderPlaced && stopUpd && stopUpd.required) {
      shortActionBadge = `🛡️ הזז סטופ ל-$${Number(stopUpd.recommended_stop).toFixed(2)}`;
    } else if (isOrderPlaced && tt.near_stop_warning) {
      shortActionBadge = "⚠️ קרוב לסטופ!";
    } else if (isOrderPlaced && (lcCode === "TRIGGERED" || lcCode === "TP1_HIT" || lcCode === "TP2_HIT")) {
      shortActionBadge = lcCode === "TP2_HIT" ? "🏆 פעיל שלי (TP2)" : (lcCode === "TP1_HIT" ? "🎯 פעיל שלי (TP1)" : "🚀 בטרייד פעיל שלי");
    } else if (isOrderPlaced && lcCode === "ORDER_PENDING") {
      shortActionBadge = "📌 הוראה ממתינה";
    } else if (!isOrderPlaced && lcCode === "THESIS_RUNNING_MISSED") {
      const pnlPiv = Number(tt.pnl_from_pivot || 0);
      shortActionBadge = `📈 התזה רצה (${pnlPiv >= 0 ? '+' : ''}${pnlPiv.toFixed(1)}%)`;
    } else if (!isOrderPlaced && lcCode === "ENTRY_RECOMMENDED") {
      shortActionBadge = "🎯 פרצה — בחלון כניסה";
    } else if (!isOrderPlaced && (lcCode === "THESIS_STOPPED_OUT" || lcCode === "THESIS_BASE_BROKEN")) {
      shortActionBadge = "❌ התזה נכשלה";
    } else if (!isOrderPlaced && lcCode === "THESIS_RETESTING") {
      shortActionBadge = "🔄 בדיקה חוזרת";
    } else if (!isOrderPlaced && lcCode === "WATCHLIST_PENDING") {
      shortActionBadge = Number(tt.current_score || 0) < 4.8 ? "⚠️ ציון נחלש" : "👀 ממתינה לפריצה";
    }

    let alertHtml = '';
    let alertCardClass = '';
    if (card.action_alert && card.action_alert.active) {
      const al = card.action_alert;
      alertCardClass = `has-action-alert alert-border-${al.severity}`;
      const directive = al.short_directive || al.action_command;
      const stopMoveBtnHtml = (al.type === "MOVE_STOP_REQUIRED" && al.recommended_stop) ? `
        <button class="btn-confirm-stop-move" onclick="confirmStopMove('${card.symbol}', ${Number(al.recommended_stop).toFixed(2)}, event)" title="לחץ לאחר שהזזת את קו הסטופ ב-TradingView">
          ✅ עדכנתי סטופ ל-$${Number(al.recommended_stop).toFixed(2)}
        </button>
      ` : '';
      alertHtml = `
        <div class="card-action-alert-banner alert-banner-${al.severity}">
          <div class="alert-banner-header">
            <span class="alert-pulse-dot"></span>
            <span class="alert-banner-icon">${al.icon}</span>
            <span class="alert-banner-badge" title="${al.headline}">${al.badge}</span>
          </div>
          <div class="alert-banner-directive">
            <span class="alert-directive-tag">פעולה:</span>
            <span class="alert-directive-text" title="${directive}">${directive}</span>
          </div>
          ${stopMoveBtnHtml}
        </div>
      `;
    } else {
      alertHtml = `
        <div class="card-action-alert-banner alert-banner-neutral">
          <div class="alert-banner-header">
            <span class="alert-banner-icon">🛡️</span>
            <span class="alert-banner-badge">מעקב שגרתי: מבנה תקין</span>
          </div>
          <div class="alert-banner-directive">
            <span class="alert-directive-tag-neutral">סטטוס:</span>
            <span class="alert-directive-text-neutral">בתוך בסיס המחיר, ללא טריגר מיידי</span>
          </div>
        </div>
      `;
    }

    const globalAccount = parseFloat(localStorage.getItem("global_account_size") || "40000");
    const globalRiskPct = parseFloat(localStorage.getItem("global_risk_pct") || "1.75");
    const globalMinProfit = parseFloat(localStorage.getItem("global_min_profit") || "10");
    const maxRiskDollars = globalAccount * (globalRiskPct / 100);
    const entryRef = (card.entry_price && card.entry_price > card.price) ? card.entry_price : card.price;
    const riskPerShare = Math.max(entryRef - card.stop_loss, 0.01);
    let sharesToBuy = Math.floor(maxRiskDollars / riskPerShare);
    const maxEquityShares = Math.floor((globalAccount * 0.25) / Math.max(entryRef, 0.01));
    if (maxEquityShares > 0 && sharesToBuy > maxEquityShares) {
      sharesToBuy = maxEquityShares;
    }
    const totalCost = sharesToBuy * entryRef;
    const actualRiskDollars = (sharesToBuy * riskPerShare) + 16; // includes $8 buy + $8 stop sell
    const tp2Gain = (card.tp2_gain_pct !== undefined && card.tp2_gain_pct !== 0) ? card.tp2_gain_pct : ((card.take_profit_2 && entryRef) ? parseFloat(((card.take_profit_2 - entryRef) / entryRef * 100).toFixed(1)) : null);
    const grossTp2Profit = (card.take_profit_2 && entryRef) ? Math.max(sharesToBuy * (card.take_profit_2 - entryRef), 0) : 0;
    const estCommTp2 = totalCost >= 6000 ? 32 : (totalCost >= 2500 ? 24 : 16);
    const netTp2Dollars = grossTp2Profit > 0 ? Math.max(grossTp2Profit - estCommTp2, 0) * 0.75 : 0;
    const isProfitAdequate = (card.is_profit_adequate !== false) && (tp2Gain === null || tp2Gain >= globalMinProfit);

    const el = document.createElement("div");
    el.className = `stock-card ${alertCardClass}`;
    el.dataset.symbol = card.symbol;
    el.innerHTML = `
      <div class="card-top">
        <div class="card-symbol-box">
          <div class="card-symbol-row">
            <span class="card-drag-handle" title="גרור כדי לשנות סדר כרטיסיות">
              <span>⋮⋮</span>
              <span>גרור</span>
            </span>
            <span class="card-symbol">${card.symbol}</span>
          </div>
          <span class="card-price">$${card.price.toFixed(2)}</span>
          ${card.thesis_tracking ? `
            <div class="wl-thesis-badge" title="מחזור חיי תזה: יום ${card.thesis_tracking.days_active}">
              <span>🧭 יום ${card.thesis_tracking.days_active}</span>
              <span style="color: ${card.thesis_tracking.price_change_pct >= 0 ? '#34d399' : '#f87171'};">
                ${card.thesis_tracking.price_change_pct >= 0 ? '+' : ''}${card.thesis_tracking.price_change_pct}%
              </span>
            </div>
          ` : ''}
        </div>
        <button class="card-delete-btn" title="הסר ממעקב" onclick="promptDeleteTicker('${card.symbol}', event)">✕</button>
      </div>

      <div class="card-badge-row">
        <div class="action-badge ${badgeClass}">
          <span>●</span>
          <span>${shortActionBadge}</span>
        </div>
        <div class="card-score-mini">
          <span>${card.score}</span>
        </div>
      </div>

      <div class="order-toggle-row ${isOrderPlaced && isStopHit ? 'order-stop-hit' : (isOrderPlaced ? 'order-active' : '')}" onclick="event.stopPropagation()">
        <label class="order-switch" title="הפעל רק אם העברת בפועל הוראה ב-TradingView / ברוקר">
          <input type="checkbox" ${isOrderPlaced ? 'checked' : ''} onchange="toggleBrokerOrder('${card.symbol}', this.checked, event)" />
          <span class="order-slider"></span>
        </label>
        <span class="order-toggle-text">
          ${isOrderPlaced && isStopHit ? '🚨 סטופ נפרץ — כבה לאחר סגירה' : (isOrderPlaced ? '✅ הוראה שלי בברוקר' : '👀 תזה במעקב (לא נכנסתי)')}
        </span>
        <button class="btn-card-reset-mini" onclick="resetTickerThesis('${card.symbol}', event)" title="אפס זיכרון ובצע ניתוח חדש מאפס לפי הגרף של היום">🔄 מאפס</button>
      </div>

      <div class="card-mini-badges">
        ${card.rs_rating ? `
          <span class="card-mini-badge" style="background: rgba(56,189,248,0.15); color: #7dd3fc; border-color: rgba(56,189,248,0.35);" title="דירוג עוצמה יחסית משוקלל מול השוק (RS Rating 1-99)">⚡ RS ${card.rs_rating}/99</span>
        ` : ''}
        ${card.congress_intel && card.congress_intel.has_trades ? `
          <span class="card-mini-badge badge-congress" title="${card.congress_intel.summary}">🏛️ קונגרס/פנים (${card.congress_intel.total_filings || (card.congress_intel.trades ? card.congress_intel.trades.length : 0)})</span>
        ` : ''}
        ${card.monte_carlo && card.monte_carlo.executed ? `
          <span class="card-mini-badge badge-mc" title="מונטה קרלו: ${(card.monte_carlo.target_win_pct || card.monte_carlo.win_rate_tp1_pct || 0).toFixed(1)}% הצלחה TP1">🎰 MC ${(card.monte_carlo.target_win_pct || card.monte_carlo.win_rate_tp1_pct || 0).toFixed(1)}%</span>
        ` : ''}
        ${card.backtest && card.backtest.executed && card.backtest.total_trades > 0 ? `
          <span class="card-mini-badge" style="background: ${card.backtest.win_rate_pct >= 55 ? 'rgba(16,185,129,0.18)' : 'rgba(245,158,11,0.18)'}; color: ${card.backtest.win_rate_pct >= 55 ? '#6ee7b7' : '#fcd34d'}; border-color: ${card.backtest.win_rate_pct >= 55 ? 'rgba(16,185,129,0.35)' : 'rgba(245,158,11,0.35)'};" title="${card.backtest.summary}">⏪ BT: ${card.backtest.win_rate_pct.toFixed(0)}% (${card.backtest.wins}/${card.backtest.total_trades})</span>
        ` : ''}
        ${card.mc_arbiter_feedback ? `
          <span class="card-mini-badge" style="background: ${card.mc_arbiter_feedback.points < 0 ? 'rgba(239,68,68,0.2)' : 'rgba(16,185,129,0.2)'}; color: ${card.mc_arbiter_feedback.points < 0 ? '#fca5a5' : '#6ee7b7'}; border-color: ${card.mc_arbiter_feedback.points < 0 ? 'rgba(239,68,68,0.4)' : 'rgba(16,185,129,0.4)'};" title="${card.mc_arbiter_feedback.reason}">
            ${card.mc_arbiter_feedback.points < 0 ? '📉 MC הפחית' : '🚀 MC חיזק'} ${Math.abs(card.mc_arbiter_feedback.points)} נק'
          </span>
        ` : ''}
        ${!isProfitAdequate ? `
          <span class="card-mini-badge" style="background: rgba(239,68,68,0.2); color: #fca5a5; border-color: rgba(239,68,68,0.4);" title="${card.profit_note || `יעד רווח מדוד TP2 נמוך מ-${globalMinProfit}%`}">
            ⚠️ רווח מדוד נמוך מ-${globalMinProfit}%
          </span>
        ` : (tp2Gain ? `
          <span class="card-mini-badge" style="background: rgba(16,185,129,0.15); color: #6ee7b7; border-color: rgba(16,185,129,0.3);" title="יעד רווח מדוד TP2 (+${tp2Gain}%) עומד ברף המבוקש (${globalMinProfit}%)">
            🎯 רווח TP2: +${tp2Gain}%
          </span>
        ` : '')}
        ${card.earnings_info && card.earnings_info.days_until !== null && card.earnings_info.days_until !== undefined && card.earnings_info.days_until >= 0 && card.earnings_info.days_until <= 14 ? `
          <span class="card-mini-badge" style="background: rgba(239,68,68,0.2); color: #fca5a5; border-color: rgba(239,68,68,0.4);" title="דוחות עוד ${card.earnings_info.days_until} ימים">📅 דוחות: ${card.earnings_info.days_until} י'</span>
        ` : ''}
      </div>

      ${alertHtml}

      <div class="card-metrics-grid">
        <div class="card-metric-item">
          <span class="card-metric-label">עוגן SMA 150</span>
          <span class="card-metric-val">+${card.dist_sma_150.toFixed(1)}%</span>
        </div>
        <div class="card-metric-item">
          <span class="card-metric-label">נפח RVOL</span>
          <span class="card-metric-val">${card.rvol.toFixed(2)}x</span>
        </div>
        <div class="card-metric-item">
          <span class="card-metric-label">מרחק משיא 52</span>
          <span class="card-metric-val">-${card.dist_52w_high.toFixed(1)}%</span>
        </div>
        <div class="card-metric-item">
          <span class="card-metric-label">${isStopHit ? '🚨 סטופ שנפרץ' : (isOrderPlaced && tt.active_stop && tt.baseline_stop && tt.active_stop > tt.baseline_stop ? '🛡️ סטופ פעיל (מעודכן)' : (isOrderPlaced ? '🛡️ סטופ פעיל בברוקר' : '🛡️ סטופ מוצע להגנה'))}</span>
          <span class="card-metric-val" style="color: ${isStopHit ? '#ef4444' : (isOrderPlaced && tt.active_stop && tt.baseline_stop && tt.active_stop >= tt.baseline_pivot ? '#34d399' : '#f87171')};">$${card.stop_loss.toFixed(2)} (${card.risk_pct >= 0 ? '-' : '+'}${Math.abs(card.risk_pct).toFixed(1)}%)</span>
        </div>
      </div>

      <!-- Live Position Sizing & Budget Box for Card -->
      <div class="card-budget-mini-box">
        <div class="cbm-row">
          <span class="cbm-label">🎯 תקציב מומלץ:</span>
          <span class="cbm-val highlight-cyan">${sharesToBuy} מניות ($${totalCost.toLocaleString(undefined, {maximumFractionDigits: 0})})</span>
          ${totalCost > 0 && totalCost < 1350 ? `<span class="cbm-val" style="color:#fbbf24;">⚠️ עמלת $16 יקרה</span>` : ''}
        </div>
        <div class="cbm-row">
          <span class="cbm-label">🛡️ סיכון בסטופ (כולל $16):</span>
          <span class="cbm-val" style="color: #f87171;">-$${actualRiskDollars.toFixed(0)}</span>
          <span class="cbm-sep">|</span>
          <span class="cbm-label">💵 נטו בכיס (TP2):</span>
          <span class="cbm-val" style="color: ${tp2Gain && tp2Gain >= globalMinProfit ? '#34d399' : '#f87171'};">
            +$${netTp2Dollars.toFixed(0)} (${tp2Gain ? `+${tp2Gain}%` : '--'}) ${!isProfitAdequate ? `⚠️ (<${globalMinProfit}%)` : '✅'}
          </span>
        </div>
      </div>

      <button class="card-open-btn" onclick="openStockAnalysis('${card.symbol}')">
        <span>🔍 פתח אנליזה מלאה ותוכנית מסחר</span>
      </button>

      <!-- Delete Confirmation Overlay -->
      <div class="card-delete-confirm-overlay hidden" id="del-overlay-${card.symbol}">
        <span class="del-confirm-text">להסיר את ${card.symbol} מרשימת המעקב?</span>
        <div class="del-confirm-actions">
          <button class="btn-confirm-delete" onclick="confirmDeleteTicker('${card.symbol}', event)">כן, הסר</button>
          <button class="btn-cancel-delete" onclick="cancelDeleteTicker('${card.symbol}', event)">ביטול</button>
        </div>
      </div>
    `;
    grid.appendChild(el);
  });

  // Initialize Drag & Drop for reordering
  initWatchlistDragAndDrop();
}

function showToastNotification(text) {
  const container = document.getElementById("toast-container") || document.body;
  const toast = document.createElement("div");
  toast.className = "toast-msg";
  toast.innerHTML = text;
  container.appendChild(toast);
  setTimeout(() => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  }, 3200);
}

async function handleAddTicker(e) {
  if (e) {
    if (e.preventDefault) e.preventDefault();
    if (e.stopPropagation) e.stopPropagation();
  }
  const input = document.getElementById("add-ticker-input");
  if (!input) return;
  const val = input.value.trim().toUpperCase();
  if (!val) {
    input.focus();
    return;
  }

  const btn = document.getElementById("btn-add-ticker");
  const originalText = btn ? btn.innerHTML : "+ הוסף למעקב";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<span>⏳ מוסיף ${val}...</span>`;
  }

  try {
    input.value = "";
    const res = await fetch("/api/watchlist/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: val })
    });
    const d = await res.json();
    if (!d.success) {
      alert("שגיאה בהוספת מניה: " + (d.error || "לא ניתן להוסיף"));
      return;
    }

    // Prepend newly added ticker to custom sort order so it is #1 on top
    let savedOrder = [];
    try {
      const stored = localStorage.getItem("watchlist_order");
      if (stored) savedOrder = JSON.parse(stored);
    } catch (e) {}
    savedOrder = [val, ...savedOrder.filter(s => s !== val)];
    localStorage.setItem("watchlist_order", JSON.stringify(savedOrder));
    localStorage.setItem("watchlist_active_sort", "custom");
    updateSortPillActive("custom");

    // Fast load: existing cards return cached instantly, new card analyzed
    await loadWatchlistCards(false);

    showToastNotification(`✅ המניה ${val} נוספה בהצלחה למעקב!`);

    setTimeout(() => {
      const newCard = document.querySelector(`.stock-card[data-symbol="${val}"]`);
      if (newCard) {
        newCard.scrollIntoView({ behavior: "smooth", block: "center" });
        newCard.classList.add("card-highlight-pulse");
        setTimeout(() => newCard.classList.remove("card-highlight-pulse"), 3500);
      }
    }, 150);

  } catch (err) {
    alert("שגיאה בהוספת מניה: " + err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = originalText;
    }
  }
}

function promptDeleteTicker(ticker, e) {
  if (e) e.stopPropagation();
  const overlay = document.getElementById(`del-overlay-${ticker}`);
  if (overlay) overlay.classList.remove("hidden");
}

function cancelDeleteTicker(ticker, e) {
  if (e) e.stopPropagation();
  const overlay = document.getElementById(`del-overlay-${ticker}`);
  if (overlay) overlay.classList.add("hidden");
}

async function confirmDeleteTicker(ticker, e) {
  if (e) e.stopPropagation();
  const grid = document.getElementById("watchlist-cards-grid");
  const cardEl = grid.querySelector(`.stock-card[data-symbol="${ticker}"]`);

  // Instant optimistic removal from UI with smooth fade/scale animation
  if (cardEl) {
    cardEl.style.transition = "all 0.25s ease-out";
    cardEl.style.transform = "scale(0.8)";
    cardEl.style.opacity = "0";
    setTimeout(() => {
      cardEl.remove();
      if (grid.querySelectorAll(".stock-card").length === 0) {
        grid.innerHTML = `<div class="empty-state">אין מניות ברשימת המעקב. הוסף סימול ראשון למעלה!</div>`;
      }
    }, 250);
  }

  // Update in-memory state, badge count, and localStorage
  if (window.currentWatchlistCards) {
    window.currentWatchlistCards = window.currentWatchlistCards.filter(c => c.symbol !== ticker);
    const newOrder = window.currentWatchlistCards.map(c => c.symbol);
    localStorage.setItem("watchlist_order", JSON.stringify(newOrder));
    const countBadge = document.getElementById("watchlist-count-badge");
    if (countBadge) countBadge.textContent = `${window.currentWatchlistCards.length} מניות`;
  }

  // Background server sync
  try {
    const res = await fetch("/api/watchlist/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: ticker })
    });
    const d = await res.json();
    if (!d.success) {
      console.error("Failed to delete ticker:", d.error);
      loadWatchlistCards();
    } else if (Array.isArray(d.watchlist)) {
      localStorage.setItem("watchlist_order", JSON.stringify(d.watchlist));
      const countBadge = document.getElementById("watchlist-count-badge");
      if (countBadge) countBadge.textContent = `${d.watchlist.length} מניות`;
      showToastNotification(`🗑️ ${ticker} הוסרה מהמעקב (נותרו ${d.watchlist.length} מניות)`);
    }
  } catch (err) {
    console.error("Error removing ticker:", err);
    loadWatchlistCards();
  }
}

// Fallback/direct alias
function deleteTicker(ticker, e) {
  promptDeleteTicker(ticker, e);
}

// ==========================================
// WATCHLIST SORTING (AUTOMATIC & CUSTOM)
// ==========================================
function updateSortPillActive(sortType) {
  document.querySelectorAll(".sort-pill").forEach(pill => pill.classList.remove("active"));
  const activeBtn = document.getElementById(`sort-pill-${sortType}`);
  if (activeBtn) activeBtn.classList.add("active");
}

function applyWatchlistSort(sortType, saveToBackend = true) {
  updateSortPillActive(sortType);
  localStorage.setItem("watchlist_active_sort", sortType);

  if (!window.currentWatchlistCards || window.currentWatchlistCards.length === 0) return;

  const cards = [...window.currentWatchlistCards];

  if (sortType === "profit") {
    // Sort by TP2 measured potential gain percentage descending (highest upside first)
    cards.sort((a, b) => {
      const profitA = parseFloat(a.tp2_gain_pct !== undefined ? a.tp2_gain_pct : ((a.take_profit_2 && a.price) ? ((a.take_profit_2 - a.price) / a.price * 100) : 0)) || 0;
      const profitB = parseFloat(b.tp2_gain_pct !== undefined ? b.tp2_gain_pct : ((b.take_profit_2 && b.price) ? ((b.take_profit_2 - b.price) / b.price * 100) : 0)) || 0;
      return profitB - profitA;
    });
  } else if (sortType === "recommended") {
    // 1) Green recommendations first, then Amber, then Red
    // 2) Within each color, sort by score descending
    cards.sort((a, b) => {
      const colorRank = (c) => {
        if (!c.status_color) return 0;
        if (c.status_color.includes("🟢")) return 3;
        if (c.status_color.includes("🟡")) return 2;
        return 1;
      };
      const diffColor = colorRank(b) - colorRank(a);
      if (diffColor !== 0) return diffColor;

      const scoreA = parseFloat((a.score || "0").split("/")[0]) || 0;
      const scoreB = parseFloat((b.score || "0").split("/")[0]) || 0;
      return scoreB - scoreA;
    });
  } else if (sortType === "pivot") {
    // Distance from 52w high / Pivot ascending (closest first)
    cards.sort((a, b) => {
      const distA = Math.abs(a.dist_52w_high !== undefined ? a.dist_52w_high : 999);
      const distB = Math.abs(b.dist_52w_high !== undefined ? b.dist_52w_high : 999);
      return distA - distB;
    });
  } else if (sortType === "rvol") {
    // Relative volume descending (highest volume first)
    cards.sort((a, b) => (b.rvol || 0) - (a.rvol || 0));
  } else if (sortType === "alpha") {
    // Alphabetical A-Z by symbol
    cards.sort((a, b) => a.symbol.localeCompare(b.symbol));
  } else if (sortType === "custom") {
    // If user has a saved custom order, apply it
    const savedOrderJson = localStorage.getItem("watchlist_order");
    if (savedOrderJson) {
      try {
        const savedOrder = JSON.parse(savedOrderJson);
        const map = new Map(cards.map(c => [c.symbol, c]));
        const ordered = [];
        savedOrder.forEach(sym => {
          if (map.has(sym)) {
            ordered.push(map.get(sym));
            map.delete(sym);
          }
        });
        // Append any newly added tickers not yet in savedOrder
        map.forEach(val => ordered.push(val));
        cards.length = 0;
        cards.push(...ordered);
      } catch (e) {
        console.warn("Error parsing saved watchlist order:", e);
      }
    }
  }

  window.currentWatchlistCards = cards;
  renderWatchlistCards(cards);

  if (saveToBackend && sortType !== "custom") {
    const newOrder = cards.map(c => c.symbol);
    localStorage.setItem("watchlist_order", JSON.stringify(newOrder));
    saveWatchlistOrder(newOrder);
  }
}

// ==========================================
// FLUID SORTABLEJS DRAG & DROP
// ==========================================
// ==========================================
// PURE 2D CSS GRID FLIP DRAG & DROP
// ==========================================
function initWatchlistDragAndDrop() {
  const grid = document.getElementById("watchlist-cards-grid");
  if (!grid) return;

  // Clean up any previous listener
  if (grid.__gridDndCleanup) {
    grid.__gridDndCleanup();
  }

  let isDragging = false;
  let activeCard = null;
  let placeholder = null;
  let ghostEl = null;
  let startX = 0, startY = 0;
  let offsetX = 0, offsetY = 0;
  let lastTargetCard = null;
  let isPointerDown = false;

  const onPointerDown = (e) => {
    // Only primary button
    if (e.button !== 0) return;

    // Ignore interactive elements
    const interactive = e.target.closest('button, a, input, select, textarea, .card-open-btn, .card-delete-btn, .card-delete-confirm-overlay, .btn-confirm-delete, .btn-cancel-delete');
    if (interactive) return;

    const card = e.target.closest('.stock-card');
    if (!card || card.parentNode !== grid) return;

    isPointerDown = true;
    activeCard = card;
    startX = e.clientX;
    startY = e.clientY;

    const rect = card.getBoundingClientRect();
    offsetX = e.clientX - rect.left;
    offsetY = e.clientY - rect.top;

    window.addEventListener('pointermove', onPointerMove, { passive: false });
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('pointercancel', onPointerUp);
  };

  const onPointerMove = (e) => {
    if (!isPointerDown || !activeCard) return;

    const dist = Math.hypot(e.clientX - startX, e.clientY - startY);

    if (!isDragging) {
      if (dist < 5) return; // 5px threshold to distinguish click from drag
      isDragging = true;
      document.body.classList.add('is-dragging-card');
      updateSortPillActive('custom');

      const cardRect = activeCard.getBoundingClientRect();

      // Create floating ghost element
      ghostEl = activeCard.cloneNode(true);
      ghostEl.className = 'stock-card grid-drag-ghost';
      ghostEl.style.width = cardRect.width + 'px';
      ghostEl.style.height = cardRect.height + 'px';
      ghostEl.style.left = (e.clientX - offsetX) + 'px';
      ghostEl.style.top = (e.clientY - offsetY) + 'px';
      document.body.appendChild(ghostEl);

      // Create placeholder in grid
      placeholder = document.createElement('div');
      placeholder.className = 'stock-card grid-drag-placeholder';
      placeholder.style.height = cardRect.height + 'px';
      grid.insertBefore(placeholder, activeCard);

      // Hide original card while dragging
      activeCard.style.display = 'none';
    }

    if (e.cancelable) e.preventDefault();

    // Position ghost directly under pointer
    if (ghostEl) {
      ghostEl.style.left = (e.clientX - offsetX) + 'px';
      ghostEl.style.top = (e.clientY - offsetY) + 'px';
    }

    // Auto-scroll near viewport boundaries
    const scrollEdge = 60;
    if (e.clientY < scrollEdge) {
      window.scrollBy({ top: -10, behavior: 'auto' });
    } else if (window.innerHeight - e.clientY < scrollEdge) {
      window.scrollBy({ top: 10, behavior: 'auto' });
    }

    // Hit-test element under cursor
    const elUnder = document.elementFromPoint(e.clientX, e.clientY);
    const targetCard = elUnder ? elUnder.closest('.stock-card') : null;

    if (targetCard && targetCard.parentNode === grid && targetCard !== placeholder && targetCard !== activeCard) {
      if (targetCard === lastTargetCard) return;
      lastTargetCard = targetCard;

      // === FLIP PHYSICS: Real-time 2D Animation for All Cards ===
      const cards = Array.from(grid.children).filter(el => el.classList.contains('stock-card') && el.style.display !== 'none');
      
      // 1. FIRST: Record starting coordinates of all cards
      const firstRects = new Map();
      cards.forEach(c => firstRects.set(c, c.getBoundingClientRect()));

      // 2. DOM UPDATE: Move placeholder into its new slot
      const placeholderIdx = cards.indexOf(placeholder);
      const targetIdx = cards.indexOf(targetCard);

      if (targetIdx > placeholderIdx) {
        grid.insertBefore(placeholder, targetCard.nextSibling);
      } else {
        grid.insertBefore(placeholder, targetCard);
      }

      // 3. LAST: Record ending coordinates of all cards after reflow
      const lastRects = new Map();
      cards.forEach(c => lastRects.set(c, c.getBoundingClientRect()));

      // 4. INVERT & PLAY: Animate each shifted card smoothly
      cards.forEach(c => {
        if (c === placeholder) return;
        const first = firstRects.get(c);
        const last = lastRects.get(c);
        if (!first || !last) return;

        const dx = first.left - last.left;
        const dy = first.top - last.top;

        if (dx !== 0 || dy !== 0) {
          c.style.transition = 'none';
          c.style.transform = `translate3d(${dx}px, ${dy}px, 0)`;
          c.offsetHeight; // Force reflow
          c.style.transition = 'transform 320ms cubic-bezier(0.2, 0.9, 0.3, 1)';
          c.style.transform = 'translate3d(0, 0, 0)';
        }
      });
    }
  };

  const onPointerUp = () => {
    isPointerDown = false;
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', onPointerUp);
    window.removeEventListener('pointercancel', onPointerUp);

    if (!isDragging) {
      activeCard = null;
      return;
    }

    isDragging = false;
    document.body.classList.remove('is-dragging-card');

    if (placeholder && activeCard && ghostEl) {
      // Put original card in placeholder position
      grid.insertBefore(activeCard, placeholder);
      activeCard.style.display = '';

      const targetRect = activeCard.getBoundingClientRect();

      // Smooth drop animation to target slot
      ghostEl.style.transition = 'all 220ms cubic-bezier(0.2, 0.9, 0.3, 1)';
      ghostEl.style.left = targetRect.left + 'px';
      ghostEl.style.top = targetRect.top + 'px';
      ghostEl.style.transform = 'scale(1) rotate(0deg)';
      ghostEl.style.boxShadow = '0 6px 20px rgba(0, 0, 0, 0.35)';

      setTimeout(() => {
        if (ghostEl && ghostEl.parentNode) ghostEl.parentNode.removeChild(ghostEl);
        if (placeholder && placeholder.parentNode) placeholder.parentNode.removeChild(placeholder);
        placeholder = null;
        ghostEl = null;

        // Persist new order
        const newOrder = Array.from(grid.querySelectorAll('.stock-card'))
          .map(c => c.dataset.symbol)
          .filter(Boolean);

        if (window.currentWatchlistCards) {
          const map = new Map(window.currentWatchlistCards.map(c => [c.symbol, c]));
          window.currentWatchlistCards = newOrder.map(s => map.get(s)).filter(Boolean);
        }

        localStorage.setItem('watchlist_active_sort', 'custom');
        localStorage.setItem('watchlist_order', JSON.stringify(newOrder));
        updateSortPillActive('custom');
        saveWatchlistOrder(newOrder);

        activeCard = null;
        lastTargetCard = null;
      }, 220);
    } else {
      if (placeholder && placeholder.parentNode) placeholder.parentNode.removeChild(placeholder);
      if (ghostEl && ghostEl.parentNode) ghostEl.parentNode.removeChild(ghostEl);
      if (activeCard) activeCard.style.display = '';
      activeCard = null;
    }
  };

  grid.addEventListener('pointerdown', onPointerDown);

  grid.__gridDndCleanup = () => {
    grid.removeEventListener('pointerdown', onPointerDown);
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', onPointerUp);
    window.removeEventListener('pointercancel', onPointerUp);
  };
}

async function saveWatchlistOrder(order) {
  if (!order || order.length === 0) return;
  try {
    const res = await fetch("/api/watchlist/reorder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order: order })
    });
    const d = await res.json();
    if (!d.success) {
      console.warn("Failed to persist reordered watchlist:", d.error);
    }
  } catch (err) {
    console.error("Network error saving watchlist order:", err);
  }
}

function openStockAnalysis(ticker) {
  switchTab("analyze");
  document.getElementById("ticker-input").value = ticker;
  fetchAnalysis(ticker);
}

function jsonPost(obj) {
  return JSON.stringify(obj);
}

// ==========================================
// SINGLE STOCK DEEP-DIVE ANALYZER
// ==========================================
function handleSearch(e) {
  e.preventDefault();
  const input = document.getElementById("ticker-input");
  const val = input.value.trim().toUpperCase();
  if (val) {
    fetchAnalysis(val);
  }
}

function quickAnalyze(ticker) {
  document.getElementById("ticker-input").value = ticker;
  fetchAnalysis(ticker);
}

async function fetchAnalysis(ticker) {
  const loading = document.getElementById("loading-container");
  const results = document.getElementById("results-container");
  const errorBox = document.getElementById("error-container");
  const btn = document.getElementById("btn-run-analysis");

  loading.classList.remove("hidden");
  results.classList.add("hidden");
  errorBox.classList.add("hidden");
  btn.disabled = true;

  try {
    const minProfit = localStorage.getItem("global_min_profit") || "10";
    const res = await fetch(`/api/analyze?ticker=${encodeURIComponent(ticker)}&min_profit=${encodeURIComponent(minProfit)}`);
    if (!res.ok) {
      throw new Error(`HTTP error ${res.status}`);
    }
    const data = await res.json();
    if (data.error) {
      throw new Error(data.error);
    }
    renderAnalysis(data);
    loadFocusedNews(ticker);
    results.classList.remove("hidden");
  } catch (err) {
    console.error("Analysis error:", err);
    document.getElementById("error-desc").textContent = `לא הצלחנו למשוך נתונים עבור ${ticker}: ${err.message}`;
    errorBox.classList.remove("hidden");
  } finally {
    loading.classList.add("hidden");
    btn.disabled = false;
  }
}

function renderAnalysis(data) {
  currentAnalysisData = data;
  currentTicker = data.symbol;

  const p = data.current_price;
  const tech = data.technical_summary;
  const master = data.master_decision;
  const agents = data.agent_reports;

  // Hero Card
  document.getElementById("res-ticker").textContent = data.symbol;
  document.getElementById("res-price").textContent = `$${p.toFixed(2)}`;
  document.getElementById("res-time").textContent = data.timestamp;
  
  const actionBadge = document.getElementById("res-action-badge");
  actionBadge.className = "action-badge";
  if (master.status_color.includes("🟢") || master.action.includes("EXECUTE")) {
    actionBadge.classList.add("badge-green");
  } else if (master.status_color.includes("🟣")) {
    actionBadge.classList.add("badge-purple");
  } else if (master.status_color.includes("🔵")) {
    actionBadge.classList.add("badge-blue");
  } else if (master.status_color.includes("🟡") || master.action.includes("WATCHLIST")) {
    actionBadge.classList.add("badge-amber");
  } else {
    actionBadge.classList.add("badge-red");
  }
  document.getElementById("res-action-text").textContent = master.action;
  document.getElementById("res-consensus").textContent = master.agent_consensus;
  document.getElementById("res-score").textContent = master.composite_score.split("/")[0];

  // Transparent Score Breakdown Bar
  const sbEl = document.getElementById("res-score-breakdown");
  if (sbEl) {
    const sb = master.score_breakdown;
    if (sb && Array.isArray(sb.steps) && sb.steps.length > 0) {
      let pillsHtml = sb.steps.map((st, idx) => {
        const cls = st.kind === "base" ? "sb-base" : (st.delta >= 0 ? "sb-pos" : "sb-neg");
        const valText = st.kind === "base"
          ? `${st.label}: ${Number(st.delta).toFixed(1)}`
          : `${st.label}: ${st.delta >= 0 ? "+" : ""}${Number(st.delta).toFixed(1)}`;
        const arrow = idx < sb.steps.length ? `<span class="sb-arrow">◀</span>` : "";
        return `<span class="sb-pill ${cls}" title="${st.note || ''}">${valText}</span>${arrow}`;
      }).join("");
      pillsHtml += `<span class="sb-pill sb-final" title="הציון המשוקלל הסופי">סופי: ${Number(sb.final_score).toFixed(1)}/10</span>`;
      sbEl.innerHTML = pillsHtml;
      sbEl.classList.remove("hidden");
    } else {
      sbEl.classList.add("hidden");
    }
  }

  // Real-Time Action Execution Alert (High Institutional Priority)
  const alertContainer = document.getElementById("analysis-action-alert-container");
  const alertBox = document.getElementById("analysis-action-alert");
  if (alertContainer && alertBox) {
    if (master.action_alert && master.action_alert.active) {
      const al = master.action_alert;
      alertBox.className = `analysis-action-alert-card alert-theme-${al.severity}`;
      alertBox.innerHTML = `
        <div class="analysis-alert-top">
          <div class="analysis-alert-title-row">
            <span class="analysis-alert-icon">${al.icon}</span>
            <div>
              <div class="analysis-alert-badge-wrap">
                <span class="analysis-alert-badge">${al.badge}</span>
                <span class="analysis-alert-type-tag">${al.type}</span>
              </div>
              <h3 class="analysis-alert-headline">${al.headline}</h3>
            </div>
          </div>
        </div>
        <div class="analysis-alert-grid">
          <div class="analysis-alert-col reason-col">
            <div class="col-title">
              <span class="col-icon">🔍</span>
              <strong>על מה קיבלת את ההתראה (Trigger Reason):</strong>
            </div>
            <p class="col-desc">${al.reason}</p>
          </div>
          <div class="analysis-alert-col action-col">
            <div class="col-title">
              <span class="col-icon">⚡</span>
              <strong>הוראת ביצוע לפעולה מיידית (Action Command):</strong>
            </div>
            <p class="col-desc action-command-text">${al.action_command}</p>
            ${al.type === "MOVE_STOP_REQUIRED" && al.recommended_stop ? `
              <button class="btn-confirm-stop-move btn-confirm-stop-move-lg" onclick="confirmStopMove('${data.symbol}', ${Number(al.recommended_stop).toFixed(2)}, event)">
                ✅ אישרתי — הזזתי סטופ בברוקר ל-$${Number(al.recommended_stop).toFixed(2)}
              </button>
            ` : ''}
          </div>
        </div>
        ${al.rules_reference ? `
          <div class="analysis-alert-footer-rules">
            <span class="rule-icon">📖</span>
            <span class="rule-text"><strong>כלל מסחר מוסדי מנחה:</strong> ${al.rules_reference}</span>
          </div>
        ` : ''}
      `;
      alertContainer.classList.remove("hidden");
    } else {
      alertContainer.classList.add("hidden");
    }
  }

  // Trade Thesis Lifecycle & Benchmark Tracker
  renderThesisTracker(data.thesis_tracking, data.symbol);

  // Plain Language Summary of Master Decision
  if (master.plain_summary) {
    document.getElementById("summary-headline").textContent = master.plain_summary.headline;
    document.getElementById("summary-explanation").textContent = master.plain_summary.explanation;
    document.getElementById("summary-bottom-line").textContent = master.plain_summary.bottom_line;
  }

  // Investment Committee & Red Team Debate (One-Man Hedge Fund)
  renderInvestmentCommittee(data.investment_committee);

  // Pattern Status Banner
  if (master.pattern) {
    const pat = master.pattern;
    document.getElementById("pattern-title").textContent = pat.name;
    document.getElementById("pattern-status").textContent = pat.status;
    document.getElementById("pattern-desc").textContent = pat.description;
    document.getElementById("pattern-res").textContent = `$${pat.resistance.toFixed(2)}`;
    document.getElementById("pattern-sup").textContent = `$${pat.support.toFixed(2)}`;
    document.getElementById("pattern-depth").textContent = `${pat.depth_pct}%`;
  }

  // Dual Timeframe Recommendations (Short vs Long Term)
  if (master.timeframe_outlooks) {
    const st = master.timeframe_outlooks.short_term;
    const lt = master.timeframe_outlooks.long_term;

    const stBadge = document.getElementById("tf-short-badge");
    stBadge.textContent = st.status;
    stBadge.className = `tf-badge badge-${st.badge_color}`;
    document.getElementById("tf-short-trigger").textContent = st.trigger;
    document.getElementById("tf-short-stop").textContent = st.stop_loss;
    document.getElementById("tf-short-target").textContent = st.target;
    document.getElementById("tf-short-desc").textContent = st.description;

    const ltBadge = document.getElementById("tf-long-badge");
    ltBadge.textContent = lt.status;
    ltBadge.className = `tf-badge badge-${lt.badge_color}`;
    document.getElementById("tf-long-anchor").textContent = lt.anchor_support;
    document.getElementById("tf-long-target").textContent = lt.target;
    document.getElementById("tf-long-desc").textContent = lt.description;
  }

  // Technical Bar
  document.getElementById("m-sma150").textContent = `$${tech.sma_150.toFixed(2)}`;
  document.getElementById("m-sma150-sub").textContent = `פער: +${tech.dist_from_sma_150_pct.toFixed(1)}%`;

  document.getElementById("m-sma50-200").textContent = `$${tech.sma_50.toFixed(1)} / $${tech.sma_200.toFixed(1)}`;
  document.getElementById("m-sma200-slope").textContent = `שיפוע 200: +${tech.sma_200_slope_pct.toFixed(2)}%`;

  document.getElementById("m-ema10-20").textContent = `$${tech.ema_10.toFixed(1)} / $${tech.ema_20.toFixed(1)}`;
  document.getElementById("m-ema-status").textContent = p > tech.ema_10 ? "מעל 10 EMA (חזק)" : "נתמכת ב-20 EMA";

  document.getElementById("m-rvol").textContent = `${tech.rvol.toFixed(2)}x`;
  document.getElementById("m-rvol-status").textContent = tech.rvol >= 1.5 ? "✅ פריצה מוסדית" : (tech.is_vdu ? "✅ ייבוש מוכרים (VDU)" : "⚠️ מתחת לרף 1.5x");

  document.getElementById("m-atr").textContent = `$${tech.atr_14.toFixed(2)}`;
  const adrVal = tech.adr_pct !== undefined ? tech.adr_pct : (tech.atr_14 / p * 100);
  document.getElementById("m-atr-pct").textContent = `ADR: ${adrVal.toFixed(1)}% | RS: ${tech.rs_rating || '--'}/99`;

  document.getElementById("m-high52").textContent = `-${tech.pct_below_52w_high.toFixed(1)}%`;
  document.getElementById("m-high52-val").textContent = `שיא: $${tech.high_52w.toFixed(2)}`;

  // Trade Plan
  const globalMinProfit = parseFloat(localStorage.getItem("global_min_profit") || "10");
  document.getElementById("plan-entry").textContent = `$${master.entry_price.toFixed(2)}`;
  document.getElementById("plan-stop").textContent = `$${master.stop_loss.toFixed(2)}`;
  document.getElementById("plan-risk").textContent = `-${master.risk_pct.toFixed(1)}% סיכון מחושב (SL מגן ומזערי)`;

  const tp1Gain = ((master.take_profit_1 / master.entry_price) - 1) * 100;
  document.getElementById("plan-tp1").textContent = `$${master.take_profit_1.toFixed(2)}`;
  document.getElementById("plan-tp1-desc").textContent = `+${tp1Gain.toFixed(1)}% (צפי: ~${master.days_tp1} ימים | סגור 1/3 והעבר ל-BE)`;

  const tp2Gain = ((master.take_profit_2 / master.entry_price) - 1) * 100;
  document.getElementById("plan-tp2").textContent = `$${master.take_profit_2.toFixed(2)}`;
  const isTp2Adequate = tp2Gain >= globalMinProfit;
  document.getElementById("plan-tp2-desc").textContent = `+${tp2Gain.toFixed(1)}% (צפי: ~${master.days_tp2} ימים | ${isTp2Adequate ? '✅ עומד ברף הרווח המבוקש' : `⚠️ נמוך מרף המינימום (${globalMinProfit}%)`})`;

  const tp3Gain = ((master.take_profit_3 / master.entry_price) - 1) * 100;
  document.getElementById("plan-tp3").textContent = `$${master.take_profit_3.toFixed(2)}`;

  // Alternative exits
  const altList = document.getElementById("plan-alt-exits");
  altList.innerHTML = "";
  master.alternative_exits.forEach(rule => {
    const li = document.createElement("li");
    li.textContent = `⚠️ ${rule}`;
    altList.appendChild(li);
  });

  // Agents Breakdown
  const grid = document.getElementById("agents-grid");
  grid.innerHTML = "";
  agents.forEach(ag => {
    const isBull = ag.recommendation.includes("BULLISH");
    const isNeut = ag.recommendation.includes("NEUTRAL");
    const badgeClass = isBull ? "badge-green" : (isNeut ? "badge-amber" : "badge-red");

    const card = document.createElement("div");
    card.className = "agent-card";
    card.innerHTML = `
      <div class="agent-card-header">
        <span class="agent-title">
          <span>${isBull ? "🟢" : (isNeut ? "🟡" : "🔴")}</span>
          ${ag.agent}
        </span>
        <span class="agent-badge ${badgeClass}">${ag.recommendation}</span>
      </div>
      <div class="agent-score-line">
        <span>ציון מתודולוגיה:</span>
        <span class="agent-score-val">${ag.score}</span>
      </div>
      <div class="agent-summary-box">
        💡 ${ag.summary}
      </div>
      <ul class="agent-findings-list">
        ${ag.key_findings.map(f => `<li>${f}</li>`).join("")}
      </ul>
    `;
    grid.appendChild(card);
  });

  // Monte Carlo Simulation (Time Machine)
  renderMonteCarlo(data.monte_carlo);

  // Historical Walk-Forward Backtest (2Y Real Breakout Reliability)
  renderBacktest(data.backtest);

  // Position Sizing & Budget Calculator
  renderPositionSizing(data.position_sizing, master);

  // Congress & Politician Trades Tracker
  renderCongressIntel(data.congress_intel);

  // Render Interactive Levels Chart
  if (data.chart_data) {
    lastChartData = data.chart_data;
    renderStockChart(data.chart_data, data.symbol);
  }
}

// ==========================================
// MONTE CARLO, POSITION SIZING & CONGRESS LOGIC
// ==========================================
function renderMonteCarlo(mc) {
  const card = document.getElementById("monte-carlo-card");
  if (!card) return;
  const activeContent = document.getElementById("mc-active-content");
  const skippedContent = document.getElementById("mc-skipped-content");
  const verdictBadge = document.getElementById("mc-verdict-badge");
  const verdictText = document.getElementById("mc-verdict-text");

  if (mc && mc.executed) {
    if (activeContent) activeContent.classList.remove("hidden");
    if (skippedContent) skippedContent.classList.add("hidden");

    const winVal = (mc.target_win_pct !== undefined) ? mc.target_win_pct : mc.win_rate_tp1_pct;
    const stopVal = (mc.stop_loss_pct !== undefined) ? mc.stop_loss_pct : mc.stop_rate_pct;
    const neitherVal = (mc.open_neutral_pct !== undefined) ? mc.open_neutral_pct : mc.neither_pct;
    const expVal = mc.expectancy_r;

    const winPct = (winVal !== undefined) ? winVal.toFixed(1) : "0.0";
    const stopPct = (stopVal !== undefined) ? stopVal.toFixed(1) : "0.0";
    const neitherPct = (neitherVal !== undefined) ? neitherVal.toFixed(1) : "0.0";
    const expR = (expVal !== undefined) ? expVal.toFixed(2) : "0.00";

    const elWin = document.getElementById("mc-win-pct");
    const elStop = document.getElementById("mc-stop-pct");
    const elNeither = document.getElementById("mc-neither-pct");
    const elExp = document.getElementById("mc-expectancy-r");

    if (elWin) elWin.textContent = `${winPct}%`;
    if (elStop) elStop.textContent = `${stopPct}%`;
    if (elNeither) elNeither.textContent = `${neitherPct}%`;
    if (elExp) elExp.textContent = `${mc.expectancy_r >= 0 ? '+' : ''}${expR} R`;

    if (verdictBadge) {
      const isStrong = (winVal || 0) >= 55;
      verdictBadge.textContent = mc.verdict_badge || (isStrong ? "🟢 יתרון סטטיסטי מובהק" : "🟡 יתרון בינוני");
      const badgeClass = mc.badge_color ? `badge-${mc.badge_color}` : (isStrong ? 'badge-green' : 'badge-amber');
      verdictBadge.className = `mc-verdict-badge ${badgeClass}`;
    }
    if (verdictText) verdictText.textContent = mc.verdict || mc.summary || "";
  } else {
    if (activeContent) activeContent.classList.add("hidden");
    if (skippedContent) skippedContent.classList.remove("hidden");

    if (verdictBadge) {
      verdictBadge.textContent = "🛡️ מונטה קרלו כבוי (ציון < 7.0)";
      verdictBadge.className = "mc-verdict-badge";
    }
    const reasonEl = document.getElementById("mc-skipped-reason");
    if (reasonEl) {
      reasonEl.textContent = mc?.reason || "חיסכון במשאבים: סימולציית מונטה קרלו (Time Machine) מופעלת רק על טריידים עם ציון איכות 6.5 ומעלה.";
    }
  }
}

function renderBacktest(bt) {
  const card = document.getElementById("backtest-card");
  if (!card) return;
  const verdictBadge = document.getElementById("bt-verdict-badge");
  const winPctEl = document.getElementById("bt-win-pct");
  const winsLossesEl = document.getElementById("bt-wins-losses");
  const totalTradesEl = document.getElementById("bt-total-trades");
  const avgREl = document.getElementById("bt-avg-r");
  const avgPnlEl = document.getElementById("bt-avg-pnl");
  const summaryEl = document.getElementById("bt-summary-text");
  const recentListEl = document.getElementById("bt-recent-trades-list");

  if (!bt || !bt.executed) {
    if (verdictBadge) {
      verdictBadge.textContent = "ללא נתוני Backtest";
      verdictBadge.className = "mc-verdict-badge";
    }
    if (summaryEl) summaryEl.textContent = bt?.reason || "לא ניתן להריץ Backtest על סימול זה.";
    if (recentListEl) recentListEl.innerHTML = "";
    return;
  }

  const winPct = (bt.win_rate_pct !== undefined) ? bt.win_rate_pct.toFixed(1) : "0.0";
  const total = bt.total_trades || 0;
  const wins = bt.wins || 0;
  const avgR = (bt.avg_r !== undefined) ? bt.avg_r : 0;
  const avgPnl = (bt.avg_pnl_pct !== undefined) ? bt.avg_pnl_pct : 0;

  if (winPctEl) winPctEl.textContent = `${winPct}%`;
  if (winsLossesEl) winsLossesEl.textContent = `${wins}/${total} פריצות מוצלחות`;
  if (totalTradesEl) totalTradesEl.textContent = `${total}`;
  if (avgREl) {
    avgREl.textContent = `${avgR >= 0 ? '+' : ''}${avgR.toFixed(2)} R`;
    avgREl.style.color = avgR >= 0 ? "#34d399" : "#f87171";
  }
  if (avgPnlEl) {
    avgPnlEl.textContent = `${avgPnl >= 0 ? '+' : ''}${avgPnl.toFixed(1)}%`;
    avgPnlEl.style.color = avgPnl >= 0 ? "#34d399" : "#f87171";
  }
  if (verdictBadge) {
    verdictBadge.textContent = bt.verdict_badge || `${winPct}% הצלחה`;
    const badgeClass = bt.badge_color ? `badge-${bt.badge_color}` : (bt.win_rate_pct >= 55 ? "badge-green" : "badge-amber");
    verdictBadge.className = `mc-verdict-badge ${badgeClass}`;
  }
  if (summaryEl) summaryEl.textContent = bt.summary || "";

  if (recentListEl) {
    recentListEl.innerHTML = "";
    const recent = bt.recent_trades || [];
    if (recent.length > 0) {
      recent.forEach(tr => {
        const isWin = tr.outcome && tr.outcome.startsWith("WIN") || tr.r_multiple > 0;
        const item = document.createElement("div");
        item.className = "congress-trade-item";
        item.innerHTML = `
          <div style="display: flex; flex-direction: column; gap: 0.2rem;">
            <div style="display: flex; align-items: center; gap: 0.6rem;">
              <span class="cg-member-name">📅 פריצת Stage 2 בתאריך ${tr.date}</span>
              <span class="cg-type-tag ${isWin ? 'cg-type-buy' : 'cg-type-sell'}">
                ${tr.outcome} (${tr.r_multiple >= 0 ? '+' : ''}${tr.r_multiple}R)
              </span>
              <span style="font-size: 0.75rem; color: #94a3b8;">RVOL: ${tr.rvol}x | הוחזק ${tr.days_held} ימים</span>
            </div>
            <div class="cg-dates">כניסה: $${tr.entry.toFixed(2)} | סטופ: $${tr.stop.toFixed(2)} | יעד TP1: $${tr.target.toFixed(2)} | יציאה בפועל: $${tr.exit.toFixed(2)}</div>
          </div>
          <div class="cg-amount" style="color: ${tr.pnl_pct >= 0 ? '#34d399' : '#f87171'};">${tr.pnl_pct >= 0 ? '+' : ''}${tr.pnl_pct.toFixed(1)}%</div>
        `;
        recentListEl.appendChild(item);
      });
    }
  }
}

function updatePositionSizingUI(sz) {
  const shares = (sz.shares !== undefined) ? sz.shares : (sz.shares_to_buy || 0);
  const cost = (sz.total_cost !== undefined) ? sz.total_cost : (sz.position_value || 0);
  const portPct = (sz.portfolio_pct !== undefined) ? sz.portfolio_pct : (sz.portfolio_allocation_pct || 0);
  const netRisk = (sz.net_loss_stop !== undefined) ? sz.net_loss_stop : ((sz.exact_risk_at_stop !== undefined) ? sz.exact_risk_at_stop : 0);
  const netTp1 = (sz.net_profit_tp1 !== undefined) ? sz.net_profit_tp1 : ((sz.profit_tp1 !== undefined) ? sz.profit_tp1 : 0);
  const netTp2 = (sz.net_profit_tp2 !== undefined) ? sz.net_profit_tp2 : ((sz.profit_tp2 !== undefined) ? sz.profit_tp2 : netTp1);
  const netTp2Pct = (sz.net_profit_tp2_pct !== undefined) ? sz.net_profit_tp2_pct : 0;
  const commTotal = (sz.commission_total !== undefined) ? sz.commission_total : 16;
  const taxAmt = (sz.tax_amount_tp2 !== undefined) ? sz.tax_amount_tp2 : 0;
  const netRr = (sz.net_rr_ratio !== undefined) ? sz.net_rr_ratio : ((sz.rr_ratio !== undefined) ? sz.rr_ratio : 1.5);

  const sharesEl = document.getElementById("sz-shares");
  const posValEl = document.getElementById("sz-pos-val");
  const portPctEl = document.getElementById("sz-portfolio-pct");
  const feesTaxEl = document.getElementById("sz-fees-tax");
  const riskDollarsEl = document.getElementById("sz-risk-dollars");
  const riskSubEl = document.getElementById("sz-risk-sub");
  const netTp2El = document.getElementById("sz-net-tp2");
  const profitTp1El = document.getElementById("sz-profit-tp1");
  const rrRatioEl = document.getElementById("sz-rr-ratio");
  const summaryEl = document.getElementById("sz-summary-text");
  const execStratEl = document.getElementById("sz-exec-strategy");

  if (sharesEl) sharesEl.textContent = `${shares} מניות`;
  if (posValEl) posValEl.textContent = `שווי פוזיציה: $${cost.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
  if (portPctEl) portPctEl.textContent = `${portPct.toFixed(1)}%`;
  if (feesTaxEl) feesTaxEl.textContent = `עמלות: $${commTotal.toFixed(0)} (${sz.commission_drag_pct || 0}%) | מס: $${taxAmt.toFixed(0)}`;
  if (riskDollarsEl) riskDollarsEl.textContent = `-$${netRisk.toFixed(2)}`;
  if (riskSubEl) riskSubEl.textContent = `מניות -$${(sz.gross_loss_stop || netRisk).toFixed(0)} + $${(sz.commission_round_trip || 16).toFixed(0)} עמלות`;
  if (netTp2El) netTp2El.textContent = `+$${netTp2.toFixed(2)} (+${netTp2Pct.toFixed(1)}%)`;
  if (profitTp1El) profitTp1El.textContent = `+$${netTp1.toFixed(2)}`;
  if (rrRatioEl) rrRatioEl.textContent = `TP1 נטו: +$${netTp1.toFixed(0)} | יחס נטו: 1:${typeof netRr === 'number' ? netRr.toFixed(2) : netRr}`;
  if (summaryEl) summaryEl.textContent = sz.summary || "";
  if (execStratEl) {
    execStratEl.textContent = `${sz.execution_strategy_hebrew || ''} • ${sz.fee_efficiency_note || ''}`;
  }
}

// ==========================================
// GLOBAL PORTFOLIO BUDGET & SIZING LOGIC
// ==========================================
function initGlobalBudget() {
  if (!localStorage.getItem("budget_migrated_40k")) {
    localStorage.setItem("global_account_size", "40000");
    localStorage.setItem("global_risk_pct", "1.75");
    localStorage.setItem("budget_migrated_40k", "1");
  }
  const account = localStorage.getItem("global_account_size") || "40000";
  const risk = localStorage.getItem("global_risk_pct") || "1.75";
  const minProfit = localStorage.getItem("global_min_profit") || "10";

  const elAcc = document.getElementById("global-account-size");
  const elRisk = document.getElementById("global-risk-pct");
  const elMinProfit = document.getElementById("global-min-profit");
  if (elAcc) elAcc.value = account;
  if (elRisk) elRisk.value = risk;
  if (elMinProfit) elMinProfit.value = minProfit;

  updateGlobalBudgetSummary(parseFloat(account) || 40000, parseFloat(risk) || 1.75);
}

function updateGlobalBudgetSummary(acc, risk) {
  const elSum = document.getElementById("gb-risk-dollars-val");
  if (elSum) {
    const dollars = acc * (risk / 100);
    elSum.textContent = `$${dollars.toFixed(2)}`;
  }
}

function onGlobalMinProfitChange() {
  const elMinProfit = document.getElementById("global-min-profit");
  const minProfit = Math.max(parseFloat(elMinProfit?.value) || 10, 1);
  localStorage.setItem("global_min_profit", minProfit.toString());
  showToastNotification(`🎯 רף רווח מינימלי עודכן ל-${minProfit}% - מעדכן מודלים ורשימת מעקב...`);
  loadWatchlistCards(true);
}
window.onGlobalMinProfitChange = onGlobalMinProfitChange;

function onGlobalBudgetChange() {
  const elAcc = document.getElementById("global-account-size");
  const elRisk = document.getElementById("global-risk-pct");
  const acc = parseFloat(elAcc?.value) || 10000;
  const risk = parseFloat(elRisk?.value) || 1.0;

  localStorage.setItem("global_account_size", acc.toString());
  localStorage.setItem("global_risk_pct", risk.toString());
  updateGlobalBudgetSummary(acc, risk);

  // Re-render watchlist cards with new sizing
  if (window.currentWatchlistCards && window.currentWatchlistCards.length > 0) {
    renderWatchlistCards(window.currentWatchlistCards);
  }

  // Sync with analysis tab if open
  const anaAcc = document.getElementById("input-account-size");
  const anaRisk = document.getElementById("input-risk-pct");
  if (anaAcc) anaAcc.value = acc;
  if (anaRisk) anaRisk.value = risk;
  if (typeof window.recalculateBudget === "function") {
    window.recalculateBudget();
  }
}
window.onGlobalBudgetChange = onGlobalBudgetChange;

function renderPositionSizing(sz, master) {
  if (!sz) return;
  const globalAccount = parseFloat(localStorage.getItem("global_account_size") || sz.account_size || "40000");
  const globalRisk = parseFloat(localStorage.getItem("global_risk_pct") || sz.max_risk_pct || "1.75");

  const accountInput = document.getElementById("input-account-size");
  const riskInput = document.getElementById("input-risk-pct");
  if (accountInput) accountInput.value = globalAccount;
  if (riskInput) riskInput.value = globalRisk;

  // Recalculate with active global settings if different
  if (globalAccount !== sz.account_size || globalRisk !== sz.max_risk_pct) {
    recalculateBudget();
  } else {
    updatePositionSizingUI(sz);
  }
}

async function recalculateBudget() {
  if (!currentAnalysisData || !currentAnalysisData.master_decision) return;
  const master = currentAnalysisData.master_decision;
  const entry = master.entry_price || currentAnalysisData.current_price;
  const stop = master.stop_loss || (entry * 0.95);
  const tp1 = master.take_profit_1 || (entry * 1.08);
  const tp2 = master.take_profit_2 || (entry * 1.15);

  const accountInput = document.getElementById("input-account-size");
  const riskInput = document.getElementById("input-risk-pct");
  const commInput = document.getElementById("input-commission");
  const taxInput = document.getElementById("input-tax-pct");
  const account = parseFloat(accountInput?.value) || parseFloat(localStorage.getItem("global_account_size") || "40000");
  const riskPct = parseFloat(riskInput?.value) || parseFloat(localStorage.getItem("global_risk_pct") || "1.75");
  const commission = commInput ? Math.max(parseFloat(commInput.value) || 0, 0) : 8.0;
  const taxPct = taxInput ? Math.max(parseFloat(taxInput.value) || 0, 0) : 25.0;

  localStorage.setItem("global_account_size", account.toString());
  localStorage.setItem("global_risk_pct", riskPct.toString());

  try {
    const url = `/api/budget/calculate?entry=${entry}&stop=${stop}&tp1=${tp1}&tp2=${tp2}&account=${account}&risk_pct=${riskPct}&commission=${commission}&tax=${taxPct}`;
    const res = await fetch(url);
    const sz = await res.json();
    if (sz.shares !== undefined || sz.shares_to_buy !== undefined) {
      updatePositionSizingUI(sz);
    }
  } catch (err) {
    console.error("Budget calculation error:", err);
  }
}
window.recalculateBudget = recalculateBudget;

function renderCongressIntel(intel) {
  const card = document.getElementById("congress-card");
  if (!card) return;
  const badgeEl = document.getElementById("congress-badge");
  const summaryEl = document.getElementById("congress-summary");
  const listEl = document.getElementById("congress-trades-list");
  const inst13fEl = document.getElementById("inst-13f-container");

  // Render SEC 13F Super-Investor Copycat & Institutional Ownership Block
  if (inst13fEl) {
    const f13 = intel?.institutional_13f || {};
    const gurus = f13.super_investors_13f || [];
    const topInst = f13.top_institutions || [];
    const instPct = f13.institutional_ownership_pct;
    const insPct = f13.insider_ownership_pct;

    let html13f = `<div style="display:flex; gap:0.55rem; flex-wrap:wrap; margin-bottom:0.65rem;">`;
    if (instPct !== null && instPct !== undefined) {
      html13f += `<span class="sb-pill sb-base">🏦 אחזקת גופים מוסדיים (13F): <strong>${instPct}%</strong></span>`;
    }
    if (insPct !== null && insPct !== undefined) {
      html13f += `<span class="sb-pill sb-pos">👔 אחזקת הנהלה ובעלי עניין: <strong>${insPct}%</strong></span>`;
    }
    html13f += `</div>`;

    if (gurus.length > 0) {
      html13f += `
        <div style="background:rgba(6,182,212,0.08); border:1px solid rgba(56,189,248,0.3); border-radius:10px; padding:0.75rem 0.9rem; margin-bottom:0.65rem;">
          <div style="font-size:0.82rem; font-weight:800; color:#7dd3fc; margin-bottom:0.45rem;">🐋 מעקב משקיעי-על וקרנות גידור (SEC 13F-HR Copycat):</div>
          <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:0.5rem;">
            ${gurus.map(g => `
              <div style="background:rgba(15,23,42,0.85); border:1px solid rgba(16,185,129,0.3); border-radius:8px; padding:0.5rem 0.7rem;">
                <div style="font-weight:800; font-size:0.82rem; color:#f8fafc;">${g.fund}</div>
                <div style="font-size:0.76rem; color:#34d399; font-weight:700;">${g.action_hebrew} (${g.action})</div>
                <div style="font-size:0.73rem; color:#94a3b8;">${g.weight}</div>
              </div>
            `).join("")}
          </div>
        </div>
      `;
    }

    if (topInst.length > 0) {
      html13f += `
        <div style="display:flex; gap:0.4rem; flex-wrap:wrap; align-items:center; font-size:0.74rem; color:#94a3b8;">
          <strong>גופים מוסדיים מובילים:</strong>
          ${topInst.map(ti => `<span style="background:rgba(30,41,59,0.8); padding:0.18rem 0.5rem; border-radius:6px; color:#cbd5e1;">${ti.holder}${ti.pct_held ? ` (${ti.pct_held}%)` : ''}</span>`).join("")}
        </div>
      `;
    }
    inst13fEl.innerHTML = html13f;
  }

  if (!intel || !intel.has_trades) {
    if (badgeEl) {
      badgeEl.textContent = intel?.badge || "ללא עסקאות חריגות";
      badgeEl.className = "congress-badge";
    }
    if (summaryEl) {
      summaryEl.textContent = intel?.summary || "לא אותרו דיווחי קניות או מכירות על ידי חברי קונגרס או סנאטורים ב-12 החודשים האחרונים.";
    }
    if (listEl) listEl.innerHTML = "";
    return;
  }

  if (badgeEl) {
    badgeEl.textContent = intel.badge || "🚨 עסקאות קונגרס אותרו";
    const badgeColor = intel.badge_color ? `badge-${intel.badge_color}` : 'badge-green';
    badgeEl.className = `congress-badge ${badgeColor}`;
  }
  if (summaryEl) {
    summaryEl.textContent = intel.summary;
  }
  if (listEl) {
    listEl.innerHTML = "";
    (intel.trades || []).forEach(tr => {
      const isBuy = tr.type && (tr.type.toLowerCase().includes("purchase") || tr.type.toLowerCase().includes("buy"));
      const member = tr.member || tr.politician || "חבר קונגרס";
      const tradeDate = tr.trade_date || tr.date || "--";
      const filedDate = tr.filed_date || tr.disclosure_date || "--";
      const amount = tr.amount_range || tr.amount || "--";
      const typeLabel = tr.type_hebrew ? (isBuy ? `קנייה (${tr.type})` : `מכירה (${tr.type})`) : (isBuy ? 'קנייה (PURCHASE)' : 'מכירה (SALE)');
      const item = document.createElement("div");
      item.className = "congress-trade-item";
      item.innerHTML = `
        <div style="display: flex; flex-direction: column; gap: 0.25rem;">
          <div style="display: flex; align-items: center; gap: 0.6rem;">
            <span class="cg-member-name">${member}</span>
            <span class="cg-type-tag ${isBuy ? 'cg-type-buy' : 'cg-type-sell'}">
              ${typeLabel}
            </span>
            <span style="font-size: 0.75rem; color: #94a3b8;">(${tr.chamber || 'קונגרס'})</span>
          </div>
          <div class="cg-dates">תאריך עסקה: ${tradeDate} | דיווח PTR: ${filedDate}</div>
          ${tr.description ? `<div style="font-size: 0.8rem; color: #cbd5e1; margin-top: 0.2rem;">${tr.description}</div>` : ''}
        </div>
        <div class="cg-amount">${amount}</div>
      `;
      listEl.appendChild(item);
    });
  }
}


// ==========================================
// INTERACTIVE CHART & TRADINGVIEW LOGIC
// ==========================================
let currentChart = null;
let lastChartData = null;
let currentChartMode = "levels";

function switchChartMode(mode) {
  currentChartMode = mode;
  const btnLevels = document.getElementById("btn-chart-levels");
  const btnTv = document.getElementById("btn-chart-tv");
  const boxLevels = document.getElementById("chart-levels-container");
  const boxTv = document.getElementById("chart-tv-container");

  if (mode === "levels") {
    btnLevels.classList.add("active");
    btnTv.classList.remove("active");
    boxLevels.classList.remove("hidden");
    boxTv.classList.add("hidden");
    if (lastChartData) {
      renderStockChart(lastChartData, currentTicker);
    }
  } else {
    btnLevels.classList.remove("active");
    btnTv.classList.add("active");
    boxLevels.classList.add("hidden");
    boxTv.classList.remove("hidden");
    mountTradingViewWidget(currentTicker);
  }
}

function renderStockChart(chartData, symbol) {
  const container = document.getElementById("chart-levels-container");
  if (!container) return;

  // Clear previous chart
  if (currentChart) {
    try {
      currentChart.remove();
    } catch (e) {}
    currentChart = null;
  }
  container.innerHTML = "";

  if (typeof LightweightCharts === "undefined") {
    container.innerHTML = `<div class="empty-state" style="padding: 2rem;">ספריית הגרפים בטעינה... נא להמתין.</div>`;
    return;
  }

  const chart = LightweightCharts.createChart(container, {
    width: container.clientWidth || 800,
    height: 480,
    layout: {
      background: { color: "#0b0f17" },
      textColor: "#94a3b8"
    },
    grid: {
      vertLines: { color: "#162032" },
      horzLines: { color: "#162032" }
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal
    },
    rightPriceScale: {
      borderColor: "#1e293b",
      scaleMargins: { top: 0.1, bottom: 0.22 }
    },
    timeScale: {
      borderColor: "#1e293b",
      timeVisible: true
    }
  });
  currentChart = chart;

  // Responsive resize
  window.addEventListener("resize", () => {
    if (currentChart && container) {
      currentChart.applyOptions({ width: container.clientWidth });
    }
  });

  // Candlestick Series
  let candleSeries;
  if (typeof chart.addCandlestickSeries === "function") {
    candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444"
    });
  } else if (typeof chart.addSeries === "function" && LightweightCharts.CandlestickSeries) {
    candleSeries = chart.addSeries(LightweightCharts.CandlestickSeries, {
      upColor: "#10b981",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444"
    });
  }
  if (candleSeries) {
    candleSeries.setData(chartData.candles || []);
  }

  // Volume Series
  let volumeSeries;
  if (typeof chart.addHistogramSeries === "function") {
    volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
      scaleMargins: { top: 0.8, bottom: 0 }
    });
  } else if (typeof chart.addSeries === "function" && LightweightCharts.HistogramSeries) {
    volumeSeries = chart.addSeries(LightweightCharts.HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
      scaleMargins: { top: 0.8, bottom: 0 }
    });
  }
  if (volumeSeries) {
    const volData = (chartData.candles || []).map(c => ({
      time: c.time,
      value: c.volume,
      color: c.close >= c.open ? "rgba(16, 185, 129, 0.2)" : "rgba(239, 68, 68, 0.2)"
    }));
    volumeSeries.setData(volData);
  }

  // Helper for line series
  function addLine(options, data) {
    let s;
    if (typeof chart.addLineSeries === "function") {
      s = chart.addLineSeries(options);
    } else if (typeof chart.addSeries === "function" && LightweightCharts.LineSeries) {
      s = chart.addSeries(LightweightCharts.LineSeries, options);
    }
    if (s && data && data.length) {
      s.setData(data);
    }
    return s;
  }

  // SMA 150 line (עוגן מיכוש)
  if (chartData.sma150 && chartData.sma150.length) {
    addLine({ color: "#f59e0b", lineWidth: 2, title: "SMA 150 (מיכוש)" }, chartData.sma150);
  }

  // SMA 50 line
  if (chartData.sma50 && chartData.sma50.length) {
    addLine({ color: "#06b6d4", lineWidth: 1, title: "SMA 50" }, chartData.sma50);
  }

  // Key Level Price Lines
  const lvl = chartData.levels;
  const pat = chartData.pattern;

  if (lvl) {
    // 1. Entry / Pivot Line
    const isPivotEntry = pat && Math.abs(lvl.entry - pat.resistance) < 0.05;
    const entryTitle = isPivotEntry 
      ? `🎯 טריגר כניסה בפריצת Pivot: $${lvl.entry.toFixed(2)}`
      : `🔵 מחיר כניסה: $${lvl.entry.toFixed(2)}`;

    candleSeries.createPriceLine({
      price: lvl.entry,
      color: "#38bdf8",
      lineWidth: 2,
      lineStyle: LightweightCharts.LineStyle.Solid,
      axisLabelVisible: true,
      title: entryTitle
    });

    // 2. Hard Stop Loss Line
    candleSeries.createPriceLine({
      price: lvl.stop,
      color: "#f43f5e",
      lineWidth: 2,
      lineStyle: LightweightCharts.LineStyle.Dashed,
      axisLabelVisible: true,
      title: `🔴 סטופ לוס קשיח: $${lvl.stop.toFixed(2)}`
    });

    // 3. Take Profit 1 Line
    candleSeries.createPriceLine({
      price: lvl.tp1,
      color: "#10b981",
      lineWidth: 2,
      lineStyle: LightweightCharts.LineStyle.Dashed,
      axisLabelVisible: true,
      title: `🟢 יעד 1 (מימוש 1/3 + BE): $${lvl.tp1.toFixed(2)}`
    });

    // 4. Take Profit 2 Line
    candleSeries.createPriceLine({
      price: lvl.tp2,
      color: "#34d399",
      lineWidth: 1,
      lineStyle: LightweightCharts.LineStyle.Dotted,
      axisLabelVisible: true,
      title: `🟢 יעד 2 (בולקובסקי): $${lvl.tp2.toFixed(2)}`
    });

    // 5. Take Profit 3 Line
    candleSeries.createPriceLine({
      price: lvl.tp3,
      color: "#6ee7b7",
      lineWidth: 1,
      lineStyle: LightweightCharts.LineStyle.Dotted,
      axisLabelVisible: true,
      title: `🟢 יעד 3 (רץ במגמה): $${lvl.tp3.toFixed(2)}`
    });
  }

  // Draw Technical Pattern Lines & Markers
  if (pat && candleSeries) {
    // Only draw separate resistance if not already drawn as Entry
    if (!lvl || Math.abs(lvl.entry - pat.resistance) >= 0.05) {
      candleSeries.createPriceLine({
        price: pat.resistance,
        color: "#a855f7",
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        axisLabelVisible: true,
        title: `📐 תקרת פריצה (Pivot): $${pat.resistance.toFixed(2)}`
      });
    }

    // Pattern Support Floor
    candleSeries.createPriceLine({
      price: pat.support,
      color: "#eab308",
      lineWidth: 1,
      lineStyle: LightweightCharts.LineStyle.Dashed,
      axisLabelVisible: true,
      title: `🟡 רצפת תבנית (תמיכה): $${pat.support.toFixed(2)}`
    });

    // Markers on candlesticks
    const markers = [];
    if (pat.start_date) {
      markers.push({
        time: pat.start_date,
        position: "belowBar",
        color: "#eab308",
        shape: "circle",
        text: `בסיס ${pat.name.split(" ")[1] || "תבנית"}`
      });
    }
    const candles = chartData.candles || [];
    if (candles.length > 0) {
      const lastC = candles[candles.length - 1];
      markers.push({
        time: lastC.time,
        position: "aboveBar",
        color: "#a855f7",
        shape: "arrowDown",
        text: `טריגר: $${pat.resistance.toFixed(2)}`
      });
    }
    try {
      candleSeries.setMarkers(markers);
    } catch (e) {
      console.warn("setMarkers failed:", e);
    }
  }

  chart.timeScale().fitContent();
}

function mountTradingViewWidget(symbol) {
  const container = document.getElementById("chart-tv-container");
  if (!container) return;
  container.innerHTML = "";

  if (typeof TradingView === "undefined") {
    container.innerHTML = `<div class="empty-state" style="padding: 2rem;">טוען ווידג'ט TradingView...</div>`;
    return;
  }

  new TradingView.widget({
    autosize: true,
    symbol: symbol,
    interval: "D",
    timezone: "Etc/UTC",
    theme: "dark",
    style: "1",
    locale: "he_IL",
    toolbar_bg: "#0b0f17",
    enable_publishing: false,
    allow_symbol_change: true,
    container_id: "chart-tv-container"
  });
}

// ==========================================
// GROUNDED KNOWLEDGE BASE VIEWER
// ==========================================
async function fetchFrameworks() {
  const listEl = document.getElementById("frameworks-list");
  const viewer = document.getElementById("framework-markdown-viewer");

  try {
    const res = await fetch("/api/frameworks");
    frameworksData = await res.json();
    renderFrameworksList();
  } catch (err) {
    viewer.textContent = "שגיאה בטעינת ספריית הידע: " + err.message;
  }
}

function renderFrameworksList() {
  const listEl = document.getElementById("frameworks-list");
  listEl.innerHTML = "";

  const keys = Object.keys(frameworksData).sort();
  if (keys.length === 0) {
    listEl.innerHTML = `<span style="color: #64748b;">לא נמצאו מסמכים.</span>`;
    return;
  }

  keys.forEach((k, idx) => {
    const title = DOC_TITLES[k] || k;
    const btn = document.createElement("button");
    btn.className = `fw-btn ${idx === 0 ? "active" : ""}`;
    btn.textContent = title;
    btn.onclick = () => selectFramework(k, btn);
    listEl.appendChild(btn);
  });

  // Display first document
  if (keys.length > 0) {
    selectFramework(keys[0], listEl.querySelector(".fw-btn"));
  }
}

function selectFramework(key, buttonEl) {
  document.querySelectorAll(".fw-btn").forEach(b => b.classList.remove("active"));
  if (buttonEl) buttonEl.classList.add("active");

  const title = DOC_TITLES[key] || key;
  document.getElementById("current-doc-title").textContent = title;
  document.getElementById("framework-markdown-viewer").textContent = frameworksData[key] || "המסמך ריק.";
}

// ==========================================
// SMART SCANNER & MASTER TRADER CUES (טום לי וסורק)
// ==========================================
let scannerData = null;

async function loadScannerResults(forceRefresh = false) {
  const loading = document.getElementById("scanner-loading");
  const grid = document.getElementById("scanner-grid");
  const scanBtn = document.getElementById("btn-run-scan");
  const btnText = document.getElementById("scan-btn-text");
  const btnIcon = document.getElementById("scan-btn-icon");

  if (loading) loading.classList.remove("hidden");
  if (grid && (forceRefresh || !scannerData)) grid.innerHTML = "";
  if (scanBtn) {
    scanBtn.disabled = true;
    if (btnText) btnText.textContent = "מבצע סריקה במקביל...";
    if (btnIcon) btnIcon.textContent = "⏳";
  }

  try {
    const url = forceRefresh ? "/api/scanner?force=true" : "/api/scanner";
    const res = await fetch(url);
    const data = await res.json();
    scannerData = data;

    renderScanner(data.candidates, data.cues);
    const timeBadge = document.getElementById("scan-last-updated");
    if (timeBadge) {
      timeBadge.textContent = `עודכן: ${new Date().toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" })}`;
    }
  } catch (err) {
    console.error("Scanner error:", err);
    if (grid) {
      grid.innerHTML = `<div style="color: #ef4444; padding: 1.5rem; text-align: center; grid-column: 1 / -1;">שגיאה בטעינת נתוני הסורק: ${err.message}</div>`;
    }
  } finally {
    if (loading) loading.classList.add("hidden");
    if (scanBtn) {
      scanBtn.disabled = false;
      if (btnText) btnText.textContent = "רענן סריקה יומית עכשיו";
      if (btnIcon) btnIcon.textContent = "⚡";
    }
  }
}

let activeScannerFilter = "all";

function setScannerFilter(mode) {
  activeScannerFilter = mode || "all";
  ["all", "pead", "vcp", "granny"].forEach(m => {
    const btn = document.getElementById(`scan-filter-${m}`);
    if (btn) {
      btn.style.background = (m === activeScannerFilter) ? "rgba(6, 182, 212, 0.28)" : "rgba(16, 185, 129, 0.14)";
      btn.style.borderColor = (m === activeScannerFilter) ? "#38bdf8" : "rgba(16, 185, 129, 0.4)";
      btn.style.color = (m === activeScannerFilter) ? "#f8fafc" : "#34d399";
    }
  });
  if (scannerData) {
    renderScanner(scannerData.candidates, scannerData.cues);
  }
}
window.setScannerFilter = setScannerFilter;

function renderScanner(candidates, cues) {
  // 1. Render Tom Lee & Master Cues + FTD Detector + Market Top Detector
  if (cues) {
    const guruName = document.getElementById("cues-guru-name");
    const stanceText = document.getElementById("cues-stance-text");
    const spTarget = document.getElementById("cues-sp-target");
    const minerviniPos = document.getElementById("cues-minervini-posture");
    const qullaSent = document.getElementById("cues-qulla-sentiment");
    const thesisText = document.getElementById("cues-thesis-text");
    const chipsContainer = document.getElementById("cues-granny-chips");
    const ftdBadge = document.getElementById("cues-ftd-badge");
    const ftdNote = document.getElementById("cues-ftd-note");
    const topBadge = document.getElementById("cues-top-badge");
    const topNote = document.getElementById("cues-top-note");

    if (guruName) guruName.textContent = cues.guru_name || "טום לי (Tom Lee)";
    if (stanceText) stanceText.textContent = cues.market_stance || "BULLISH";
    if (spTarget) spTarget.textContent = cues.sp500_year_end_target || "5,700 - 6,000+";
    if (minerviniPos) minerviniPos.textContent = cues.minervini_exposure_level || "60% - 80% Long";
    if (qullaSent) qullaSent.textContent = cues.qulla_sentiment || "High Alpha Wave (בסיסי מומנטום)";
    if (thesisText) thesisText.textContent = cues.key_thesis || "";

    if (cues.ftd_status) {
      if (ftdBadge) ftdBadge.textContent = cues.ftd_status.badge || "🟢 מגמה פעילה";
      if (ftdNote) ftdNote.textContent = cues.ftd_status.detail || "";
    }
    if (cues.market_top_detector) {
      if (topBadge) topBadge.textContent = cues.market_top_detector.badge || "🟢 סיכון נמוך";
      if (topNote) topNote.textContent = cues.market_top_detector.detail || "";
    }

    if (chipsContainer && cues.granny_shots_picks) {
      chipsContainer.innerHTML = cues.granny_shots_picks.map(sym => `
        <div class="granny-chip" onclick="quickAnalyze('${sym}')" title="לחץ לאנליזה מלאה של ${sym}">
          <span class="granny-sym">${sym}</span>
          <span class="granny-theme">Core Pick</span>
        </div>
      `).join("");
    }
  }

  // 2. Update Filter Button Counts & Filter Candidates Grid
  const allList = candidates || [];
  const peadList = allList.filter(c => c.is_pead_winner || (c.pead_score && c.pead_score >= 65));
  const vcpList = allList.filter(c => c.is_vcp || (c.pattern && c.pattern.includes("VCP")));
  const grannyList = allList.filter(c => c.is_tom_lee_pick);

  const setBtnTxt = (id, label, cnt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = `${label} (${cnt})`;
  };
  setBtnTxt("scan-filter-all", "📡 כל המועמדות", allList.length);
  setBtnTxt("scan-filter-pead", "🚀 מנצחות דוחות PEAD", peadList.length);
  setBtnTxt("scan-filter-vcp", "🎯 תבניות VCP & VDU", vcpList.length);
  setBtnTxt("scan-filter-granny", "⭐ מניות ליבה טום לי", grannyList.length);

  let filtered = allList;
  if (activeScannerFilter === "pead") filtered = peadList;
  else if (activeScannerFilter === "vcp") filtered = vcpList;
  else if (activeScannerFilter === "granny") filtered = grannyList;

  const grid = document.getElementById("scanner-grid");
  if (!grid) return;

  if (!filtered || filtered.length === 0) {
    grid.innerHTML = `<div style="color: #94a3b8; padding: 2rem; text-align: center; grid-column: 1 / -1;">לא נמצאו מניות בקטגוריה זו כרגע. נסה לעבור ל"כל המועמדות".</div>`;
    return;
  }

  grid.innerHTML = filtered.map(c => {
    const dist150 = c.dist_sma_150 !== undefined ? c.dist_sma_150 : (c.dist_sma150_pct || 0);
    const dist52w = c.dist_52w_high !== undefined ? c.dist_52w_high : (c.dist_52w_high_pct || 0);
    const pivotVal = c.pivot_trigger ? `$${Number(c.pivot_trigger).toFixed(2)}` : '--';
    
    return `
    <div class="candidate-card">
      <div class="candidate-top">
        <div class="cand-symbol-box">
          <h4>
            ${c.symbol}
            ${c.is_tom_lee_pick ? '<span style="background: rgba(245,158,11,0.2); color:#fbbf24; border:1px solid #f59e0b; font-size:0.68rem; font-weight:700; padding:0.15rem 0.4rem; border-radius:4px; margin-right:0.4rem;">⭐ Granny Shot</span>' : ''}
            ${c.is_pead_winner ? `<span style="background: rgba(6,182,212,0.2); color:#7dd3fc; border:1px solid #38bdf8; font-size:0.68rem; font-weight:700; padding:0.15rem 0.4rem; border-radius:4px; margin-right:0.35rem;" title="${c.pead_summary || ''}">🚀 PEAD ${c.pead_score}/100</span>` : ''}
          </h4>
          <span class="cand-price">$${Number(c.price).toFixed(2)}</span>
        </div>
        <div class="cand-score-badge">
          ${c.status_color || "🟢"} ${c.score}
        </div>
      </div>

      <div class="cand-pattern-row">
        <span class="cand-pattern-badge">${c.pattern || "בסיס מומנטום"}</span>
        <p class="cand-action-text">${c.action}</p>
        ${c.pead_summary ? `<p style="font-size:0.75rem; color:#6ee7b7; margin-top:0.25rem;">${c.pead_summary}</p>` : ''}
      </div>

      <div class="cand-metrics-table">
        <div class="cand-m-item">
          <span class="cand-m-lbl">מרחק מ-SMA 150</span>
          <span class="cand-m-val" style="color: ${dist150 >= 0 ? '#34d399' : '#f87171'};">
            ${dist150 >= 0 ? '+' : ''}${dist150}%
          </span>
        </div>
        <div class="cand-m-item">
          <span class="cand-m-lbl">מרחק משיא 52 שב'</span>
          <span class="cand-m-val">-${dist52w}%</span>
        </div>
        <div class="cand-m-item">
          <span class="cand-m-lbl">נפח יחסי (RVOL)</span>
          <span class="cand-m-val">${c.rvol}x</span>
        </div>
        <div class="cand-m-item">
          <span class="cand-m-lbl">טריגר פריצה (Pivot)</span>
          <span class="cand-m-val" style="color: #38bdf8;">${pivotVal}</span>
        </div>
      </div>

      <div class="cand-actions-row">
        <button class="btn-cand-add" onclick="addFromScanner('${c.symbol}', this)">
          <span>+ הוסף למעקב</span>
        </button>
        <button class="btn-cand-analyze" onclick="quickAnalyze('${c.symbol}')">
          <span>🔍 נתח בגרף</span>
        </button>
      </div>
    </div>
    `;
  }).join("");
}

async function addFromScanner(symbol, btnElement) {
  if (btnElement) {
    btnElement.disabled = true;
    btnElement.innerHTML = `<span>מוסיף...</span>`;
  }

  try {
    const res = await fetch("/api/watchlist/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: symbol })
    });
    const result = await res.json();
    if (res.ok) {
      if (btnElement) {
        btnElement.style.background = "#059669";
        btnElement.style.color = "#ffffff";
        btnElement.innerHTML = `<span>✓ נוסף למעקב!</span>`;
      }
      // Refresh cards in background
      loadWatchlistCards(true);
    } else {
      alert(`לא ניתן להוסיף: ${result.error || "שגיאה"}`);
      if (btnElement) {
        btnElement.disabled = false;
        btnElement.innerHTML = `<span>+ הוסף למעקב</span>`;
      }
    }
  } catch (err) {
    alert(`שגיאת רשת: ${err.message}`);
    if (btnElement) {
      btnElement.disabled = false;
      btnElement.innerHTML = `<span>+ הוסף למעקב</span>`;
    }
  }
}

// ==========================================
// FOCUSED NEWS & CATALYSTS FEED (חדשות וסנטימנט ממוקד)
// ==========================================
async function loadFocusedNews(ticker) {
  const badge = document.getElementById("news-ticker-badge");
  const container = document.getElementById("news-items-grid");

  if (badge) badge.textContent = ticker;
  if (container) {
    container.innerHTML = `<div class="news-loading-msg">סורק קטליזטורים וכותרות ממוקדות עבור ${ticker}...</div>`;
  }

  try {
    const res = await fetch(`/api/news?ticker=${encodeURIComponent(ticker)}`);
    const data = await res.json();
    renderNews(data.news, ticker);
  } catch (err) {
    console.error("News fetch error:", err);
    if (container) {
      container.innerHTML = `<div class="news-loading-msg">לא הצלחנו למשוך כותרות חדשות כרגע: ${err.message}</div>`;
    }
  }
}

function renderNews(newsList, ticker) {
  const container = document.getElementById("news-items-grid");
  if (!container) return;

  if (!newsList || newsList.length === 0) {
    container.innerHTML = `<div class="news-loading-msg">אין התלחששויות רשת או כותרות מהותיות חריגות ב-24 השעות האחרונות עבור ${ticker}. (נקי מרעש)</div>`;
    return;
  }

  container.innerHTML = newsList.map(item => `
    <div class="news-item-card">
      <div class="news-item-top">
        <span class="news-cat-badge">${item.category || "אירוע שוק"}</span>
        <span class="news-source">${item.source || "Finance Feed"}</span>
      </div>
      <a href="${item.link}" target="_blank" rel="noopener noreferrer" class="news-headline" title="פתח כתבה">
        ${item.title}
      </a>
      <span class="news-pubdate">${item.pubDate || "היום"}</span>
    </div>
  `).join("");
}

// ==========================================
// TRADE THESIS LIFECYCLE & BENCHMARK TRACKER
// ==========================================
function renderThesisTracker(tt, symbol) {
  const card = document.getElementById("thesis-tracker-card");
  if (!card) return;

  if (!tt) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");

  // Date & Days Active
  const dateEl = document.getElementById("th-date");
  const daysEl = document.getElementById("th-days-active");
  if (dateEl) dateEl.textContent = tt.created_date || "--";
  if (daysEl) daysEl.textContent = `יום ${tt.days_active} במעקב`;

  // Baseline Price & Change
  const basePriceEl = document.getElementById("th-base-price");
  const priceChangeEl = document.getElementById("th-price-change");
  if (basePriceEl) basePriceEl.textContent = `$${Number(tt.baseline_price).toFixed(2)}`;
  if (priceChangeEl) {
    const chg = tt.price_change_pct || 0;
    priceChangeEl.textContent = `${chg >= 0 ? '+' : ''}${chg}% מיום הזיהוי`;
    priceChangeEl.style.color = chg >= 0 ? '#34d399' : '#f87171';
  }

  // Baseline Pivot & Distance
  const basePivotEl = document.getElementById("th-base-pivot");
  const pivotDistEl = document.getElementById("th-pivot-dist");
  if (basePivotEl) basePivotEl.textContent = `$${Number(tt.baseline_pivot).toFixed(2)}`;
  if (pivotDistEl) {
    const curr = Number(tt.current_price);
    const pivot = Number(tt.baseline_pivot);
    if (curr >= pivot) {
      pivotDistEl.textContent = `נפרץ! (+${((curr - pivot) / pivot * 100).toFixed(1)}%)`;
      pivotDistEl.style.color = '#34d399';
    } else {
      pivotDistEl.textContent = `מרחק: -${((pivot - curr) / curr * 100).toFixed(1)}%`;
      pivotDistEl.style.color = '#38bdf8';
    }
  }

  // Broker Order Toggle sync inside Analysis view
  const ordInput = document.getElementById("analysis-order-toggle");
  const ordWrap = document.getElementById("analysis-order-toggle-wrap");
  const ordLbl = document.getElementById("analysis-order-toggle-label");
  const isOrd = Boolean(tt.order_placed);
  if (ordInput) ordInput.checked = isOrd;
  if (ordWrap) ordWrap.classList.toggle("order-active", isOrd);
  if (ordLbl) {
    ordLbl.textContent = isOrd ? "✅ הוראה הועברה בברוקר (נעול)" : "👀 מעקב / המלצה (ללא הוראה)";
  }

  // Active Stop vs Baseline Stop
  const stopLblEl = document.getElementById("th-stop-lbl");
  const baseStopEl = document.getElementById("th-base-stop");
  const stopDistEl = document.getElementById("th-stop-dist");
  const activeStop = Number(tt.active_stop || tt.baseline_stop || 0);
  const origStop = Number(tt.baseline_stop || 0);
  if (stopLblEl) {
    if (tt.stop_hit) {
      stopLblEl.textContent = "🚨 סטופ פעיל (נפרץ!)";
    } else if (isOrd && activeStop > origStop) {
      stopLblEl.textContent = "🛡️ סטופ פעיל (הועלה)";
    } else {
      stopLblEl.textContent = isOrd ? "🛡️ סטופ פעיל בברוקר" : "🛡️ סטופ מוצע (מתעדכן חי)";
    }
  }
  if (baseStopEl) {
    baseStopEl.textContent = `$${activeStop.toFixed(2)}`;
    baseStopEl.style.color = tt.stop_hit ? "#ef4444" : (activeStop >= Number(tt.baseline_pivot) && isOrd ? "#34d399" : "#f87171");
  }
  if (stopDistEl) {
    if (tt.stop_hit) {
      stopDistEl.textContent = `🚨 נגיעה ב-$${Number(tt.stop_hit_price || tt.current_price).toFixed(2)} — ודא יציאה!`;
      stopDistEl.style.color = "#ef4444";
    } else if (tt.stop_update_needed && tt.stop_update_needed.required) {
      stopDistEl.textContent = `🛡️ מומלץ להעלות ל-$${Number(tt.stop_update_needed.recommended_stop).toFixed(2)}`;
      stopDistEl.style.color = "#fbbf24";
    } else if (isOrd && activeStop > origStop) {
      stopDistEl.textContent = `סטופ מקורי: $${origStop.toFixed(2)} (מוגן)`;
      stopDistEl.style.color = "#34d399";
    } else {
      const distStop = activeStop > 0 ? (((Number(tt.current_price) - activeStop) / activeStop) * 100).toFixed(1) : "0.0";
      stopDistEl.textContent = isOrd ? `מרחק מהסטופ: +${distStop}%` : "מתעדכן אוטומטית עם השוק";
      stopDistEl.style.color = "#94a3b8";
    }
  }

  // Score Evolution
  const scoreEvolEl = document.getElementById("th-score-evolution");
  const scoreTrendEl = document.getElementById("th-score-trend");
  if (scoreEvolEl) scoreEvolEl.textContent = `${tt.baseline_score} ⬅️ ${tt.current_score}`;
  if (scoreTrendEl) {
    scoreTrendEl.textContent = tt.score_trend || "יציב";
    scoreTrendEl.style.color = tt.score_trend_color === "green" ? "#34d399" : (tt.score_trend_color === "red" ? "#f87171" : "#38bdf8");
  }

  // Lifecycle Badge
  const badge = document.getElementById("thesis-lifecycle-badge");
  if (badge) {
    badge.className = `lifecycle-badge badge-${tt.status_color || 'amber'}`;
    badge.textContent = tt.status_hebrew || "⏳ בהמתנה";
  }

  // Summary Note
  const summaryEl = document.getElementById("th-summary-note");
  if (summaryEl) summaryEl.textContent = tt.summary_note || "--";
}

function editCurrentThesisLevels() {
  if (!currentTicker || !currentAnalysisData) return;
  const tt = currentAnalysisData.thesis_tracking || {};
  const m = currentAnalysisData.master_decision || {};
  const curPiv = tt.baseline_pivot || m.entry_price || currentAnalysisData.current_price;
  const curStop = tt.baseline_stop || m.stop_loss || (curPiv * 0.94);

  const modal = document.getElementById("thesis-levels-modal");
  const titleEl = document.getElementById("thesis-levels-modal-title");
  const pivIn = document.getElementById("modal-thesis-pivot");
  const stopIn = document.getElementById("modal-thesis-stop");
  if (!modal || !pivIn || !stopIn) return;

  if (titleEl) titleEl.textContent = `✏️ עריכת ונעילת שערי תזה — ${currentTicker}`;
  pivIn.value = Number(curPiv).toFixed(2);
  stopIn.value = Number(curStop).toFixed(2);
  modal.classList.remove("hidden");
  setTimeout(() => pivIn.focus(), 40);
}
window.editCurrentThesisLevels = editCurrentThesisLevels;

function closeThesisLevelsModal() {
  const modal = document.getElementById("thesis-levels-modal");
  if (modal) modal.classList.add("hidden");
}
window.closeThesisLevelsModal = closeThesisLevelsModal;

async function submitThesisLevelsModal() {
  if (!currentTicker) return;
  const pivIn = document.getElementById("modal-thesis-pivot");
  const stopIn = document.getElementById("modal-thesis-stop");
  const piv = parseFloat(pivIn ? pivIn.value : "0");
  const stp = parseFloat(stopIn ? stopIn.value : "0");

  if (!(piv > 0 && stp > 0 && stp < piv)) {
    alert("שערים לא תקינים — שער הסטופ חייב להיות נמוך משער הכניסה.");
    return;
  }

  try {
    const res = await fetch("/api/thesis/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: currentTicker, pivot: piv, stop: stp }),
    });
    const d = await res.json();
    if (d.success) {
      closeThesisLevelsModal();
      showToastNotification(`🔒 השערים של ${currentTicker} ננעלו בזיכרון: כניסה $${piv.toFixed(2)}, סטופ $${stp.toFixed(2)}`);
      fetchAnalysis(currentTicker);
      loadWatchlistCards(true);
    }
  } catch (err) {
    alert("שגיאה בעדכון תזה: " + err.message);
  }
}
window.submitThesisLevelsModal = submitThesisLevelsModal;

async function toggleBrokerOrder(symbol, isChecked, ev) {
  if (ev && ev.stopPropagation) ev.stopPropagation();
  const sym = (symbol || currentTicker || "").toUpperCase();
  if (!sym) return;

  try {
    const res = await fetch("/api/thesis/toggle-order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: sym, order_placed: Boolean(isChecked) }),
    });
    const d = await res.json();
    if (!d.success) throw new Error(d.error || "שגיאה בעדכון סטטוס הוראה");

    if (isChecked) {
      showToastNotification(`✅ ${sym} סומנה כ'הוראה הועברה בברוקר' — השערים ננעלו ומעקב טרייד/סטופ הופעל!`);
    } else {
      showToastNotification(`👀 ${sym} חזרה למצב מעקב/המלצה חי — הנתונים והתזה יתעדכנו אוטומטית.`);
    }

    // Refresh Watchlist cards & current analysis if viewing this ticker
    loadWatchlistCards(false);
    if (currentTicker && currentTicker.toUpperCase() === sym) {
      fetchAnalysis(sym);
    }
  } catch (err) {
    alert("שגיאה בעדכון מתג ההוראה: " + err.message);
    loadWatchlistCards(false);
  }
}
window.toggleBrokerOrder = toggleBrokerOrder;

async function confirmStopMove(symbol, newStop, ev) {
  if (ev && ev.stopPropagation) ev.stopPropagation();
  const sym = (symbol || currentTicker || "").toUpperCase();
  const stopVal = parseFloat(newStop);
  if (!sym || !(stopVal > 0)) return;

  try {
    const res = await fetch("/api/thesis/stop-update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: sym, new_stop: stopVal }),
    });
    const d = await res.json();
    if (!d.success) throw new Error(d.error || "שגיאה בעדכון הסטופ");

    showToastNotification(`🛡️ הסטופ הפעיל של ${sym} עודכן ל-$${stopVal.toFixed(2)} וננעל במעקב!`);
    loadWatchlistCards(false);
    if (currentTicker && currentTicker.toUpperCase() === sym) {
      fetchAnalysis(sym);
    }
  } catch (err) {
    alert("שגיאה בעדכון הסטופ: " + err.message);
  }
}
window.confirmStopMove = confirmStopMove;

let _pendingConfirmCallback = null;

function closeConfirmActionModal() {
  const modal = document.getElementById("confirm-action-modal");
  if (modal) modal.classList.add("hidden");
  _pendingConfirmCallback = null;
}
window.closeConfirmActionModal = closeConfirmActionModal;

async function resetTickerThesis(symbol, ev) {
  if (ev && ev.stopPropagation) ev.stopPropagation();
  const sym = (symbol || currentTicker || "").toUpperCase();
  if (!sym) return;

  const modal = document.getElementById("confirm-action-modal");
  const titleEl = document.getElementById("confirm-modal-title");
  const msgEl = document.getElementById("confirm-modal-message");
  const okBtn = document.getElementById("confirm-modal-ok-btn");
  if (!modal || !msgEl || !okBtn) return;

  if (titleEl) titleEl.textContent = "🔄 אישור ניתוח מאפס";
  okBtn.textContent = "🔄 בצע ניתוח מאפס";
  msgEl.textContent = `האם לאפס את הזיכרון ולבצע 'ניתוח מאפס' עבור ${sym} לפי המחיר והבסיס העדכניים של היום?`;
  _pendingConfirmCallback = async () => {
    closeConfirmActionModal();
    try {
      const res = await fetch("/api/thesis/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: sym }),
      });
      const d = await res.json();
      if (d.success) {
        showToastNotification(`🔄 בוצע ניתוח מאפס עבור ${sym} — נקבעו שערים חדשים ונעולים להיום!`);
        loadWatchlistCards(true);
        if (currentTicker && currentTicker.toUpperCase() === sym) {
          fetchAnalysis(sym);
        }
      }
    } catch (err) {
      alert("שגיאה בניתוח מאפס: " + err.message);
    }
  };
  okBtn.onclick = () => {
    if (_pendingConfirmCallback) _pendingConfirmCallback();
  };
  modal.classList.remove("hidden");
}
window.resetTickerThesis = resetTickerThesis;

async function resetCurrentThesis() {
  return resetTickerThesis(currentTicker);
}

// ==========================================
// HAT 3 & 4: SMART CAPITAL ALLOCATOR ($8 + 25% TAX) & RISEUP CASHFLOW
// ==========================================
let currentCashflowData = null;
let currentCashflowAnalysis = null;
let lastAllocatorLoadedAt = 0;

function escapeHtmlAttr(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

async function loadCapitalAllocator() {
  // Auto-run first time user opens tab, or refresh if older than 2 minutes
  const now = Date.now();
  if (now - lastAllocatorLoadedAt > 120000) {
    await runCapitalAllocator();
  }
}
window.loadCapitalAllocator = loadCapitalAllocator;

async function runCapitalAllocator() {
  const cash = Math.max(parseFloat(document.getElementById("alloc-cash-input")?.value) || 3000, 0);
  const comm = Math.max(parseFloat(document.getElementById("alloc-comm-input")?.value) || 8, 0);
  const tax = Math.max(parseFloat(document.getElementById("alloc-tax-input")?.value) || 25, 0);
  const minNet = Math.max(parseFloat(document.getElementById("alloc-min-net-input")?.value) || 10, 0);
  const maxPosVal = document.getElementById("alloc-max-pos-input")?.value || "";
  const maxPosParam = maxPosVal.trim() ? `&max_positions=${encodeURIComponent(maxPosVal.trim())}` : "";

  const loadingEl = document.getElementById("alloc-loading");
  if (loadingEl) loadingEl.classList.remove("hidden");

  try {
    const url = `/api/allocator/recommend?cash=${cash}&commission=${comm}&tax=${tax}&min_profit=${minNet}${maxPosParam}`;
    const res = await fetch(url);
    const plan = await res.json();
    if (plan.error) throw new Error(plan.error);
    lastAllocatorLoadedAt = Date.now();
    renderAllocatorResults(plan);
  } catch (err) {
    const banner = document.getElementById("alloc-advice-banner");
    if (banner) banner.textContent = `שגיאה בחישוב הקצאת ההון: ${err.message}`;
  } finally {
    if (loadingEl) loadingEl.classList.add("hidden");
  }
}
window.runCapitalAllocator = runCapitalAllocator;

function renderAllocatorResults(plan) {
  const banner = document.getElementById("alloc-advice-banner");
  if (banner) banner.textContent = plan.allocation_advice || "--";

  const totals = plan.summary_totals || {};
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };

  setTxt("alloc-kpi-positions", `${plan.recommended_positions_count || 0} עסקאות`);
  setTxt("alloc-kpi-market", `${plan.market_stance || '--'} (חשיפה ${plan.exposure_level || '--'})`);
  setTxt("alloc-kpi-invested", `$${(totals.total_invested || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}`);
  setTxt("alloc-kpi-reserve", `מזומן בצד: $${(plan.cash_reserve || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}`);
  setTxt("alloc-kpi-net-profit", `+$${(totals.total_net_profit_tp2 || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}`);
  setTxt("alloc-kpi-net-pct", `+${(totals.total_net_return_pct || 0).toFixed(1)}% תשואה נקייה בכיס`);
  const feesPlusTax = (totals.total_commissions || 0) + (totals.total_tax_at_tp2 || 0);
  setTxt("alloc-kpi-fees-tax", `$${feesPlusTax.toLocaleString(undefined, {maximumFractionDigits: 0})}`);
  setTxt("alloc-kpi-drag-sub", `עמלות: $${(totals.total_commissions || 0).toFixed(0)} | מס ${plan.tax_rate_pct || 25}%: $${(totals.total_tax_at_tp2 || 0).toFixed(0)}`);
  setTxt("alloc-kpi-net-rr", `${(totals.portfolio_net_rr || 0).toFixed(2)} : 1`);
  setTxt("alloc-kpi-net-risk", `סיכון נטו בסטופ (כולל עמלות): -$${(totals.total_net_risk_at_stop || 0).toFixed(0)}`);

  const grid = document.getElementById("alloc-cards-grid");
  if (grid) {
    grid.innerHTML = "";
    const allocs = plan.allocations || [];
    if (allocs.length === 0) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;">אין כרגע מועמדות שעומדות בסף הרווח הנקי המבוקש (+${plan.min_net_profit_pct || 10}% אחרי עמלות ומס).</div>`;
    } else {
      allocs.forEach(a => {
        const card = document.createElement("div");
        card.className = "alloc-card";
        card.innerHTML = `
          <div class="alloc-card-head">
            <div>
              <span class="alloc-sym">${a.symbol}</span>
              <span style="font-size:0.85rem; color:#94a3b8; margin-right:0.4rem;">$${Number(a.price).toFixed(2)}</span>
            </div>
            <div style="display:flex; gap:0.35rem; align-items:center;">
              <span class="alloc-source-pill">${a.source || 'מומלצת'}</span>
              <span class="card-score-mini" style="padding:0.2rem 0.55rem;">${a.score}/10</span>
            </div>
          </div>

          <div style="font-size:0.78rem; color:#7dd3fc;">${a.why_picked || ''}</div>

          <div class="alloc-metrics-grid">
            <div class="alloc-metric">
              <span>כמות מניות והשקעה</span>
              <strong style="color:#38bdf8;">${a.shares} מניות ($${Number(a.invested_usd).toLocaleString(undefined,{maximumFractionDigits:0})})</strong>
            </div>
            <div class="alloc-metric">
              <span>רווח נטו בכיס (TP2 @ $${a.tp2})</span>
              <strong style="color:#34d399;">+$${Number(a.net_profit_tp2).toFixed(0)} (+${Number(a.net_profit_tp2_pct).toFixed(1)}%)</strong>
            </div>
            <div class="alloc-metric">
              <span>ברוטו ⬅️ עמלות ⬅️ מס ${a.tax_rate_pct}%</span>
              <strong style="color:#fbbf24;">$${Number(a.gross_profit_tp2).toFixed(0)} | -$${Number(a.commission_total).toFixed(0)} | -$${Number(a.tax_amount_tp2).toFixed(0)}</strong>
            </div>
            <div class="alloc-metric">
              <span>סיכון נטו (סטופ $${a.stop_loss}) | R/R נטו</span>
              <strong style="color:#fda4af;">-$${Number(a.net_loss_stop).toFixed(0)} | 1:${Number(a.net_rr_ratio).toFixed(2)}</strong>
            </div>
          </div>

          <div class="alloc-strategy-line">
            <strong>תוכנית פעולה אופטימלית:</strong> ${a.execution_strategy_hebrew}
          </div>

          <button class="card-open-btn" onclick="openStockAnalysis('${a.symbol}')">
            <span>🔍 פתח אנליזה וגרף מלא של ${a.symbol}</span>
          </button>
        `;
        grid.appendChild(card);
      });
    }
  }

  const exBox = document.getElementById("alloc-excluded-box");
  const exList = document.getElementById("alloc-excluded-list");
  if (exBox && exList) {
    const excluded = plan.excluded_candidates || [];
    if (excluded.length > 0) {
      exList.innerHTML = excluded.map(ex => `<span class="alloc-excluded-chip"><strong>${ex.symbol}:</strong> ${ex.reason}</span>`).join("");
      exBox.classList.remove("hidden");
    } else {
      exBox.classList.add("hidden");
    }
  }
}

async function transferFreeCashToAllocator() {
  if (!currentCashflowAnalysis) {
    await loadCashflowDashboard();
  }
  const totals = currentCashflowAnalysis?.totals || {};
  const batchUsd = currentCashflowAnalysis?.batching_plan?.recommended_batch_usd || totals.free_cashflow_usd || 0;
  if (batchUsd <= 0) {
    showToastNotification("⚠️ התזרים החודשי הנוכחי אינו חיובי. עדכן הכנסות/הוצאות למטה.");
    return;
  }
  const input = document.getElementById("alloc-cash-input");
  if (input) {
    input.value = Math.round(batchUsd);
    showToastNotification(`💸 הוזן הון פנוי של $${Math.round(batchUsd)} מהתזרים החודשי — מחשב הקצאה...`);
    await runCapitalAllocator();
  }
}
window.transferFreeCashToAllocator = transferFreeCashToAllocator;

// ==========================================
// RISEUP PERSONAL CASHFLOW & EXPENSE MANAGER
// ==========================================
async function loadCashflowDashboard() {
  try {
    const res = await fetch("/api/cashflow");
    const payload = await res.json();
    if (payload.error) throw new Error(payload.error);
    currentCashflowData = payload.data;
    currentCashflowAnalysis = payload.analysis;
    renderCashflowDashboard(currentCashflowData, currentCashflowAnalysis);
  } catch (err) {
    console.error("Cashflow load error:", err);
  }
}
window.loadCashflowDashboard = loadCashflowDashboard;

function renderCashflowDashboard(data, analysis) {
  if (!data || !analysis) return;

  const efEl = document.getElementById("cf-emergency-input");
  const fxEl = document.getElementById("cf-fx-input");
  if (efEl) efEl.value = data.emergency_fund_ils ?? 35000;
  if (fxEl) fxEl.value = data.usd_ils_rate ?? 3.65;

  const t = analysis.totals || {};
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };

  setTxt("cf-kpi-income", `${(t.total_income_ils || 0).toLocaleString()} ₪`);
  setTxt("cf-kpi-expenses", `${(t.total_expenses_ils || 0).toLocaleString()} ₪`);
  setTxt("cf-kpi-fixed-sub", `קבועות: ${(t.fixed_expenses_ils || 0).toLocaleString()} ₪ | משתנות: ${(t.variable_expenses_ils || 0).toLocaleString()} ₪`);

  const freeEl = document.getElementById("cf-kpi-free");
  if (freeEl) {
    freeEl.textContent = `${(t.free_cashflow_ils || 0).toLocaleString()} ₪`;
    freeEl.style.color = (t.free_cashflow_ils || 0) >= 0 ? "#34d399" : "#f43f5e";
  }
  setTxt("cf-kpi-free-usd", `שווה ערך ל-$${(t.free_cashflow_usd || 0).toLocaleString()} בחודש`);
  setTxt("cf-kpi-savings-rate", `${(t.savings_rate_pct || 0).toFixed(1)}%`);
  setTxt("cf-kpi-emergency-months", `כרית ביטחון: ${(t.emergency_months || 0).toFixed(1)} חודשי מחיה`);
  setTxt("cf-kpi-forecast", `$${(t.projected_3y_usd || 0).toLocaleString()} (3y) / $${(t.projected_5y_usd || 0).toLocaleString()} (5y)`);

  const bp = analysis.batching_plan || {};
  setTxt("cf-batching-headline", bp.headline || "💡 אסטרטגיית הפקדה לברוקר");
  setTxt("cf-batching-details", bp.details || "--");

  renderCashflowRows(data);
  renderCashflowCategoryBars(analysis.category_breakdown || []);
  renderRiseUpInsights(analysis.insights || []);
}

function renderCashflowRows(data) {
  const incBody = document.getElementById("cf-incomes-body");
  if (incBody) {
    incBody.innerHTML = "";
    (data.monthly_incomes || []).forEach((inc, idx) => {
      const row = document.createElement("div");
      row.className = "cf-item-row income-row";
      row.dataset.index = idx;
      row.innerHTML = `
        <input type="text" class="cf-inc-name" value="${escapeHtmlAttr(inc.name)}" placeholder="תיאור הכנסה">
        <input type="number" class="cf-inc-amount" value="${Number(inc.amount || 0)}" min="0" step="100" placeholder="₪">
        <input type="text" class="cf-inc-cat" value="${escapeHtmlAttr(inc.category || 'משכורת')}" placeholder="קטגוריה">
        <button class="cf-del-btn" onclick="removeCashflowIncomeRow(${idx})" title="מחק">✕</button>
      `;
      incBody.appendChild(row);
    });
  }

  const expBody = document.getElementById("cf-expenses-body");
  if (expBody) {
    expBody.innerHTML = "";
    const cats = ["דיור", "מזון", "תחבורה", "חשבונות", "מנויים", "פנאי", "בריאות", "השכלה", "אחר"];
    (data.monthly_expenses || []).forEach((exp, idx) => {
      const catOptions = cats.map(c => `<option value="${c}" ${exp.category === c ? "selected" : ""}>${c}</option>`).join("");
      const row = document.createElement("div");
      row.className = "cf-item-row";
      row.dataset.index = idx;
      row.innerHTML = `
        <input type="text" class="cf-exp-name" value="${escapeHtmlAttr(exp.name)}" placeholder="תיאור הוצאה">
        <input type="number" class="cf-exp-amount" value="${Number(exp.amount || 0)}" min="0" step="50" placeholder="₪">
        <select class="cf-exp-cat">${catOptions}</select>
        <label class="cf-fixed-toggle">
          <input type="checkbox" class="cf-exp-fixed" ${exp.fixed ? "checked" : ""}>
          <span>קבועה</span>
        </label>
        <button class="cf-del-btn" onclick="removeCashflowExpenseRow(${idx})" title="מחק">✕</button>
      `;
      expBody.appendChild(row);
    });
  }
}

function collectCashflowFormState() {
  const incomes = [];
  document.querySelectorAll("#cf-incomes-body .cf-item-row").forEach((row, i) => {
    incomes.push({
      id: `inc-${i + 1}`,
      name: row.querySelector(".cf-inc-name")?.value || "הכנסה",
      amount: parseFloat(row.querySelector(".cf-inc-amount")?.value) || 0,
      category: row.querySelector(".cf-inc-cat")?.value || "כללי",
    });
  });

  const expenses = [];
  document.querySelectorAll("#cf-expenses-body .cf-item-row").forEach((row, i) => {
    expenses.push({
      id: `exp-${i + 1}`,
      name: row.querySelector(".cf-exp-name")?.value || "הוצאה",
      amount: parseFloat(row.querySelector(".cf-exp-amount")?.value) || 0,
      category: row.querySelector(".cf-exp-cat")?.value || "אחר",
      fixed: Boolean(row.querySelector(".cf-exp-fixed")?.checked),
    });
  });

  return {
    usd_ils_rate: parseFloat(document.getElementById("cf-fx-input")?.value) || 3.65,
    emergency_fund_ils: parseFloat(document.getElementById("cf-emergency-input")?.value) || 0,
    broker_commission_usd: parseFloat(document.getElementById("alloc-comm-input")?.value) || 8.0,
    tax_rate_pct: parseFloat(document.getElementById("alloc-tax-input")?.value) || 25.0,
    monthly_incomes: incomes,
    monthly_expenses: expenses,
  };
}

function addCashflowIncomeRow() {
  const state = collectCashflowFormState();
  state.monthly_incomes.push({ id: `inc-${Date.now()}`, name: "הכנסה נוספת", amount: 0, category: "אחר" });
  currentCashflowData = state;
  renderCashflowRows(state);
}
window.addCashflowIncomeRow = addCashflowIncomeRow;

function addCashflowExpenseRow() {
  const state = collectCashflowFormState();
  state.monthly_expenses.push({ id: `exp-${Date.now()}`, name: "הוצאה חדשה", amount: 0, category: "אחר", fixed: false });
  currentCashflowData = state;
  renderCashflowRows(state);
}
window.addCashflowExpenseRow = addCashflowExpenseRow;

function removeCashflowIncomeRow(idx) {
  const state = collectCashflowFormState();
  state.monthly_incomes.splice(idx, 1);
  currentCashflowData = state;
  renderCashflowRows(state);
}
window.removeCashflowIncomeRow = removeCashflowIncomeRow;

function removeCashflowExpenseRow(idx) {
  const state = collectCashflowFormState();
  state.monthly_expenses.splice(idx, 1);
  currentCashflowData = state;
  renderCashflowRows(state);
}
window.removeCashflowExpenseRow = removeCashflowExpenseRow;

async function saveAndAnalyzeCashflow() {
  const state = collectCashflowFormState();
  try {
    const res = await fetch("/api/cashflow", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state),
    });
    const payload = await res.json();
    if (!payload.success) throw new Error(payload.error || "שגיאה בשמירה");
    currentCashflowData = payload.data;
    currentCashflowAnalysis = payload.analysis;
    renderCashflowDashboard(currentCashflowData, currentCashflowAnalysis);
    showToastNotification("✅ התזרים האישי נשמר ונותח בהצלחה!");
  } catch (err) {
    alert("שגיאה בשמירת התזרים: " + err.message);
  }
}
window.saveAndAnalyzeCashflow = saveAndAnalyzeCashflow;

function renderCashflowCategoryBars(categories) {
  const el = document.getElementById("cf-category-bars");
  if (!el) return;
  if (!categories || categories.length === 0) {
    el.innerHTML = `<p style="color:#94a3b8; font-size:0.85rem;">אין הוצאות להצגה.</p>`;
    return;
  }
  el.innerHTML = categories.map(c => `
    <div class="cf-cat-row">
      <div class="cf-cat-top">
        <span><strong>${c.category}</strong> (${c.pct_of_expenses}%)</span>
        <span>${Number(c.amount_ils).toLocaleString()} ₪</span>
      </div>
      <div class="cf-bar-track">
        <div class="cf-bar-fill" style="width: ${Math.min(c.pct_of_expenses, 100)}%;"></div>
      </div>
    </div>
  `).join("");
}

function renderRiseUpInsights(insights) {
  const el = document.getElementById("cf-insights-list");
  if (!el) return;
  if (!insights || insights.length === 0) {
    el.innerHTML = `<p style="color:#94a3b8; font-size:0.85rem;">הזן הכנסות והוצאות ולחץ "שמור ונתח תזרים" לקבלת תובנות.</p>`;
    return;
  }
  el.innerHTML = insights.map(ins => `
    <div class="riseup-insight-card type-${ins.type || 'info'}">
      <h4>${ins.title}</h4>
      <p>${ins.text}</p>
    </div>
  `).join("");
}

// ==========================================
// COMPONENT 5: TRADE POSTMORTEM JOURNAL & PERFORMANCE COACH
// ==========================================
async function loadPostmortemDashboard() {
  try {
    const comm = parseFloat(document.getElementById("alloc-comm-input")?.value) || 8;
    const tax = parseFloat(document.getElementById("alloc-tax-input")?.value) || 25;
    const res = await fetch(`/api/trades/postmortem?commission=${comm}&tax=${tax}`);
    const report = await res.json();
    if (report.error) throw new Error(report.error);
    renderPostmortemDashboard(report);
  } catch (err) {
    console.error("Postmortem load error:", err);
  }
}
window.loadPostmortemDashboard = loadPostmortemDashboard;

function renderPostmortemDashboard(report) {
  if (!report) return;
  const s = report.summary || {};
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };

  setTxt("pm-kpi-winrate", `${(s.win_rate_pct || 0).toFixed(1)}%`);
  setTxt("pm-kpi-counts", `${s.wins_count || 0} ניצחונות / ${s.losses_count || 0} הפסדים (${s.total_trades || 0} עסקאות)`);

  const netEl = document.getElementById("pm-kpi-net-pnl");
  const netVal = s.total_net_pnl_usd || 0;
  if (netEl) {
    netEl.textContent = `${netVal >= 0 ? "+" : "-"}$${Math.abs(netVal).toLocaleString(undefined, {maximumFractionDigits: 2})}`;
    netEl.style.color = netVal >= 0 ? "#34d399" : "#f43f5e";
  }
  setTxt("pm-kpi-gross-sub", `ברוטו לפני עמלה ומס: $${(s.total_gross_pnl_usd || 0).toLocaleString(undefined, {maximumFractionDigits: 2})}`);

  const expR = s.expectancy_net_r || 0;
  setTxt("pm-kpi-exp-r", `${expR >= 0 ? "+" : ""}${expR.toFixed(2)} R`);
  setTxt("pm-kpi-pf", `Profit Factor נטו: ${(s.profit_factor_net || 0).toFixed(2)} | ממוצע: $${(s.expectancy_net_usd || 0).toFixed(0)}/עסקה`);

  const totFeesTax = (s.total_commissions_usd || 0) + (s.total_tax_paid_usd || 0);
  setTxt("pm-kpi-fees-tax", `$${totFeesTax.toFixed(0)}`);
  setTxt("pm-kpi-fees-sub", `עמלות ($8): $${(s.total_commissions_usd || 0).toFixed(0)} | מס 25%: $${(s.total_tax_paid_usd || 0).toFixed(0)}`);

  setTxt("pm-kpi-shield", `$${(s.active_loss_shield_usd || 0).toFixed(0)}`);
  setTxt("pm-kpi-saved-sub", `מס שנחסך מקיזוז הפסדים: $${(s.total_tax_saved_usd || 0).toFixed(0)}`);

  const listEl = document.getElementById("pm-trades-list");
  if (listEl) {
    const trades = report.trades || [];
    if (trades.length === 0) {
      listEl.innerHTML = `<p style="color:#94a3b8; font-size:0.85rem;">אין עסקאות סגורות ביומן. הוסף עסקה למעלה!</p>`;
    } else {
      listEl.innerHTML = trades.map(t => {
        const isPos = t.net_pnl_usd >= 0;
        const badgeCls = t.diagnosis_color === "green" ? "sb-pos" : (t.diagnosis_color === "red" ? "sb-neg" : "sb-base");
        return `
          <div style="background:rgba(10,14,23,0.75); border:1px solid ${isPos ? 'rgba(16,185,129,0.3)' : 'rgba(244,63,94,0.3)'}; border-radius:10px; padding:0.75rem 0.9rem; display:flex; justify-content:space-between; align-items:center; gap:0.75rem; flex-wrap:wrap;">
            <div style="display:flex; flex-direction:column; gap:0.25rem;">
              <div style="display:flex; align-items:center; gap:0.5rem; flex-wrap:wrap;">
                <strong style="font-size:1.05rem; color:#38bdf8; font-family:var(--font-mono);">${escapeHtmlAttr(t.symbol)}</strong>
                <span style="font-size:0.78rem; color:#cbd5e1;">${t.shares} מניות • כניסה $${Number(t.entry_price).toFixed(2)} ⬅️ יציאה $${Number(t.exit_price).toFixed(2)} (סטופ $${Number(t.stop_loss).toFixed(2)})</span>
                <span class="sb-pill ${badgeCls}">${t.diagnosis_tag}</span>
              </div>
              <div style="font-size:0.76rem; color:#94a3b8;">
                סטאפ: <strong>${escapeHtmlAttr(t.setup_type)}</strong> | יציאה: ${escapeHtmlAttr(t.exit_reason)} | ברוטו: $${Number(t.gross_pnl_usd).toFixed(0)} | עמלה: -$${Number(t.commissions_usd).toFixed(0)} | מס: -$${Number(t.tax_paid_usd).toFixed(0)}${t.tax_shield_used_usd > 0 ? ` (קוזז מגן מס: $${Number(t.tax_shield_used_usd).toFixed(0)})` : ''}
              </div>
            </div>
            <div style="display:flex; align-items:center; gap:0.65rem;">
              <div style="text-align:left; font-family:var(--font-mono);">
                <div style="font-size:1rem; font-weight:800; color:${isPos ? '#34d399' : '#f43f5e'};">
                  ${isPos ? '+' : '-'}$${Math.abs(t.net_pnl_usd).toFixed(2)} (${t.net_pnl_pct >= 0 ? '+' : ''}${t.net_pnl_pct}%)
                </div>
                <div style="font-size:0.75rem; color:#7dd3fc;">${t.realized_net_r >= 0 ? '+' : ''}${t.realized_net_r}R נטו</div>
              </div>
              <button class="cf-del-btn" onclick="deletePostmortemTrade('${t.id}')" title="מחק עסקה מהיומן">✕</button>
            </div>
          </div>
        `;
      }).join("");
    }
  }

  const coachEl = document.getElementById("pm-coach-insights");
  if (coachEl) {
    const ins = report.coaching_insights || [];
    coachEl.innerHTML = ins.map(i => `
      <div class="riseup-insight-card type-${i.type || 'info'}">
        <h4>${i.title}</h4>
        <p>${i.text}</p>
      </div>
    `).join("");
  }
}

async function addPostmortemTrade() {
  const payload = {
    symbol: document.getElementById("pm-symbol")?.value || "NVDA",
    shares: parseInt(document.getElementById("pm-shares")?.value || "10", 10),
    entry_price: parseFloat(document.getElementById("pm-entry-price")?.value || "100"),
    exit_price: parseFloat(document.getElementById("pm-exit-price")?.value || "115"),
    stop_loss: parseFloat(document.getElementById("pm-stop-loss")?.value || "94"),
    num_orders: parseInt(document.getElementById("pm-orders")?.value || "2", 10),
    setup_type: document.getElementById("pm-setup")?.value || "VCP / Stage 2",
    exit_reason: document.getElementById("pm-reason")?.value || "TP2",
    commission: parseFloat(document.getElementById("alloc-comm-input")?.value) || 8,
    tax: parseFloat(document.getElementById("alloc-tax-input")?.value) || 25,
  };

  try {
    const res = await fetch("/api/trades/postmortem/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const report = await res.json();
    if (!report.success) throw new Error(report.error || "שגיאה בהוספת עסקה");
    renderPostmortemDashboard(report);
    showToastNotification(`🏆 העסקה ב-${payload.symbol.toUpperCase()} נוספה ליומן ונותחה על ידי מאמן הביצועים!`);
  } catch (err) {
    alert("שגיאה בהוספת עסקה: " + err.message);
  }
}
window.addPostmortemTrade = addPostmortemTrade;

async function deletePostmortemTrade(tradeId) {
  try {
    const comm = parseFloat(document.getElementById("alloc-comm-input")?.value) || 8;
    const tax = parseFloat(document.getElementById("alloc-tax-input")?.value) || 25;
    const res = await fetch("/api/trades/postmortem/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: tradeId, commission: comm, tax: tax }),
    });
    const report = await res.json();
    if (!report.success) throw new Error(report.error || "שגיאה במחיקת עסקה");
    renderPostmortemDashboard(report);
    showToastNotification("🗑️ העסקה הוסרה מהיומן.");
  } catch (err) {
    alert("שגיאה במחיקה: " + err.message);
  }
}
window.deletePostmortemTrade = deletePostmortemTrade;

function prefillTradePostmortemFromAnalysis() {
  if (!currentAnalysisData || !currentAnalysisData.master_decision) return;
  const m = currentAnalysisData.master_decision;
  const sz = currentAnalysisData.position_sizing || {};
  const setVal = (id, v) => {
    const el = document.getElementById(id);
    if (el) el.value = v;
  };
  setVal("pm-symbol", currentAnalysisData.symbol || "NVDA");
  setVal("pm-shares", sz.shares || 10);
  setVal("pm-entry-price", m.entry_price || currentAnalysisData.current_price || 100);
  setVal("pm-exit-price", m.take_profit_2 || m.take_profit_1 || 115);
  setVal("pm-stop-loss", m.stop_loss || 94);
  setVal("pm-orders", sz.num_orders_tp2 || 2);
  setVal("pm-setup", m.pattern?.name || "VCP / עוגן מיכוש 150");
  setVal("pm-reason", "TP2 (יעד מדוד)");

  switchTab("wealth");
  setTimeout(() => {
    document.getElementById("postmortem-panel")?.scrollIntoView({ behavior: "smooth" });
    showToastNotification(`📝 נתוני ${currentAnalysisData.symbol} הועתקו לטופס היומן — עדכן מחיר יציאה ולחץ "הוסף עסקה"!`);
  }, 150);
}
window.prefillTradePostmortemFromAnalysis = prefillTradePostmortemFromAnalysis;

// ==========================================
// ONE-MAN HEDGE FUND: INVESTMENT COMMITTEE, RED TEAM & PORTFOLIO HEAT
// ==========================================
function renderInvestmentCommittee(ic) {
  const card = document.getElementById("investment-committee-card");
  if (!card) return;
  if (!ic) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");

  const badgeEl = document.getElementById("ic-cio-badge");
  if (badgeEl) {
    badgeEl.textContent = ic.cio_verdict || "--";
    badgeEl.className = `sb-pill ${ic.cio_color === "green" ? "sb-pos" : (ic.cio_color === "red" ? "sb-neg" : "sb-final")}`;
  }

  const ratEl = document.getElementById("ic-cio-rationale");
  if (ratEl) ratEl.textContent = ic.cio_rationale || "";

  const rtScoreEl = document.getElementById("ic-rt-score");
  if (rtScoreEl) {
    rtScoreEl.textContent = `עמידות לסיכון: ${ic.red_team_score ?? "--"}/10${ic.veto_triggered ? " (אזהרת וטו!)" : ""}`;
    rtScoreEl.className = `sb-pill ${ic.veto_triggered ? "sb-neg" : (ic.red_team_score >= 7 ? "sb-pos" : "sb-final")}`;
  }

  const bullEl = document.getElementById("ic-bull-list");
  if (bullEl) {
    bullEl.innerHTML = (ic.bull_case || []).map(p => `<li>${p}</li>`).join("");
  }

  const bearEl = document.getElementById("ic-bear-list");
  if (bearEl) {
    bearEl.innerHTML = (ic.bear_case || []).map(p => `<li>${p}</li>`).join("");
  }

  const pmEl = document.getElementById("ic-premortem-list");
  if (pmEl) {
    pmEl.innerHTML = (ic.pre_mortem || []).map(p => `<li>⚡ ${p}</li>`).join("");
  }

  const memEl = document.getElementById("ic-memory-box");
  if (memEl) {
    const mem = ic.memory_recall || {};
    const sec = ic.sector_check || {};
    const rows = [];
    if (sec.sector) {
      rows.push(`<div>🧩 <strong>סקטור המניה:</strong> ${sec.sector} ${sec.warning ? `— <span style="color:#fbbf24;">${sec.warning}</span>` : '(ללא ריכוזיות סקטוריאלית חריגה בתיק)'}</div>`);
    }
    if (mem.ticker_history_note) rows.push(`<div>${mem.ticker_history_note}</div>`);
    if (mem.setup_history_note) rows.push(`<div>${mem.setup_history_note}</div>`);
    (mem.personal_rules || []).forEach(r => rows.push(`<div style="color:#7dd3fc;">${r}</div>`));
    if (rows.length === 0) {
      rows.push(`<div style="color:#94a3b8;">המוח הארגוני צובר נתונים — תעד עסקאות סגורות ביומן כדי שהמערכת תלמד מהביצועים האישיים שלך.</div>`);
    }
    memEl.innerHTML = rows.join("");
  }
}

async function loadPortfolioHeat() {
  try {
    const account = parseFloat(localStorage.getItem("global_account_size") || "10000");
    const comm = parseFloat(document.getElementById("alloc-comm-input")?.value) || 8;
    const res = await fetch(`/api/portfolio/heat?account=${account}&commission=${comm}`);
    const report = await res.json();
    if (report.error) throw new Error(report.error);
    renderPortfolioHeat(report);
  } catch (err) {
    console.error("Portfolio heat load error:", err);
  }
}
window.loadPortfolioHeat = loadPortfolioHeat;

function renderPortfolioHeat(rep) {
  if (!rep) return;
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };

  const badge = document.getElementById("ph-heat-badge");
  if (badge) {
    badge.textContent = rep.heat_badge || "🟢 חום תיק מבוקר";
    badge.className = `sb-pill ${rep.heat_color === "red" ? "sb-neg" : (rep.heat_color === "amber" ? "sb-final" : "sb-pos")}`;
  }

  const heatEl = document.getElementById("ph-kpi-heat");
  if (heatEl) {
    heatEl.textContent = `${(rep.total_heat_pct || 0).toFixed(2)}%`;
    heatEl.style.color = rep.heat_color === "red" ? "#f43f5e" : (rep.heat_color === "amber" ? "#fbbf24" : "#34d399");
  }
  setTxt("ph-kpi-heat-usd", `סיכון כולל בסטופ (כולל $16/פוזיציה): $${(rep.total_heat_usd || 0).toFixed(0)} (תקרה 6%)`);
  setTxt("ph-kpi-invested", `$${(rep.total_invested_usd || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}`);
  setTxt("ph-kpi-count", `${rep.positions_count || 0} פוזיציות פתוחות (${(rep.total_exposure_pct || 0).toFixed(1)}% מהתיק)`);
  setTxt("ph-kpi-remaining", `${(rep.remaining_heat_pct || 0).toFixed(2)}%`);

  const warnBox = document.getElementById("ph-warnings-box");
  if (warnBox) {
    const warns = rep.concentration_warnings || [];
    if (warns.length > 0) {
      warnBox.innerHTML = warns.map(w => `<div class="riseup-insight-card type-warning" style="margin-bottom:0.4rem;"><p>${w}</p></div>`).join("");
      warnBox.classList.remove("hidden");
    } else {
      warnBox.classList.add("hidden");
    }
  }

  const listEl = document.getElementById("ph-positions-list");
  if (listEl) {
    const pos = rep.positions || [];
    if (pos.length === 0) {
      listEl.innerHTML = `<p style="color:#94a3b8; font-size:0.84rem;">אין פוזיציות פתוחות רשומות כרגע (חום תיק 0%). הוסף פוזיציה למעלה כשאתה קונה מניה.</p>`;
    } else {
      listEl.innerHTML = pos.map(p => `
        <div style="background:rgba(10,14,23,0.75); border:1px solid rgba(56,189,248,0.25); border-radius:9px; padding:0.65rem 0.85rem; display:flex; justify-content:space-between; align-items:center; gap:0.5rem; flex-wrap:wrap;">
          <div>
            <strong style="color:#38bdf8; font-family:var(--font-mono); font-size:1rem;">${escapeHtmlAttr(p.symbol)}</strong>
            <span style="font-size:0.75rem; color:#94a3b8; margin-right:0.4rem;">(${escapeHtmlAttr(p.sector)})</span>
            <div style="font-size:0.77rem; color:#cbd5e1; margin-top:0.15rem;">
              ${p.shares} מניות • כניסה $${Number(p.entry_price).toFixed(2)} • סטופ $${Number(p.stop_loss).toFixed(2)} • שווי $${Number(p.invested_usd).toLocaleString(undefined,{maximumFractionDigits:0})}
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:0.6rem;">
            <span class="sb-pill sb-neg" title="סיכון בסטופ כולל $16 עמלה">-$${Number(p.risk_at_stop_usd).toFixed(0)} (${p.heat_pct}% חום)</span>
            <button class="cf-del-btn" onclick="removeOpenPositionUI('${p.id}')" title="סגור/הסר פוזיציה">✕</button>
          </div>
        </div>
      `).join("");
    }
  }

  const secEl = document.getElementById("ph-sector-bars");
  if (secEl) {
    const secs = rep.sector_breakdown || [];
    if (secs.length === 0) {
      secEl.innerHTML = `<p style="color:#94a3b8; font-size:0.84rem;">הפיזור הסקטוריאלי יוצג כאן ברגע שתזין פוזיציות פתוחות.</p>`;
    } else {
      secEl.innerHTML = secs.map(s => `
        <div class="cf-cat-row">
          <div class="cf-cat-top">
            <span><strong>${s.sector}</strong> (${s.symbols.join(", ")})</span>
            <span>$${Number(s.invested_usd).toLocaleString(undefined,{maximumFractionDigits:0})} (${s.pct_of_account}%)</span>
          </div>
          <div class="cf-bar-track">
            <div class="cf-bar-fill" style="width:${Math.min(s.pct_of_account, 100)}%; ${s.count >= 2 ? 'background: linear-gradient(90deg, #f59e0b, #ef4444);' : ''}"></div>
          </div>
        </div>
      `).join("");
    }
  }
}

async function addOpenPositionUI() {
  const payload = {
    symbol: document.getElementById("ph-symbol")?.value || "NVDA",
    shares: parseInt(document.getElementById("ph-shares")?.value || "10", 10),
    entry_price: parseFloat(document.getElementById("ph-entry")?.value || "100"),
    stop_loss: parseFloat(document.getElementById("ph-stop")?.value || "94"),
    account: parseFloat(localStorage.getItem("global_account_size") || "10000"),
    commission: parseFloat(document.getElementById("alloc-comm-input")?.value) || 8,
  };
  try {
    const res = await fetch("/api/portfolio/positions/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const rep = await res.json();
    if (!rep.success) throw new Error(rep.error || "שגיאה");
    renderPortfolioHeat(rep);
    showToastNotification(`🛡️ פוזיציה פתוחה ב-${payload.symbol.toUpperCase()} נוספה לבקר חום התיק!`);
  } catch (err) {
    alert("שגיאה בהוספת פוזיציה פתוחה: " + err.message);
  }
}
window.addOpenPositionUI = addOpenPositionUI;

async function removeOpenPositionUI(posId) {
  try {
    const res = await fetch("/api/portfolio/positions/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: posId,
        account: parseFloat(localStorage.getItem("global_account_size") || "10000"),
        commission: parseFloat(document.getElementById("alloc-comm-input")?.value) || 8,
      }),
    });
    const rep = await res.json();
    if (!rep.success) throw new Error(rep.error || "שגיאה");
    renderPortfolioHeat(rep);
    showToastNotification("🗑️ הפוזיציה הוסרה מבקר חום התיק.");
  } catch (err) {
    alert("שגיאה בהסרת פוזיציה: " + err.message);
  }
}
window.removeOpenPositionUI = removeOpenPositionUI;


