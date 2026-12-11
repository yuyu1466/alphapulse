/* AlphaPulse SPA Controller — Mobile-First Real-Time Stock Analysis */
(function () {
  "use strict";

  const LS_THEME = "ap_theme";
  const LS_FAVS = "ap_favorites";
  const LS_MEMOS = "ap_memos";
  const LS_HOLDINGS = "ap_holdings";

  const state = {
    activeTab: "diagnose",
    activeSim: "atr",
    symbol: "7203.T",
    range: "1y",
    stockData: null,
    chartOpts: { ichimoku: false, bb: false, fib: false, sma200: false, rsi: false, macd: false, tradeLines: true },
    rankingCat: "overall",
    rankingLoaded: false,
    compareSymbols: ["7203.T", "AAPL", "NVDA", "VOO"],
    compareData: null,
    btData: null,
    pfData: null,
    pfTarget: "max_sharpe",
    favorites: loadJSON(LS_FAVS, ["7203.T", "6758.T", "AAPL", "NVDA"]),
    memos: loadJSON(LS_MEMOS, {}),
    holdings: loadJSON(LS_HOLDINGS, [
      { symbol: "7203.T", amount_jpy: 400000 },
      { symbol: "8306.T", amount_jpy: 300000 },
      { symbol: "AAPL", amount_jpy: 450000 },
      { symbol: "NVDA", amount_jpy: 350000 },
      { symbol: "VOO", amount_jpy: 500000 },
    ]),
  };

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveJSON(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch {}
  }

  const $ = (id) => document.getElementById(id);

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove("show"), 2200);
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtYen(v) {
    if (v == null || isNaN(v)) return "—";
    const n = Math.round(v);
    return (n < 0 ? "-¥" : "¥") + Math.abs(n).toLocaleString("ja-JP");
  }

  function fmtPrice(v, currency) {
    return window.AlphaCharts.fmtPrice(v, currency);
  }

  function fmtMarketCap(v, currency) {
    if (!v) return "—";
    return window.AlphaCharts.fmtCompactMoney(v, currency) + (currency === "JPY" ? "円" : "");
  }

  function fmtRelTime(unixSec) {
    if (!unixSec) return "";
    const diff = Math.max(0, Math.floor(Date.now() / 1000) - unixSec);
    if (diff < 3600) return `${Math.max(1, Math.floor(diff / 60))}分前`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}時間前`;
    return `${Math.floor(diff / 86400)}日前`;
  }

  async function apiFetch(url, opts = {}) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const j = await res.json();
        if (j.detail) detail = j.detail;
      } catch {}
      throw new Error(detail);
    }
    return res.json();
  }

  // =========================================================================
  // Theme Switcher
  // =========================================================================
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute("content", theme === "dark" ? "#0B0F14" : "#F4F6F9");
    $("themeIconSun").style.display = theme === "dark" ? "block" : "none";
    $("themeIconMoon").style.display = theme === "light" ? "block" : "none";
    saveJSON(LS_THEME, theme);
    redrawVisibleCharts();
  }

  function initTheme() {
    const saved = loadJSON(LS_THEME, null);
    const initial = saved || (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    applyTheme(initial);
    $("themeToggleBtn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "dark" ? "light" : "dark");
    });
  }

  function redrawVisibleCharts() {
    if (state.activeTab === "diagnose" && state.stockData) {
      window.AlphaCharts.renderCandlestickChart($("mainChartCanvas"), state.stockData, state.chartOpts, $("mainChartHud"));
      window.AlphaCharts.renderFinancialsChart($("financialsCanvas"), state.stockData.financials, state.stockData.currency);
    }
    if (state.activeTab === "discover" && state.compareData) {
      window.AlphaCharts.renderCompareChart($("compareCanvas"), state.compareData, $("compareLegend"));
    }
    if (state.activeTab === "simulate") {
      if (state.activeSim === "backtest" && state.btData) {
        window.AlphaCharts.renderBacktestChart($("backtestCanvas"), state.btData);
      }
      if (state.activeSim === "portfolio" && state.pfData) {
        window.AlphaCharts.renderFrontierChart($("frontierCanvas"), state.pfData);
      }
    }
  }

  // =========================================================================
  // Navigation (3 Tabs + Sim 1-Screen-1-Function Switcher)
  // =========================================================================
  function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));

    if (tabName === "discover" && !state.rankingLoaded) {
      loadRankings(state.rankingCat, false);
    }
    if (tabName === "simulate") {
      // Sync currently diagnosed stock into ATR & Backtest inputs if user hasn't run them yet
      if (!$("atrResultArea").dataset.ran) $("atrSymbol").value = state.symbol;
      if (!$("btResultArea").dataset.ran) $("btSymbol").value = state.symbol;
    }
    setTimeout(redrawVisibleCharts, 30);
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function switchSim(simName) {
    state.activeSim = simName;
    document.querySelectorAll(".sim-tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.sim === simName));
    document.querySelectorAll(".sim-pane").forEach((p) => p.classList.toggle("active", p.id === `sim-${simName}`));
    setTimeout(redrawVisibleCharts, 30);
  }

  // =========================================================================
  // Market Header Bar
  // =========================================================================
  async function loadMarketBar(forceRefresh = false) {
    try {
      const data = await apiFetch(`/api/market?refresh=${forceRefresh ? 1 : 0}`);
      const bar = $("marketBar");
      bar.innerHTML = (data.indices || [])
        .map((idx) => {
          const chg = idx.change_pct || 0;
          const tone = idx.symbol === "^VIX" ? (chg >= 0 ? "tone-bear" : "tone-bull") : (chg >= 0 ? "tone-bull" : "tone-bear");
          const pStr = idx.price != null
            ? Number(idx.price).toLocaleString("ja-JP", { minimumFractionDigits: idx.decimals, maximumFractionDigits: idx.decimals })
            : "---";
          return `
            <div class="market-item" data-msym="${esc(idx.symbol)}" title="${esc(idx.label)}を診断">
              <span class="m-label">${esc(idx.short)}</span>
              <span class="m-price num">${pStr}</span>
              <span class="m-chg num ${tone}">${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%</span>
            </div>
          `;
        })
        .join("");

      bar.querySelectorAll(".market-item").forEach((el) => {
        el.addEventListener("click", () => {
          const sym = el.dataset.msym;
          if (sym && sym !== "JPY=X") {
            switchTab("diagnose");
            loadStock(sym);
          }
        });
      });
    } catch {
      // keep existing market bar on transient error
    }
  }

  // =========================================================================
  // TAB 1: Real-Time Search & Stock Diagnosis
  // =========================================================================
  let searchTimer = null;

  function initSearch() {
    const input = $("stockSearchInput");
    const dropdown = $("searchDropdown");

    input.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = input.value.trim();
      searchTimer = setTimeout(() => fetchSearchSuggestions(q), 180);
    });

    input.addEventListener("focus", () => {
      if (!dropdown.innerHTML.trim()) fetchSearchSuggestions(input.value.trim());
      dropdown.classList.add("open");
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".search-section")) dropdown.classList.remove("open");
    });

    $("searchForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = input.value.trim();
      dropdown.classList.remove("open");
      if (q) loadStock(q);
    });

    $("quickChips").querySelectorAll(".chip").forEach((ch) => {
      ch.addEventListener("click", () => {
        input.value = "";
        loadStock(ch.dataset.sym);
      });
    });
  }

  async function fetchSearchSuggestions(q) {
    const dropdown = $("searchDropdown");
    try {
      const data = await apiFetch(`/api/search?q=${encodeURIComponent(q)}&limit=10`);
      const list = data.results || [];
      if (!list.length) {
        dropdown.innerHTML = `<div class="search-item"><div class="search-item-sub">該当候補がありません。ティッカーを直接入力して「診断」を押してください。</div></div>`;
        dropdown.classList.add("open");
        return;
      }
      dropdown.innerHTML = list
        .map((item) => {
          const mCls = item.market === "JP" ? "badge-jp" : item.market === "CRYPTO" ? "badge-crypto" : "badge-us";
          return `
            <div class="search-item" data-sym="${esc(item.symbol)}">
              <div class="search-item-main">
                <div class="search-item-name">${esc(item.name)}</div>
                <div class="search-item-sub">${esc(item.en_name || "")}</div>
              </div>
              <div style="display:flex;align-items:center;gap:6px;flex-shrink:0">
                <span class="badge ${mCls}">${esc(item.market)}</span>
                <span class="mono" style="font-size:12px;font-weight:700">${esc(item.symbol)}</span>
              </div>
            </div>
          `;
        })
        .join("");

      dropdown.querySelectorAll(".search-item[data-sym]").forEach((row) => {
        row.addEventListener("click", () => {
          dropdown.classList.remove("open");
          $("stockSearchInput").value = "";
          loadStock(row.dataset.sym);
        });
      });
      dropdown.classList.add("open");
    } catch {}
  }

  async function loadStock(symbol, forceRefresh = false) {
    state.symbol = symbol;
    $("heroName").textContent = `${symbol} を分析中...`;
    $("verdictHeadline").textContent = "Yahoo Finance から最新株価・財務指標を取得しています...";

    try {
      const url = `/api/stock/${encodeURIComponent(symbol)}?range=${encodeURIComponent(state.range)}&refresh=${forceRefresh ? 1 : 0}`;
      const data = await apiFetch(url);
      state.symbol = data.symbol;
      state.stockData = data;
      renderStockDiagnosis(data);
    } catch (err) {
      showToast(`取得エラー: ${err.message}`);
      $("heroName").textContent = `取得できませんでした (${symbol})`;
      $("verdictHeadline").textContent = err.message;
    }
  }

  function renderStockDiagnosis(d) {
    // Quick chips active highlight
    $("quickChips").querySelectorAll(".chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.sym === d.symbol);
    });

    // Hero Header
    $("heroName").textContent = d.name;
    $("heroSymbol").textContent = d.symbol;
    const mktBadge = $("heroMarket");
    mktBadge.textContent = d.market;
    mktBadge.className = "badge " + (d.market === "JP" ? "badge-jp" : d.market === "CRYPTO" ? "badge-crypto" : "badge-us");
    const metaParts = [d.en_name !== d.name ? d.en_name : null, d.sector || null, d.exchange || null].filter(Boolean);
    $("heroMeta").textContent = metaParts.join(" · ") || d.asset_type;

    // Favorite Star
    updateFavButton(d.symbol);

    // Price & Change
    $("heroPrice").textContent = fmtPrice(d.price, d.currency);
    const chgEl = $("heroChange");
    const up = (d.change_pct || 0) >= 0;
    const sign = up ? "+" : "";
    const chgAbs = d.currency === "JPY" ? Math.round(d.change || 0).toLocaleString("ja-JP") : Number(d.change || 0).toFixed(2);
    chgEl.textContent = `${sign}${chgAbs} (${sign}${(d.change_pct || 0).toFixed(2)}%)`;
    chgEl.className = `hero-change num ${up ? "pill-bull" : "pill-bear"}`;

    $("heroMcap").textContent = d.market_cap ? `時価総額: ${fmtMarketCap(d.market_cap, d.currency)}` : "";
    const srcLabel = d.sources && d.sources.chart === "live" ? "リアルタイム取得" : d.sources && d.sources.chart === "seed" ? "初期キャッシュ" : "キャッシュ";
    $("heroSource").textContent = `● ${srcLabel}`;

    // 52W Range
    const r52 = d.fifty_two_week || {};
    if (r52.low != null && r52.high != null && r52.position_pct != null) {
      $("heroRange52").style.display = "flex";
      $("r52Low").textContent = "52週安 " + fmtPrice(r52.low, d.currency);
      $("r52High").textContent = "高 " + fmtPrice(r52.high, d.currency);
      $("r52Dot").style.left = `${r52.position_pct}%`;
    } else {
      $("heroRange52").style.display = "none";
    }

    // 3-Second Verdict
    const v = d.verdict;
    const pillCls = v.tone === "bull" ? "pill-bull" : v.tone === "bear" ? "pill-bear" : v.tone === "warn" ? "pill-warn" : "pill-neutral";
    $("verdictRing").className = `verdict-score-ring ${pillCls}`;
    $("verdictScore").textContent = v.score;
    $("verdictGrade").textContent = `ランク ${v.grade}`;
    $("verdictLabel").textContent = v.label;
    $("verdictLabel").className = `verdict-label tone-${v.tone}`;
    $("verdictHeadline").textContent = v.headline;

    $("subscoreStrip").innerHTML = (v.subscores || [])
      .map((s) => `<span class="subscore-pill">${esc(s.label)}<strong class="num">${s.score != null ? s.score : "—"}</strong></span>`)
      .join("");

    // Trade Guide (売買目安の金額)
    renderTradeGuide(d);

    // Best Backtest Strategy (相性No.1 売買ルール)
    renderBestStrategy(d);

    // Technical Signal Pills
    const sigs = (d.technicals && d.technicals.signals) || [];
    $("techSignalStrip").innerHTML = sigs
      .map((s) => `<span class="badge pill-${s.tone}">${esc(s.label)}</span>`)
      .join("");

    // Main Candlestick Chart
    window.AlphaCharts.renderCandlestickChart($("mainChartCanvas"), d, state.chartOpts, $("mainChartHud"));

    // 4 Basic Checks
    $("fourChecksGrid").innerHTML = (d.checks || [])
      .map((chk) => {
        const badgeCls = chk.status === "good" ? "pill-bull" : chk.status === "warn" ? "pill-bear" : chk.status === "ok" ? "pill-warn" : "pill-neutral";
        const metricsHtml = (chk.metrics || [])
          .map((m) => `<div class="check-metric"><span class="k">${esc(m.label)}</span><span class="v num">${esc(m.value)}</span></div>`)
          .join("");
        return `
          <div class="check-card">
            <div class="check-top">
              <span class="check-title">${esc(chk.title)}</span>
              <span class="badge ${badgeCls}">${esc(chk.status_label)}</span>
            </div>
            <p class="check-summary">${esc(chk.summary)}</p>
            <div class="check-metrics">${metricsHtml}</div>
          </div>
        `;
      })
      .join("");

    // Financials Bar Chart
    window.AlphaCharts.renderFinancialsChart($("financialsCanvas"), d.financials, d.currency);

    // 4-Quarter Earnings Surprise
    const surps = d.quarterly_surprises || [];
    if (!surps.length) {
      $("surpriseList").innerHTML = `<div class="empty-state" style="grid-column:1/-1;padding:18px 8px">四半期EPSデータはありません</div>`;
    } else {
      $("surpriseList").innerHTML = surps
        .map((q) => {
          const beat = q.beat === true;
          const miss = q.beat === false;
          const cls = beat ? "tone-bull" : miss ? "tone-bear" : "tone-neutral";
          const pctTxt = q.surprise_pct != null ? `${q.surprise_pct >= 0 ? "+" : ""}${q.surprise_pct.toFixed(1)}%` : "—";
          return `
            <div class="surprise-card">
              <div class="surprise-q">${esc(q.quarter)}</div>
              <div class="surprise-pct num ${cls}">${pctTxt}</div>
              <div class="surprise-detail num">実績 ${q.actual ?? "—"} / 予想 ${q.estimate ?? "—"}</div>
              <div style="margin-top:4px"><span class="badge ${beat ? "pill-bull" : miss ? "pill-bear" : "pill-neutral"}">${beat ? "予想超え Beat" : miss ? "下振れ Miss" : "—"}</span></div>
            </div>
          `;
        })
        .join("");
    }

    // Related News
    const news = d.news || [];
    if (!news.length) {
      $("newsList").innerHTML = `<div class="empty-state" style="padding:18px 8px">関連ニュースが見つかりませんでした</div>`;
    } else {
      $("newsList").innerHTML = news
        .slice(0, 6)
        .map(
          (n) => `
          <a class="news-item" href="${esc(n.link)}" target="_blank" rel="noopener noreferrer">
            <div class="news-title">${esc(n.title)}</div>
            <div class="news-meta">${esc(n.publisher)} · ${fmtRelTime(n.published_at)}</div>
          </a>
        `
        )
        .join("");
    }

    // Load per-ticker auto-saving memo
    loadMemoForSymbol(d.symbol);
  }

  function updateFavButton(sym) {
    const starred = state.favorites.includes(sym);
    const btn = $("heroFavBtn");
    btn.classList.toggle("starred", starred);
    btn.querySelector("polygon").setAttribute("fill", starred ? "currentColor" : "none");
  }

  function toggleFavorite(sym) {
    const idx = state.favorites.indexOf(sym);
    if (idx >= 0) {
      state.favorites.splice(idx, 1);
      showToast(`${sym} をお気に入りから解除`);
    } else {
      state.favorites.unshift(sym);
      showToast(`${sym} をお気に入りに追加`);
    }
    saveJSON(LS_FAVS, state.favorites);
    if (state.symbol === sym) updateFavButton(sym);
    if (state.activeTab === "discover" && state.rankingCat === "favorites") {
      loadRankings("favorites", false);
    }
  }

  // Auto-saving Memo
  function loadMemoForSymbol(sym) {
    const entry = state.memos[sym] || { text: "", tag: "", updated: "" };
    $("stockMemoInput").value = entry.text || "";
    $("memoStatus").textContent = entry.updated ? `保存済み ${entry.updated}` : "自動保存ON";
    $("memoTags").querySelectorAll(".chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.tag === entry.tag);
    });
  }

  function initMemoAndChartControls() {
    let memoTimer = null;
    const saveCurrentMemo = (newTag) => {
      const sym = state.symbol;
      const cur = state.memos[sym] || { text: "", tag: "", updated: "" };
      const now = new Date();
      const hhmm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
      state.memos[sym] = {
        text: $("stockMemoInput").value,
        tag: newTag !== undefined ? newTag : cur.tag,
        updated: hhmm,
      };
      saveJSON(LS_MEMOS, state.memos);
      $("memoStatus").textContent = `保存済み ${hhmm}`;
    };

    $("stockMemoInput").addEventListener("input", () => {
      $("memoStatus").textContent = "保存中...";
      clearTimeout(memoTimer);
      memoTimer = setTimeout(() => saveCurrentMemo(), 350);
    });

    $("memoTags").querySelectorAll(".chip").forEach((ch) => {
      ch.addEventListener("click", () => {
        const curTag = (state.memos[state.symbol] || {}).tag;
        const nextTag = curTag === ch.dataset.tag ? "" : ch.dataset.tag;
        saveCurrentMemo(nextTag);
        loadMemoForSymbol(state.symbol);
      });
    });

    $("heroFavBtn").addEventListener("click", () => toggleFavorite(state.symbol));

    // Range Selector
    $("rangeSelector").querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("rangeSelector").querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.range = btn.dataset.range;
        loadStock(state.symbol);
      });
    });

    // Collapsible Technical Indicator Checkboxes
    $("indicatorToggles").querySelectorAll('input[type="checkbox"]').forEach((cb) => {
      cb.addEventListener("change", () => {
        state.chartOpts[cb.dataset.ind] = cb.checked;
        cb.closest(".toggle-pill").classList.toggle("on", cb.checked);
        if (state.stockData) {
          window.AlphaCharts.renderCandlestickChart($("mainChartCanvas"), state.stockData, state.chartOpts, $("mainChartHud"));
        }
      });
    });

    // Trade guide overlay toggle & jump to ATR sizing
    const tlCb = $("tradeLinesToggle");
    if (tlCb) {
      tlCb.addEventListener("change", () => {
        state.chartOpts.tradeLines = tlCb.checked;
        tlCb.closest(".toggle-pill").classList.toggle("on", tlCb.checked);
        if (state.stockData) {
          window.AlphaCharts.renderCandlestickChart($("mainChartCanvas"), state.stockData, state.chartOpts, $("mainChartHud"));
        }
      });
    }
    const jumpBtn = $("jumpAtrBtn");
    if (jumpBtn) {
      jumpBtn.addEventListener("click", () => {
        $("atrSymbol").value = state.symbol;
        const tg = state.stockData && state.stockData.trade_guide;
        $("atrManualStop").value = tg ? tg.stop_loss : "";
        switchTab("simulate");
        switchSim("atr");
        runAtrCalc();
      });
    }
    const jumpBtBtn = $("jumpBestBtBtn");
    if (jumpBtBtn) {
      jumpBtBtn.addEventListener("click", () => {
        const bs = state.stockData && state.stockData.best_strategy;
        const strat = bs && bs.best ? bs.best.strategy : "sma_cross";
        const rng = bs && ["1y", "3y", "5y"].includes(bs.range) ? bs.range : "1y";
        openBacktestWithRule(strat, rng);
      });
    }
  }

  function openBacktestWithRule(strategy, range) {
    $("btSymbol").value = state.symbol;
    $("btStrategy").value = strategy;
    if (["1y", "3y", "5y"].includes(range)) $("btRange").value = range;
    $("btMode").value = "long_only";
    switchTab("simulate");
    switchSim("backtest");
    runBacktest();
  }

  function renderBestStrategy(d) {
    const card = $("bestStrategyCard");
    const bs = d.best_strategy;
    if (!bs || !bs.best) {
      card.style.display = "none";
      return;
    }
    card.style.display = "block";
    const b = bs.best;
    const retCls = b.total_return_pct >= 0 ? "tone-bull" : "tone-bear";
    const exCls = b.excess_return_pct >= 0 ? "tone-bull" : "tone-bear";
    const sign = (v) => (v >= 0 ? "+" : "");

    $("bestStrategySub").textContent = `${bs.range_label}（${bs.period_days}営業日）で5ルールを自動検証した結果の1位`;
    const sigEl = $("bestStrategySignal");
    sigEl.textContent = b.current_signal;
    sigEl.className = `badge pill-${b.current_signal_tone}`;

    $("bestStrategyHero").innerHTML = `
      <div>
        <div class="best-rule-name">1位：${esc(b.label)}</div>
        <div class="best-rule-desc">${esc(b.desc)}</div>
      </div>
      <div class="best-rule-ret">
        <div class="big num ${retCls}">${sign(b.total_return_pct)}${b.total_return_pct}%</div>
        <div class="sub num">100万円 → ${fmtYen(b.final_equity)}</div>
      </div>
    `;

    $("bestStrategyKpis").innerHTML = `
      <div class="kpi-box">
        <div class="kpi-lbl">バイ＆ホールド比</div>
        <div class="kpi-val num ${exCls}" style="font-size:16px">${sign(b.excess_return_pct)}${b.excess_return_pct}%</div>
        <div class="kpi-sub num">B&amp;H: ${sign(b.bh_return_pct)}${b.bh_return_pct}%</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-lbl">勝率 / 取引回数</div>
        <div class="kpi-val num" style="font-size:16px">${b.win_rate_pct}%</div>
        <div class="kpi-sub num">決済 ${b.num_trades}回 · PF ${b.profit_factor}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-lbl">最大ドローダウン</div>
        <div class="kpi-val num tone-bear" style="font-size:16px">${b.max_drawdown_pct}%</div>
        <div class="kpi-sub">最大下落幅</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-lbl">シャープレシオ</div>
        <div class="kpi-val num" style="font-size:16px">${b.sharpe}</div>
        <div class="kpi-sub">リスク効率</div>
      </div>
    `;

    $("bestStrategyNote").textContent = `100万円運用・買いのみ・手数料0.1%（過去実績）`;

    const listEl = $("allRulesList");
    listEl.innerHTML = (bs.ranking || [])
      .map((r) => {
        const rc = r.total_return_pct >= 0 ? "tone-bull" : "tone-bear";
        return `
          <div class="rule-rank-row" data-strat="${esc(r.strategy)}" title="タップしてバックテスト実行">
            <div class="rule-rank-left">
              <span class="rank-num ${r.rank === 1 ? "top3" : ""} num" style="width:24px;height:24px;font-size:11.5px">${r.rank}</span>
              <div>
                <div style="font-size:12.5px;font-weight:700">${esc(r.label)}</div>
                <div style="font-size:11px;color:var(--text-muted)">勝率 ${r.win_rate_pct}% · 最大DD ${r.max_drawdown_pct}% · Sharpe ${r.sharpe}</div>
              </div>
            </div>
            <div class="rule-rank-right">
              <div class="num ${rc}" style="font-size:13.5px;font-weight:800">${sign(r.total_return_pct)}${r.total_return_pct}%</div>
              <div style="font-size:10.5px;color:var(--text-muted)">${esc(r.current_signal)}</div>
            </div>
          </div>
        `;
      })
      .join("");

    const targetRange = ["1y", "3y", "5y"].includes(bs.range) ? bs.range : "1y";
    listEl.querySelectorAll(".rule-rank-row").forEach((row) => {
      row.addEventListener("click", () => openBacktestWithRule(row.dataset.strat, targetRange));
    });
  }

  function renderTradeGuide(d) {
    const card = $("tradeGuideCard");
    const tg = d.trade_guide;
    if (!tg) {
      card.style.display = "none";
      return;
    }
    card.style.display = "block";
    const cur = tg.currency;
    const isUsd = cur !== "JPY";
    const fx = tg.usdjpy || 1;
    const jpySub = (v) => (isUsd ? `<div class="tg-jpy num">約 ${fmtYen(v * fx)}</div>` : "");
    const jpyRangeSub = (lo, hi) => (isUsd ? `<div class="tg-jpy num">約 ${fmtYen(lo * fx)}〜${fmtYen(hi * fx)}</div>` : "");

    $("tradeGuideRR").textContent = `RR 1 : ${tg.rr_ratio.toFixed(1)}`;
    $("tradeGuideSub").textContent = tg.in_buy_zone
      ? "現在値は押し目・買い検討ゾーン圏内です（参考値）"
      : "ATR・移動平均・目標株価から算出した参考価格";

    $("tradeGuideGrid").innerHTML = `
      <div class="tg-box">
        <div class="tg-head">
          <span class="tg-label" style="color:var(--accent)">買い目安（押し目）</span>
          <span class="tg-pct num" style="color:var(--accent)">${tg.buy_low_pct}%〜${tg.buy_high_pct >= 0 ? "+" : ""}${tg.buy_high_pct}%</span>
        </div>
        <div class="tg-price num">${fmtPrice(tg.buy_low, cur)}<span style="font-size:12px;font-weight:600;color:var(--text-muted)">〜</span>${fmtPrice(tg.buy_high, cur)}</div>
        ${jpyRangeSub(tg.buy_low, tg.buy_high)}
        <div class="tg-basis">${esc(tg.buy_basis)}</div>
      </div>
      <div class="tg-box">
        <div class="tg-head">
          <span class="tg-label tone-bull">利確目安①（短期）</span>
          <span class="tg-pct num tone-bull">+${tg.tp1_pct}%</span>
        </div>
        <div class="tg-price num tone-bull">${fmtPrice(tg.take_profit_1, cur)}</div>
        ${jpySub(tg.take_profit_1)}
        <div class="tg-basis">${esc(tg.tp1_basis)}</div>
      </div>
      <div class="tg-box">
        <div class="tg-head">
          <span class="tg-label tone-bull">利確目安②（目標）</span>
          <span class="tg-pct num tone-bull">+${tg.tp2_pct}%</span>
        </div>
        <div class="tg-price num tone-bull">${fmtPrice(tg.take_profit_2, cur)}</div>
        ${jpySub(tg.take_profit_2)}
        <div class="tg-basis">${esc(tg.tp2_basis)}</div>
      </div>
      <div class="tg-box">
        <div class="tg-head">
          <span class="tg-label tone-bear">損切り目安（撤退）</span>
          <span class="tg-pct num tone-bear">${tg.stop_pct}%</span>
        </div>
        <div class="tg-price num tone-bear">${fmtPrice(tg.stop_loss, cur)}</div>
        ${jpySub(tg.stop_loss)}
        <div class="tg-basis">${esc(tg.stop_basis)}</div>
      </div>
    `;

    const g = tg.gauge || {};
    const bandL = Math.min(g.buy_low_pos || 15, g.buy_high_pos || 30);
    const bandW = Math.max(4, (g.buy_high_pos || 30) - bandL);
    $("tradeGuideGauge").innerHTML = `
      <div class="tg-gauge-labels num">
        <span class="tone-bear">損切 ${fmtPrice(tg.stop_loss, cur)}</span>
        <span style="color:var(--text)">現在 ${fmtPrice(tg.price, cur)}</span>
        <span class="tone-bull">目標 ${fmtPrice(tg.take_profit_2, cur)}</span>
      </div>
      <div class="tg-track">
        <div class="tg-buy-band" style="left:${bandL}%;width:${bandW}%" title="買い目安ゾーン"></div>
        <div class="tg-marker" style="left:${g.tp1_pos || 72}%;background:var(--bull)" title="利確①"></div>
        <div class="tg-marker" style="left:${g.price_pos || 40}%;background:var(--text)" title="現在値"></div>
      </div>
      <div class="tg-gauge-labels" style="font-size:10px">
        <span>撤退ライン</span>
        <span style="color:var(--accent)">青帯 = 買い目安</span>
        <span>利確① ${fmtPrice(tg.take_profit_1, cur)}</span>
      </div>
    `;

    $("tradeGuideUnit").innerHTML =
      `${esc(tg.unit_label)}あたりの目安資金: <strong>${fmtYen(tg.buy_unit_jpy)}</strong>` +
      `（利確①時 <span class="tone-bull">+${fmtYen(tg.tp1_unit_profit_jpy)}</span> / 損切時 <span class="tone-bear">${fmtYen(tg.stop_unit_loss_jpy)}</span>）`;
  }

  // =========================================================================
  // TAB 2: Rankings & Collapsible Multi-Stock Comparison + Correlation Map
  // =========================================================================
  async function loadRankings(category, forceRefresh = false) {
    state.rankingCat = category;
    state.rankingLoaded = true;
    $("rankingCategories").querySelectorAll(".chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.cat === category);
    });
    const listEl = $("rankingList");
    listEl.innerHTML = `<div class="empty-state">ランキングを集計中...</div>`;

    try {
      const symsParam = category === "favorites" ? `&symbols=${encodeURIComponent(state.favorites.join(","))}` : "";
      const data = await apiFetch(`/api/rankings?category=${encodeURIComponent(category)}${symsParam}&refresh=${forceRefresh ? 1 : 0}`);
      const items = data.items || [];
      if (!items.length) {
        listEl.innerHTML =
          category === "favorites"
            ? `<div class="empty-state">お気に入り銘柄がまだありません。銘柄診断画面の「★」ボタンで登録できます。</div>`
            : `<div class="empty-state">該当する銘柄がありません。</div>`;
        return;
      }

      listEl.innerHTML = items
        .map((item) => {
          const up = (item.change_pct || 0) >= 0;
          const mCls = item.market === "JP" ? "badge-jp" : item.market === "CRYPTO" ? "badge-crypto" : "badge-us";
          const starred = state.favorites.includes(item.symbol);
          return `
            <div class="rank-card" data-rsym="${esc(item.symbol)}">
              <div class="rank-num ${item.rank <= 3 ? "top3" : ""} num">${item.rank}</div>
              <div class="rank-main">
                <div class="rank-head">
                  <span class="rank-name">${esc(item.name)}</span>
                  <span class="badge ${mCls} mono">${esc(item.symbol)}</span>
                  <span class="badge pill-${item.tone}">${esc(item.highlight_badge)}</span>
                </div>
                <div class="rank-reason">${esc(item.reason)}</div>
              </div>
              <div class="rank-right">
                <div class="rank-price num">${fmtPrice(item.price, item.currency)}</div>
                <div class="num ${up ? "tone-bull" : "tone-bear"}" style="font-size:11.5px;font-weight:700">${up ? "+" : ""}${(item.change_pct || 0).toFixed(2)}%</div>
                <div class="rank-actions">
                  <button type="button" class="btn btn-sm add-cmp-btn" data-csym="${esc(item.symbol)}" style="padding:3px 7px;font-size:11px">+比較</button>
                  <button type="button" class="btn btn-sm star-rank-btn" data-fsym="${esc(item.symbol)}" style="padding:3px 7px;font-size:11px;color:${starred ? "var(--warn)" : "var(--text-muted)"}">${starred ? "★" : "☆"}</button>
                </div>
              </div>
            </div>
          `;
        })
        .join("");

      listEl.querySelectorAll(".rank-card").forEach((card) => {
        card.addEventListener("click", (e) => {
          if (e.target.closest(".add-cmp-btn") || e.target.closest(".star-rank-btn")) return;
          switchTab("diagnose");
          loadStock(card.dataset.rsym);
        });
      });

      listEl.querySelectorAll(".add-cmp-btn").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          addCompareSymbol(btn.dataset.csym);
          $("compareAccordion").open = true;
          showToast(`${btn.dataset.csym} を比較リストに追加`);
        });
      });

      listEl.querySelectorAll(".star-rank-btn").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          toggleFavorite(btn.dataset.fsym);
          const isStar = state.favorites.includes(btn.dataset.fsym);
          btn.textContent = isStar ? "★" : "☆";
          btn.style.color = isStar ? "var(--warn)" : "var(--text-muted)";
        });
      });
    } catch (err) {
      listEl.innerHTML = `<div class="empty-state">読み込みエラー: ${esc(err.message)}</div>`;
    }
  }

  function renderCompareChips() {
    $("compareSelectedChips").innerHTML = state.compareSymbols
      .map(
        (sym, idx) => `
        <span class="chip" style="display:inline-flex;align-items:center;gap:6px">
          <i class="legend-dot" style="background:${window.AlphaCharts.PALETTE[idx % 6]};margin:0"></i>
          <span class="mono">${esc(sym)}</span>
          <button type="button" data-rm="${esc(sym)}" style="border:none;background:none;color:var(--text-muted);cursor:pointer;padding:0;font-weight:700">×</button>
        </span>
      `
      )
      .join("");
    $("compareSelectedChips").querySelectorAll("button[data-rm]").forEach((b) => {
      b.addEventListener("click", () => {
        state.compareSymbols = state.compareSymbols.filter((s) => s !== b.dataset.rm);
        renderCompareChips();
      });
    });
  }

  function addCompareSymbol(raw) {
    const clean = raw.trim().toUpperCase();
    if (!clean) return;
    if (state.compareSymbols.length >= 6) {
      showToast("比較は最大6銘柄までです");
      return;
    }
    if (!state.compareSymbols.includes(clean)) {
      state.compareSymbols.push(clean);
      renderCompareChips();
    }
  }

  async function runCompare() {
    if (state.compareSymbols.length < 2) {
      showToast("2銘柄以上選択してください");
      return;
    }
    const btn = $("runCompareBtn");
    btn.textContent = "計算中...";
    btn.disabled = true;
    try {
      const data = await apiFetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbols: state.compareSymbols,
          range: $("compareRangeSelect").value,
        }),
      });
      state.compareData = data;
      $("compareResultArea").style.display = "block";
      window.AlphaCharts.renderCompareChart($("compareCanvas"), data, $("compareLegend"));

      // Stats table
      $("compareTable").innerHTML =
        `<thead><tr><th>銘柄</th><th>株価</th><th>期間騰落</th><th>年率リスク</th><th>シャープ</th><th>PER</th><th>ROE</th><th>配当</th><th>スコア</th></tr></thead>` +
        `<tbody>` +
        (data.stats || [])
          .map((s) => {
            const rc = s.return_pct >= 0 ? "tone-bull" : "tone-bear";
            return `<tr>
              <td><strong>${esc(s.symbol)}</strong><div style="font-size:10.5px;color:var(--text-muted)">${esc(s.name)}</div></td>
              <td class="num">${fmtPrice(s.price, s.currency)}</td>
              <td class="num ${rc}" style="font-weight:700">${s.return_pct >= 0 ? "+" : ""}${s.return_pct.toFixed(1)}%</td>
              <td class="num">${s.ann_vol_pct.toFixed(1)}%</td>
              <td class="num">${s.sharpe.toFixed(2)}</td>
              <td class="num">${s.pe ? s.pe.toFixed(1) + "倍" : "—"}</td>
              <td class="num">${s.roe_pct != null ? s.roe_pct.toFixed(1) + "%" : "—"}</td>
              <td class="num">${s.dividend_yield_pct != null ? s.dividend_yield_pct.toFixed(2) + "%" : "—"}</td>
              <td class="num"><strong>${s.score ?? "—"}</strong></td>
            </tr>`;
          })
          .join("") +
        `</tbody>`;

      // Correlation heatmap
      const corr = data.correlation;
      const syms = corr.symbols || [];
      const header = `<thead><tr><th>相関</th>${syms.map((s) => `<th style="text-align:center">${esc(s)}</th>`).join("")}</tr></thead>`;
      const body =
        `<tbody>` +
        syms
          .map((rowSym, i) => {
            const cells = corr.matrix[i]
              .map((v, j) => {
                let bg = "transparent";
                if (i !== j) {
                  if (v >= 0.65) bg = "rgba(239, 68, 68, 0.25)";
                  else if (v >= 0.35) bg = "rgba(245, 158, 11, 0.20)";
                  else if (v >= 0) bg = "rgba(16, 185, 129, 0.16)";
                  else bg = "rgba(14, 165, 233, 0.24)";
                }
                return `<td class="corr-cell num" style="background:${bg}">${v.toFixed(2)}</td>`;
              })
              .join("");
            return `<tr><td class="mono"><strong>${esc(rowSym)}</strong></td>${cells}</tr>`;
          })
          .join("") +
        `</tbody>`;
      $("corrTable").innerHTML = header + body;
      $("corrComment").textContent = corr.comment || "";
    } catch (err) {
      showToast(`比較エラー: ${err.message}`);
    } finally {
      btn.textContent = "比較を実行";
      btn.disabled = false;
    }
  }

  function initDiscoverTab() {
    $("rankingCategories").querySelectorAll(".chip").forEach((ch) => {
      ch.addEventListener("click", () => loadRankings(ch.dataset.cat, false));
    });
    $("refreshRankingsBtn").addEventListener("click", () => loadRankings(state.rankingCat, true));

    renderCompareChips();
    $("comparePresets").querySelectorAll(".chip").forEach((ch) => {
      ch.addEventListener("click", () => {
        state.compareSymbols = ch.dataset.syms.split(",");
        renderCompareChips();
        runCompare();
      });
    });
    $("compareAddBtn").addEventListener("click", () => {
      addCompareSymbol($("compareAddInput").value);
      $("compareAddInput").value = "";
    });
    $("compareAddInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addCompareSymbol($("compareAddInput").value);
        $("compareAddInput").value = "";
      }
    });
    $("runCompareBtn").addEventListener("click", runCompare);
  }

  // =========================================================================
  // TAB 3: Simulation (ATR Sizing / Backtest / JPY Portfolio Optimization)
  // =========================================================================
  async function runAtrCalc() {
    const btn = $("runAtrBtn");
    btn.textContent = "計算中...";
    btn.disabled = true;
    try {
      const params = new URLSearchParams({
        symbol: $("atrSymbol").value.trim() || "7203.T",
        capital: $("atrCapital").value || "1000000",
        risk_pct: $("atrRiskPct").value || "2.0",
        atr_mult: $("atrMult").value || "2.0",
        rr_ratio: $("atrRR").value || "2.0",
        fractional: $("atrFractional").checked ? "true" : "false",
      });
      const manualStop = $("atrManualStop").value.trim();
      if (manualStop) params.set("stop_price", manualStop);

      const d = await apiFetch(`/api/position-size?${params.toString()}`);
      $("atrResultArea").style.display = "block";
      $("atrResultArea").dataset.ran = "1";

      const shareUnit = d.symbol.endsWith("-USD") ? " 単位" : " 株";
      $("atrKpiGrid").innerHTML = `
        <div class="kpi-box">
          <div class="kpi-lbl">推奨購入数量（${esc(d.name)}）</div>
          <div class="kpi-val num" style="color:var(--accent)">${d.recommended_shares.toLocaleString("ja-JP")}${shareUnit}</div>
          <div class="kpi-sub">現在値 ${fmtPrice(d.price, d.currency)} · ATR14=${fmtPrice(d.atr14, d.currency)} (${d.atr_pct}%)</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-lbl">必要資金（円換算）</div>
          <div class="kpi-val num">${fmtYen(d.position_value_jpy)}</div>
          <div class="kpi-sub">総資金の ${d.allocation_pct}%</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-lbl">損切りライン / 想定最大損失</div>
          <div class="kpi-val num tone-bear">${fmtPrice(d.stop_price, d.currency)}</div>
          <div class="kpi-sub">-${d.stop_pct}%（損失目安 ${fmtYen(d.actual_risk_jpy)}）</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-lbl">利確目標 / 想定利益</div>
          <div class="kpi-val num tone-bull">${fmtPrice(d.take_profit_price, d.currency)}</div>
          <div class="kpi-sub">+${d.take_profit_pct}%（利益目安 +${fmtYen(d.expected_gain_jpy)}）</div>
        </div>
      `;

      const rrTotal = d.stop_pct + d.take_profit_pct || 1;
      const riskW = (d.stop_pct / rrTotal) * 100;
      const rewardW = 100 - riskW;
      $("atrRRBar").innerHTML = `
        <div class="card-sub" style="font-weight:700">エントリー価格に対する損切り・利確バランス</div>
        <div class="rr-bar">
          <div style="width:${riskW}%;background:var(--bear)"></div>
          <div style="width:${rewardW}%;background:var(--bull)"></div>
        </div>
        <div class="rr-labels num">
          <span class="tone-bear">損切 ${fmtPrice(d.stop_price, d.currency)} (-${d.stop_pct}%)</span>
          <span>現在 ${fmtPrice(d.price, d.currency)}</span>
          <span class="tone-bull">利確 ${fmtPrice(d.take_profit_price, d.currency)} (+${d.take_profit_pct}%)</span>
        </div>
      `;
      $("atrNote").textContent = d.note || "";
    } catch (err) {
      showToast(`ATR計算エラー: ${err.message}`);
    } finally {
      btn.textContent = "適正株数を計算";
      btn.disabled = false;
    }
  }

  async function runBacktest() {
    const btn = $("runBacktestBtn");
    btn.textContent = "検証中...";
    btn.disabled = true;
    try {
      const strategy = $("btStrategy").value;
      const rsiLow = parseFloat($("btRsiLow").value || "35");
      const rsiHigh = parseFloat($("btRsiHigh").value || "70");
      const entryConds = [{ type: $("btEntry1").value, value: rsiLow }];
      if ($("btEntry2").value !== "none") entryConds.push({ type: $("btEntry2").value, value: rsiLow });
      const exitConds = [{ type: $("btExit1").value, value: rsiHigh }];

      const payload = {
        symbol: $("btSymbol").value.trim() || "7203.T",
        range: $("btRange").value,
        strategy,
        mode: $("btMode").value,
        initial_capital: parseFloat($("btCapital").value || "1000000"),
        commission_pct: parseFloat($("btFee").value || "0.1"),
        stop_loss_pct: parseFloat($("btStopLoss").value || "0"),
        take_profit_pct: parseFloat($("btTakeProfit").value || "0"),
        custom_rules:
          strategy === "custom"
            ? { logic: $("btCustomLogic").value, entry: entryConds, exit: exitConds }
            : null,
      };

      const d = await apiFetch("/api/backtest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.btData = d;
      $("btResultArea").style.display = "block";
      $("btResultArea").dataset.ran = "1";
      window.AlphaCharts.renderBacktestChart($("backtestCanvas"), d);

      const m = d.metrics;
      const rCls = m.total_return_pct >= 0 ? "tone-bull" : "tone-bear";
      const exCls = m.excess_return_pct >= 0 ? "tone-bull" : "tone-bear";
      $("btKpiGrid").innerHTML = `
        <div class="kpi-box"><div class="kpi-lbl">戦略トータルリターン</div><div class="kpi-val num ${rCls}">${m.total_return_pct >= 0 ? "+" : ""}${m.total_return_pct}%</div><div class="kpi-sub">最終資産 ${fmtYen(m.final_equity)}</div></div>
        <div class="kpi-box"><div class="kpi-lbl">バイ＆ホールド比</div><div class="kpi-val num ${exCls}">${m.excess_return_pct >= 0 ? "+" : ""}${m.excess_return_pct}%</div><div class="kpi-sub">B&amp;H: ${m.bh_return_pct >= 0 ? "+" : ""}${m.bh_return_pct}%</div></div>
        <div class="kpi-box"><div class="kpi-lbl">最大ドローダウン</div><div class="kpi-val num tone-bear">${m.max_drawdown_pct}%</div><div class="kpi-sub">年率CAGR ${m.cagr_pct >= 0 ? "+" : ""}${m.cagr_pct}%</div></div>
        <div class="kpi-box"><div class="kpi-lbl">勝率 / シャープ比</div><div class="kpi-val num">${m.win_rate_pct}%</div><div class="kpi-sub">Sharpe ${m.sharpe} · PF ${m.profit_factor} (${m.num_trades}回)</div></div>
      `;

      const trades = d.trades || [];
      $("btTradesTable").innerHTML = !trades.length
        ? `<tbody><tr><td style="text-align:center;color:var(--text-muted)">期間中の決済トレードはありませんでした</td></tr></tbody>`
        : `<thead><tr><th>区分</th><th>開始日</th><th>開始値</th><th>終了日</th><th>終了値</th><th>損益%</th><th>理由</th></tr></thead><tbody>` +
          trades
            .map(
              (t) => `<tr>
                <td>${esc(t.side)}</td>
                <td class="num">${esc(t.entry_date)}</td>
                <td class="num">${t.entry_price}</td>
                <td class="num">${esc(t.exit_date)}</td>
                <td class="num">${t.exit_price}</td>
                <td class="num ${t.pnl_pct >= 0 ? "tone-bull" : "tone-bear"}" style="font-weight:700">${t.pnl_pct >= 0 ? "+" : ""}${t.pnl_pct}%</td>
                <td>${esc(t.reason)}</td>
              </tr>`
            )
            .join("") +
          `</tbody>`;
    } catch (err) {
      showToast(`バックテストエラー: ${err.message}`);
    } finally {
      btn.textContent = "バックテストを実行";
      btn.disabled = false;
    }
  }

  // Portfolio Holdings Editor & Efficient Frontier
  function renderHoldingsEditor() {
    const wrap = $("holdingsEditor");
    wrap.innerHTML = state.holdings
      .map(
        (h, idx) => `
        <div class="holding-row" data-idx="${idx}">
          <input type="text" class="h-sym" value="${esc(h.symbol)}" placeholder="銘柄 (例: 7203, AAPL, VOO)" style="height:38px;border-radius:8px;border:1px solid var(--border-strong);background:var(--bg-subtle);color:var(--text);padding:0 10px;font-size:13.5px" />
          <input type="number" class="h-amt" value="${h.amount_jpy}" step="50000" min="1000" placeholder="評価額(円)" style="height:38px;border-radius:8px;border:1px solid var(--border-strong);background:var(--bg-subtle);color:var(--text);padding:0 10px;font-size:13.5px;text-align:right" />
          <button type="button" class="icon-btn h-del" style="width:36px;height:38px" title="削除">×</button>
        </div>
      `
      )
      .join("");

    wrap.querySelectorAll(".holding-row").forEach((row) => {
      const idx = Number(row.dataset.idx);
      row.querySelector(".h-sym").addEventListener("change", (e) => {
        state.holdings[idx].symbol = e.target.value.trim();
        saveJSON(LS_HOLDINGS, state.holdings);
      });
      row.querySelector(".h-amt").addEventListener("change", (e) => {
        state.holdings[idx].amount_jpy = Math.max(0, parseFloat(e.target.value) || 0);
        saveJSON(LS_HOLDINGS, state.holdings);
      });
      row.querySelector(".h-del").addEventListener("click", () => {
        if (state.holdings.length <= 2) {
          showToast("最適化には2銘柄以上が必要です");
          return;
        }
        state.holdings.splice(idx, 1);
        saveJSON(LS_HOLDINGS, state.holdings);
        renderHoldingsEditor();
      });
    });
  }

  function renderRebalanceTable() {
    const pf = state.pfData;
    if (!pf) return;
    const isMS = state.pfTarget === "max_sharpe";
    $("pfRebalTable").innerHTML =
      `<thead><tr><th>銘柄</th><th>売買目安（円）</th><th>比率 (現→最適)</th><th>現在評価額</th><th>年率リターン</th></tr></thead><tbody>` +
      (pf.assets || [])
        .map((a) => {
          const optPct = isMS ? a.max_sharpe_pct : a.min_vol_pct;
          const delta = isMS ? a.rebalance_max_sharpe_jpy : a.rebalance_min_vol_jpy;
          const dCls = delta > 5000 ? "pill-bull" : delta < -5000 ? "pill-bear" : "pill-neutral";
          const actionTxt = delta > 5000 ? `+${fmtYen(delta)} 買増` : delta < -5000 ? `${fmtYen(delta)} 売却` : "維持";
          return `<tr>
            <td><strong>${esc(a.symbol)}</strong><div style="font-size:10.5px;color:var(--text-muted)">${esc(a.name)}</div></td>
            <td class="num"><span class="badge ${dCls}" style="font-size:11.5px;padding:4px 8px">${actionTxt}</span></td>
            <td class="num">${a.current_pct.toFixed(1)}% → <strong style="color:var(--accent)">${optPct.toFixed(1)}%</strong></td>
            <td class="num">${fmtYen(a.amount_jpy)}</td>
            <td class="num ${a.ann_return_pct >= 0 ? "tone-bull" : "tone-bear"}">${a.ann_return_pct >= 0 ? "+" : ""}${a.ann_return_pct}%</td>
          </tr>`;
        })
        .join("") +
      `</tbody>`;
  }

  async function runPortfolioOptimize() {
    const valid = state.holdings.filter((h) => h.symbol.trim() && h.amount_jpy > 0);
    if (valid.length < 2) {
      showToast("有効な銘柄を2つ以上入力してください");
      return;
    }
    const btn = $("runPortfolioBtn");
    btn.textContent = "最適化中...";
    btn.disabled = true;
    try {
      const pf = await apiFetch("/api/portfolio/optimize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          holdings: valid,
          range: $("pfRangeSelect").value,
        }),
      });
      state.pfData = pf;
      $("pfResultArea").style.display = "block";

      $("pfKpiGrid").innerHTML = `
        <div class="kpi-box"><div class="kpi-lbl">総評価額（円換算）</div><div class="kpi-val num">${fmtYen(pf.total_jpy)}</div><div class="kpi-sub">USD/JPY = ${pf.usdjpy}円</div></div>
        <div class="kpi-box"><div class="kpi-lbl">現在の年率リターン / リスク</div><div class="kpi-val num">${pf.current.ret >= 0 ? "+" : ""}${pf.current.ret}%</div><div class="kpi-sub">リスク ${pf.current.vol}% · Sharpe ${pf.current.sharpe}</div></div>
        <div class="kpi-box"><div class="kpi-lbl">最大シャープ最適配分</div><div class="kpi-val num tone-bull">Sharpe ${pf.max_sharpe.sharpe}</div><div class="kpi-sub">期待 ${pf.max_sharpe.ret >= 0 ? "+" : ""}${pf.max_sharpe.ret}% / リスク ${pf.max_sharpe.vol}%</div></div>
        <div class="kpi-box"><div class="kpi-lbl">最小リスク配分</div><div class="kpi-val num" style="color:var(--accent)">リスク ${pf.min_vol.vol}%</div><div class="kpi-sub">期待 ${pf.min_vol.ret >= 0 ? "+" : ""}${pf.min_vol.ret}% / Sharpe ${pf.min_vol.sharpe}</div></div>
      `;

      // Currency bar
      const jpyPct = pf.breakdown_currency.JPY || 0;
      const usdPct = pf.breakdown_currency.USD || 0;
      $("pfCurrencyBar").innerHTML = `
        <div style="width:${jpyPct}%;background:var(--accent)"></div>
        <div style="width:${usdPct}%;background:var(--bull)"></div>
      `;
      $("pfCurrencyLegend").innerHTML =
        `<span><i class="legend-dot" style="background:var(--accent)"></i>円資産 (JPY): <strong>${jpyPct}%</strong></span>` +
        `<span><i class="legend-dot" style="background:var(--bull)"></i>ドル資産 (USD): <strong>${usdPct}%</strong></span>`;

      window.AlphaCharts.renderFrontierChart($("frontierCanvas"), pf);
      renderRebalanceTable();
    } catch (err) {
      showToast(`ポートフォリオ最適化エラー: ${err.message}`);
    } finally {
      btn.textContent = "最適配分を計算";
      btn.disabled = false;
    }
  }

  function initSimulateTab() {
    $("simSwitcher").querySelectorAll(".sim-tab-btn").forEach((b) => {
      b.addEventListener("click", () => switchSim(b.dataset.sim));
    });
    $("runAtrBtn").addEventListener("click", runAtrCalc);
    $("runBacktestBtn").addEventListener("click", runBacktest);

    renderHoldingsEditor();
    $("addHoldingBtn").addEventListener("click", () => {
      if (state.holdings.length >= 12) return showToast("最大12銘柄まで追加できます");
      state.holdings.push({ symbol: "BTC-USD", amount_jpy: 200000 });
      saveJSON(LS_HOLDINGS, state.holdings);
      renderHoldingsEditor();
    });
    $("runPortfolioBtn").addEventListener("click", runPortfolioOptimize);
    $("pfTargetToggle").querySelectorAll(".seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        $("pfTargetToggle").querySelectorAll(".seg-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.pfTarget = b.dataset.target;
        renderRebalanceTable();
      });
    });
  }

  // =========================================================================
  // Bootstrap
  // =========================================================================
  function initApp() {
    initTheme();
    initSearch();
    initMemoAndChartControls();
    initDiscoverTab();
    initSimulateTab();

    // Navigation click handlers
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    $("brandHome").addEventListener("click", () => switchTab("diagnose"));

    // Global Refresh Button
    $("refreshAllBtn").addEventListener("click", async () => {
      const btn = $("refreshAllBtn");
      btn.classList.add("spinning");
      try {
        await loadMarketBar(true);
        if (state.activeTab === "diagnose") await loadStock(state.symbol, true);
        else if (state.activeTab === "discover") await loadRankings(state.rankingCat, true);
        showToast("最新データに更新しました");
      } finally {
        btn.classList.remove("spinning");
      }
    });

    // Debounced resize chart redraw
    let rzTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(rzTimer);
      rzTimer = setTimeout(redrawVisibleCharts, 120);
    });

    // Initial concurrent data load
    loadMarketBar(false);
    loadStock("7203.T", false);
  }

  document.addEventListener("DOMContentLoaded", initApp);
})();
