/* AlphaPulse HiDPI Interactive Canvas Charts (Zero external CDN dependency) */
window.AlphaCharts = (function () {
  const PALETTE = ["#0EA5E9", "#10B981", "#F59E0B", "#EF4444", "#06B6D4", "#EC4899"];

  function cssVar(name, fallback) {
    const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return val || fallback;
  }

  function themeColors() {
    return {
      bg: cssVar("--bg-subtle", "#0f151d"),
      surface: cssVar("--surface", "#131a24"),
      border: cssVar("--border", "#223042"),
      text: cssVar("--text", "#edf2f7"),
      secondary: cssVar("--text-secondary", "#9fb0c4"),
      muted: cssVar("--text-muted", "#6b7f96"),
      accent: cssVar("--accent", "#0ea5e9"),
      bull: cssVar("--bull", "#10b981"),
      bear: cssVar("--bear", "#ef4444"),
      warn: cssVar("--warn", "#f59e0b"),
    };
  }

  function setupCanvas(canvas, cssHeight) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const parentW = canvas.parentElement ? canvas.parentElement.clientWidth : 340;
    const width = Math.max(260, parentW);
    canvas.style.width = width + "px";
    canvas.style.height = cssHeight + "px";
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(cssHeight * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height: cssHeight };
  }

  function fmtPrice(v, currency) {
    if (v == null || isNaN(v)) return "—";
    if (currency === "JPY") return "¥" + Math.round(v).toLocaleString("ja-JP");
    if (Math.abs(v) >= 1000) return "$" + v.toLocaleString("en-US", { maximumFractionDigits: 1 });
    return "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function fmtCompactMoney(v, currency) {
    if (v == null || isNaN(v)) return "—";
    const abs = Math.abs(v);
    const sign = v < 0 ? "-" : "";
    if (currency === "JPY") {
      if (abs >= 1e12) return `${sign}${(abs / 1e12).toFixed(1)}兆`;
      if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(0)}億`;
      return `${sign}${Math.round(abs).toLocaleString("ja-JP")}`;
    }
    if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(1)}T`;
    if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(1)}B`;
    if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(0)}M`;
    return `${sign}$${Math.round(abs).toLocaleString("en-US")}`;
  }

  // =========================================================================
  // 1. Main Candlestick + MA + Ichimoku + BB + Fib + Volume + RSI + MACD
  // =========================================================================
  function renderCandlestickChart(canvas, stockData, opts, hudEl) {
    const candles = stockData.candles || [];
    const tech = stockData.technicals || {};
    const currency = stockData.currency || "USD";
    const c = themeColors();

    const showRsi = !!opts.rsi;
    const showMacd = !!opts.macd;
    const mainH = 265;
    const rsiH = showRsi ? 78 : 0;
    const macdH = showMacd ? 86 : 0;
    const totalH = mainH + rsiH + macdH;

    const { ctx, width, height } = setupCanvas(canvas, totalH);
    const padL = 8;
    const padR = 62;
    const padT = 14;
    const padB = 22;
    const plotW = width - padL - padR;

    if (!candles.length) {
      ctx.fillStyle = c.muted;
      ctx.font = "13px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("チャートデータがありません", width / 2, height / 2);
      return;
    }

    const n = candles.length;
    const stepX = plotW / Math.max(n, 1);
    const xAt = (i) => padL + (i + 0.5) * stepX;

    // Determine Y range of main price area
    let pMin = Infinity;
    let pMax = -Infinity;
    for (let i = 0; i < n; i++) {
      if (candles[i].l < pMin) pMin = candles[i].l;
      if (candles[i].h > pMax) pMax = candles[i].h;
      if (opts.bb && tech.bollinger) {
        const u = tech.bollinger.upper[i];
        const l = tech.bollinger.lower[i];
        if (u != null && u > pMax) pMax = u;
        if (l != null && l < pMin) pMin = l;
      }
      if (opts.ichimoku && tech.ichimoku) {
        const sa = tech.ichimoku.senkou_a[i];
        const sb = tech.ichimoku.senkou_b[i];
        if (sa != null) { pMax = Math.max(pMax, sa); pMin = Math.min(pMin, sa); }
        if (sb != null) { pMax = Math.max(pMax, sb); pMin = Math.min(pMin, sb); }
      }
    }
    const tg = stockData.trade_guide;
    if (opts.tradeLines && tg) {
      if (tg.stop_loss != null) pMin = Math.min(pMin, tg.stop_loss);
      if (tg.take_profit_1 != null) pMax = Math.max(pMax, tg.take_profit_1);
    }
    const pPad = (pMax - pMin) * 0.06 || pMax * 0.02 || 1;
    pMin -= pPad;
    pMax += pPad;

    const priceTop = padT;
    const priceBot = mainH - padB;
    const priceH = priceBot - priceTop;
    const yPrice = (v) => priceTop + ((pMax - v) / (pMax - pMin)) * priceH;

    let maxVol = 0;
    for (let i = 0; i < n; i++) {
      if (candles[i].v > maxVol) maxVol = candles[i].v;
    }

    function drawAll(hoverIdx) {
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = c.bg;
      ctx.fillRect(0, 0, width, height);

      // Horizontal price grid + right labels
      ctx.strokeStyle = c.border;
      ctx.lineWidth = 1;
      ctx.font = "10.5px sans-serif";
      ctx.fillStyle = c.muted;
      ctx.textAlign = "left";
      const gridLines = 4;
      for (let g = 0; g <= gridLines; g++) {
        const val = pMax - ((pMax - pMin) * g) / gridLines;
        const y = Math.round(yPrice(val)) + 0.5;
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(width - padR, y);
        ctx.stroke();
        ctx.fillText(fmtPrice(val, currency), width - padR + 5, y + 3.5);
      }

      // Volume bars (subtle bottom 18% of price pane)
      if (maxVol > 0) {
        const volMaxH = priceH * 0.18;
        const bw = Math.max(1, Math.min(6, stepX * 0.65));
        for (let i = 0; i < n; i++) {
          const vh = (candles[i].v / maxVol) * volMaxH;
          const up = candles[i].c >= candles[i].o;
          ctx.fillStyle = up ? "rgba(16, 185, 129, 0.18)" : "rgba(239, 68, 68, 0.18)";
          ctx.fillRect(xAt(i) - bw / 2, priceBot - vh, bw, vh);
        }
      }

      // Overlay: Ichimoku Cloud
      if (opts.ichimoku && tech.ichimoku) {
        const { tenkan, kijun, senkou_a, senkou_b } = tech.ichimoku;
        for (let i = 1; i < n; i++) {
          if (senkou_a[i - 1] != null && senkou_b[i - 1] != null && senkou_a[i] != null && senkou_b[i] != null) {
            ctx.beginPath();
            ctx.moveTo(xAt(i - 1), yPrice(senkou_a[i - 1]));
            ctx.lineTo(xAt(i), yPrice(senkou_a[i]));
            ctx.lineTo(xAt(i), yPrice(senkou_b[i]));
            ctx.lineTo(xAt(i - 1), yPrice(senkou_b[i - 1]));
            ctx.closePath();
            ctx.fillStyle = senkou_a[i] >= senkou_b[i] ? "rgba(16, 185, 129, 0.14)" : "rgba(239, 68, 68, 0.14)";
            ctx.fill();
          }
        }
        drawSeriesLine(ctx, tenkan, xAt, yPrice, "#06b6d4", 1.2);
        drawSeriesLine(ctx, kijun, xAt, yPrice, "#f97316", 1.2);
      }

      // Overlay: Bollinger Bands
      if (opts.bb && tech.bollinger) {
        const { upper, lower } = tech.bollinger;
        ctx.beginPath();
        let started = false;
        for (let i = 0; i < n; i++) {
          if (upper[i] == null) continue;
          if (!started) { ctx.moveTo(xAt(i), yPrice(upper[i])); started = true; }
          else ctx.lineTo(xAt(i), yPrice(upper[i]));
        }
        for (let i = n - 1; i >= 0; i--) {
          if (lower[i] == null) continue;
          ctx.lineTo(xAt(i), yPrice(lower[i]));
        }
        ctx.closePath();
        ctx.fillStyle = "rgba(14, 165, 233, 0.08)";
        ctx.fill();
        drawSeriesLine(ctx, upper, xAt, yPrice, "rgba(14, 165, 233, 0.65)", 1.1, [3, 3]);
        drawSeriesLine(ctx, lower, xAt, yPrice, "rgba(14, 165, 233, 0.65)", 1.1, [3, 3]);
      }

      // Overlay: Fibonacci Retracement
      if (opts.fib && tech.fibonacci && tech.fibonacci.levels) {
        ctx.save();
        ctx.setLineDash([4, 4]);
        ctx.font = "9.5px sans-serif";
        tech.fibonacci.levels.forEach((lv) => {
          const y = yPrice(lv.price);
          if (y < priceTop - 4 || y > priceBot + 4) return;
          ctx.strokeStyle = lv.ratio === 0.5 || lv.ratio === 0.618 ? "rgba(245, 158, 11, 0.75)" : "rgba(148, 163, 184, 0.45)";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(width - padR, y);
          ctx.stroke();
          ctx.fillStyle = lv.ratio === 0.5 || lv.ratio === 0.618 ? c.warn : c.muted;
          ctx.textAlign = "left";
          ctx.fillText(`Fib ${lv.label}`, padL + 4, y - 3);
        });
        ctx.restore();
      }

      // Overlay: Buy / Stop-Loss / Take-Profit Reference Lines
      if (opts.tradeLines && tg) {
        ctx.save();
        // Buy zone shaded band
        const yBuyTop = Math.max(priceTop, Math.min(priceBot, yPrice(tg.buy_high)));
        const yBuyBot = Math.max(priceTop, Math.min(priceBot, yPrice(tg.buy_low)));
        if (yBuyBot > yBuyTop) {
          ctx.fillStyle = "rgba(14, 165, 233, 0.11)";
          ctx.fillRect(padL, yBuyTop, plotW, yBuyBot - yBuyTop);
        }
        const drawRefLine = (val, color, label) => {
          const y = yPrice(val);
          if (y < priceTop - 2 || y > priceBot + 2) return;
          ctx.setLineDash([5, 4]);
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(width - padR, y);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.font = "bold 9.5px sans-serif";
          const txt = `${label} ${fmtPrice(val, currency)}`;
          const tw = ctx.measureText(txt).width;
          ctx.fillStyle = c.surface;
          ctx.globalAlpha = 0.88;
          ctx.fillRect(padL + 3, y - 12, tw + 8, 13);
          ctx.globalAlpha = 1;
          ctx.fillStyle = color;
          ctx.textAlign = "left";
          ctx.fillText(txt, padL + 7, y - 2.5);
        };
        drawRefLine(tg.take_profit_1, c.bull, "利確①");
        drawRefLine(tg.buy_high, c.accent, "買目安");
        drawRefLine(tg.stop_loss, c.bear, "損切");
        ctx.restore();
      }

      // Candlesticks
      const candleW = Math.max(1.5, Math.min(8, stepX * 0.68));
      for (let i = 0; i < n; i++) {
        const bar = candles[i];
        const x = xAt(i);
        const up = bar.c >= bar.o;
        const col = up ? c.bull : c.bear;
        ctx.strokeStyle = col;
        ctx.fillStyle = col;
        ctx.lineWidth = 1;

        // Wick
        ctx.beginPath();
        ctx.moveTo(x, yPrice(bar.h));
        ctx.lineTo(x, yPrice(bar.l));
        ctx.stroke();

        // Body
        const yO = yPrice(bar.o);
        const yC = yPrice(bar.c);
        const top = Math.min(yO, yC);
        const bodyH = Math.max(1.2, Math.abs(yC - yO));
        ctx.fillRect(x - candleW / 2, top, candleW, bodyH);
      }

      // Moving Averages (Default clean view: SMA25 + SMA75)
      if (tech.sma25) drawSeriesLine(ctx, tech.sma25, xAt, yPrice, c.accent, 1.5);
      if (tech.sma75) drawSeriesLine(ctx, tech.sma75, xAt, yPrice, c.warn, 1.5);
      if (opts.sma200 && tech.sma200) drawSeriesLine(ctx, tech.sma200, xAt, yPrice, "#94a3b8", 1.3, [4, 3]);

      // Date axis ticks on main pane bottom
      ctx.fillStyle = c.muted;
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      const tickCount = Math.min(5, Math.max(2, Math.floor(plotW / 75)));
      for (let t = 0; t < tickCount; t++) {
        const idx = Math.min(n - 1, Math.round((t * (n - 1)) / Math.max(1, tickCount - 1)));
        const dStr = candles[idx].date.slice(2, 10); // YY-MM-DD
        ctx.fillText(dStr, Math.max(padL + 24, Math.min(width - padR - 24, xAt(idx))), mainH - 6);
      }

      let curY = mainH;

      // Sub-panel: RSI(14)
      if (showRsi && tech.rsi14) {
        const top = curY + 8;
        const bot = curY + rsiH - 8;
        const h = bot - top;
        const yRsi = (v) => top + ((100 - v) / 100) * h;

        ctx.strokeStyle = c.border;
        ctx.beginPath();
        ctx.moveTo(0, curY + 0.5);
        ctx.lineTo(width, curY + 0.5);
        ctx.stroke();

        // 30-70 band
        ctx.fillStyle = "rgba(14, 165, 233, 0.06)";
        ctx.fillRect(padL, yRsi(70), plotW, yRsi(30) - yRsi(70));

        ctx.save();
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = c.border;
        [70, 50, 30].forEach((lv) => {
          const y = yRsi(lv);
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(width - padR, y);
          ctx.stroke();
          ctx.fillStyle = c.muted;
          ctx.font = "9.5px sans-serif";
          ctx.textAlign = "left";
          ctx.fillText(String(lv), width - padR + 5, y + 3);
        });
        ctx.restore();

        drawSeriesLine(ctx, tech.rsi14, xAt, yRsi, c.accent, 1.4);
        ctx.fillStyle = c.secondary;
        ctx.font = "bold 10px sans-serif";
        ctx.textAlign = "left";
        ctx.fillText("RSI(14)", padL + 4, top + 9);
        curY += rsiH;
      }

      // Sub-panel: MACD(12,26,9)
      if (showMacd && tech.macd) {
        const top = curY + 10;
        const bot = curY + macdH - 8;
        const h = bot - top;

        ctx.strokeStyle = c.border;
        ctx.beginPath();
        ctx.moveTo(0, curY + 0.5);
        ctx.lineTo(width, curY + 0.5);
        ctx.stroke();

        const vals = [...tech.macd.macd, ...tech.macd.signal, ...tech.macd.hist].filter((v) => v != null);
        const mAbs = Math.max(0.001, ...vals.map((v) => Math.abs(v)));
        const yM = (v) => top + ((mAbs - v) / (2 * mAbs)) * h;
        const y0 = yM(0);

        ctx.strokeStyle = c.border;
        ctx.beginPath();
        ctx.moveTo(padL, y0);
        ctx.lineTo(width - padR, y0);
        ctx.stroke();

        const bw = Math.max(1, Math.min(5, stepX * 0.6));
        for (let i = 0; i < n; i++) {
          const hv = tech.macd.hist[i];
          if (hv == null) continue;
          const yv = yM(hv);
          ctx.fillStyle = hv >= 0 ? "rgba(16, 185, 129, 0.55)" : "rgba(239, 68, 68, 0.55)";
          ctx.fillRect(xAt(i) - bw / 2, Math.min(y0, yv), bw, Math.max(1, Math.abs(yv - y0)));
        }
        drawSeriesLine(ctx, tech.macd.macd, xAt, yM, c.accent, 1.3);
        drawSeriesLine(ctx, tech.macd.signal, xAt, yM, c.warn, 1.2);
        ctx.fillStyle = c.secondary;
        ctx.font = "bold 10px sans-serif";
        ctx.textAlign = "left";
        ctx.fillText("MACD(12,26,9)", padL + 4, top + 9);
      }

      // Crosshair on hover/touch
      if (hoverIdx != null && hoverIdx >= 0 && hoverIdx < n) {
        const bar = candles[hoverIdx];
        const x = xAt(hoverIdx);
        const y = yPrice(bar.c);
        ctx.save();
        ctx.strokeStyle = c.muted;
        ctx.setLineDash([3, 3]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x, priceTop);
        ctx.lineTo(x, height - 4);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(width - padR, y);
        ctx.stroke();
        ctx.restore();

        // Highlight dot
        ctx.fillStyle = c.accent;
        ctx.beginPath();
        ctx.arc(x, y, 3.5, 0, Math.PI * 2);
        ctx.fill();
      }

      updateHud(hoverIdx != null ? hoverIdx : n - 1);
    }

    function updateHud(idx) {
      if (!hudEl || !candles[idx]) return;
      const bar = candles[idx];
      const rsiV = tech.rsi14 ? tech.rsi14[idx] : null;
      const s25 = tech.sma25 ? tech.sma25[idx] : null;
      hudEl.innerHTML =
        `<span><strong>${bar.date}</strong></span>` +
        `<span>始<strong>${fmtPrice(bar.o, currency)}</strong></span>` +
        `<span>高<strong>${fmtPrice(bar.h, currency)}</strong></span>` +
        `<span>安<strong>${fmtPrice(bar.l, currency)}</strong></span>` +
        `<span>終<strong>${fmtPrice(bar.c, currency)}</strong></span>` +
        (s25 != null ? `<span style="color:${c.accent}">25MA<strong>${fmtPrice(s25, currency)}</strong></span>` : "") +
        (rsiV != null ? `<span>RSI<strong>${rsiV.toFixed(1)}</strong></span>` : "");
    }

    drawAll(null);

    function handlePointer(clientX) {
      const rect = canvas.getBoundingClientRect();
      const relX = clientX - rect.left - padL;
      const idx = Math.max(0, Math.min(n - 1, Math.floor(relX / stepX)));
      drawAll(idx);
    }

    canvas.onmousemove = (e) => handlePointer(e.clientX);
    canvas.onmouseleave = () => drawAll(null);
    canvas.ontouchmove = (e) => {
      if (e.touches && e.touches[0]) handlePointer(e.touches[0].clientX);
    };
    canvas.ontouchend = () => drawAll(null);
  }

  function drawSeriesLine(ctx, arr, xAt, yAt, color, lineWidth, dash) {
    if (!arr) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth || 1.4;
    if (dash) ctx.setLineDash(dash);
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < arr.length; i++) {
      const v = arr[i];
      if (v == null || isNaN(v)) {
        started = false;
        continue;
      }
      const x = xAt(i);
      const y = yAt(v);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  // =========================================================================
  // 2. Annual Revenue & Net Income Bar Chart
  // =========================================================================
  function renderFinancialsChart(canvas, financials, currency) {
    const c = themeColors();
    const { ctx, width, height } = setupCanvas(canvas, 185);
    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, width, height);

    if (!financials || !financials.length) {
      ctx.fillStyle = c.muted;
      ctx.font = "12.5px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("業績データはありません（ETF・暗号資産など）", width / 2, height / 2);
      return;
    }

    const padL = 12, padR = 12, padT = 26, padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(
      1,
      ...financials.map((f) => Math.max(Math.abs(f.revenue || 0), Math.abs(f.earnings || 0)))
    );

    const groupW = plotW / financials.length;
    const barW = Math.min(28, groupW * 0.28);

    // Baseline
    ctx.strokeStyle = c.border;
    ctx.beginPath();
    ctx.moveTo(padL, padT + plotH);
    ctx.lineTo(width - padR, padT + plotH);
    ctx.stroke();

    financials.forEach((f, idx) => {
      const cx = padL + (idx + 0.5) * groupW;
      const rev = Math.max(0, f.revenue || 0);
      const earn = Math.max(0, f.earnings || 0);
      const revH = (rev / maxVal) * (plotH - 12);
      const earnH = (earn / maxVal) * (plotH - 12);

      // Revenue bar
      ctx.fillStyle = c.accent;
      ctx.fillRect(cx - barW - 2, padT + plotH - revH, barW, revH);
      // Earnings bar
      ctx.fillStyle = (f.earnings || 0) >= 0 ? c.bull : c.bear;
      ctx.fillRect(cx + 2, padT + plotH - earnH, barW, earnH);

      // Value labels
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillStyle = c.secondary;
      ctx.fillText(fmtCompactMoney(f.revenue, currency), cx - barW / 2 - 2, padT + plotH - revH - 5);
      ctx.fillStyle = (f.earnings || 0) >= 0 ? c.bull : c.bear;
      ctx.fillText(fmtCompactMoney(f.earnings, currency), cx + barW / 2 + 2, padT + plotH - earnH - 5);

      // Year + margin
      ctx.fillStyle = c.text;
      ctx.font = "bold 11px sans-serif";
      ctx.fillText(f.year, cx, height - 8);
    });
  }

  // =========================================================================
  // 3. Multi-Stock Normalized Comparison Chart (Base = 100)
  // =========================================================================
  function renderCompareChart(canvas, data, legendEl) {
    const c = themeColors();
    const { ctx, width, height } = setupCanvas(canvas, 230);
    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, width, height);

    const series = data.series || [];
    const dates = data.dates || [];
    if (!series.length || !dates.length) return;

    let minV = 100, maxV = 100;
    series.forEach((s) => {
      s.values.forEach((v) => {
        if (v < minV) minV = v;
        if (v > maxV) maxV = v;
      });
    });
    const pad = (maxV - minV) * 0.08 || 5;
    minV -= pad;
    maxV += pad;

    const padL = 8, padR = 54, padT = 14, padB = 24;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const xAt = (i) => padL + (i / Math.max(1, dates.length - 1)) * plotW;
    const yAt = (v) => padT + ((maxV - v) / (maxV - minV)) * plotH;

    // Grid + 100 baseline
    ctx.font = "10px sans-serif";
    for (let g = 0; g <= 4; g++) {
      const val = maxV - ((maxV - minV) * g) / 4;
      const y = yAt(val);
      ctx.strokeStyle = c.border;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(width - padR, y);
      ctx.stroke();
      ctx.fillStyle = c.muted;
      ctx.textAlign = "left";
      ctx.fillText(val.toFixed(0), width - padR + 6, y + 3);
    }

    // 100 dashed baseline
    ctx.save();
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = c.muted;
    ctx.beginPath();
    ctx.moveTo(padL, yAt(100));
    ctx.lineTo(width - padR, yAt(100));
    ctx.stroke();
    ctx.restore();

    series.forEach((s, idx) => {
      const col = PALETTE[idx % PALETTE.length];
      drawSeriesLine(ctx, s.values, xAt, yAt, col, 2.0);
    });

    // Date ticks
    ctx.fillStyle = c.muted;
    ctx.textAlign = "center";
    const ticks = Math.min(5, dates.length);
    for (let t = 0; t < ticks; t++) {
      const i = Math.round((t * (dates.length - 1)) / Math.max(1, ticks - 1));
      ctx.fillText(dates[i].slice(2, 10), Math.max(padL + 24, Math.min(width - padR - 24, xAt(i))), height - 6);
    }

    if (legendEl) {
      legendEl.innerHTML = series
        .map((s, idx) => {
          const col = PALETTE[idx % PALETTE.length];
          const last = s.values[s.values.length - 1] - 100;
          return `<span><i class="legend-dot" style="background:${col}"></i>${s.symbol} (${last >= 0 ? "+" : ""}${last.toFixed(1)}%)</span>`;
        })
        .join("");
    }
  }

  // =========================================================================
  // 4. Backtest Equity Curve vs Buy & Hold
  // =========================================================================
  function renderBacktestChart(canvas, bt) {
    const c = themeColors();
    const { ctx, width, height } = setupCanvas(canvas, 235);
    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, width, height);

    const eq = bt.equity_curve || [];
    const bh = bt.bh_curve || [];
    const dates = bt.dates || [];
    if (!eq.length) return;

    const all = [...eq, ...bh];
    let minV = Math.min(...all);
    let maxV = Math.max(...all);
    const pad = (maxV - minV) * 0.08 || maxV * 0.05 || 1;
    minV -= pad;
    maxV += pad;

    const padL = 8, padR = 68, padT = 14, padB = 24;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const xAt = (i) => padL + (i / Math.max(1, eq.length - 1)) * plotW;
    const yAt = (v) => padT + ((maxV - v) / (maxV - minV)) * plotH;

    // Grid
    ctx.font = "10px sans-serif";
    for (let g = 0; g <= 4; g++) {
      const val = maxV - ((maxV - minV) * g) / 4;
      const y = yAt(val);
      ctx.strokeStyle = c.border;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(width - padR, y);
      ctx.stroke();
      ctx.fillStyle = c.muted;
      ctx.textAlign = "left";
      ctx.fillText("¥" + Math.round(val / 10000).toLocaleString("ja-JP") + "万", width - padR + 5, y + 3);
    }

    // Fill area under strategy equity
    ctx.beginPath();
    ctx.moveTo(xAt(0), yAt(eq[0]));
    for (let i = 1; i < eq.length; i++) ctx.lineTo(xAt(i), yAt(eq[i]));
    ctx.lineTo(xAt(eq.length - 1), padT + plotH);
    ctx.lineTo(xAt(0), padT + plotH);
    ctx.closePath();
    ctx.fillStyle = "rgba(14, 165, 233, 0.10)";
    ctx.fill();

    // Buy & Hold dashed
    drawSeriesLine(ctx, bh, xAt, yAt, c.muted, 1.5, [4, 4]);
    // Strategy solid
    drawSeriesLine(ctx, eq, xAt, yAt, c.accent, 2.2);

    // Trade markers
    (bt.markers || []).forEach((m) => {
      if (m.i < 0 || m.i >= eq.length) return;
      const x = xAt(m.i);
      const y = yAt(eq[m.i]);
      const isBuy = m.type === "buy" || m.type === "cover";
      ctx.fillStyle = isBuy ? c.bull : c.bear;
      ctx.beginPath();
      ctx.arc(x, y, 3.2, 0, Math.PI * 2);
      ctx.fill();
    });

    // Dates
    ctx.fillStyle = c.muted;
    ctx.textAlign = "center";
    const ticks = Math.min(5, dates.length);
    for (let t = 0; t < ticks; t++) {
      const i = Math.round((t * (dates.length - 1)) / Math.max(1, ticks - 1));
      ctx.fillText(dates[i].slice(2, 10), Math.max(padL + 24, Math.min(width - padR - 24, xAt(i))), height - 6);
    }
  }

  // =========================================================================
  // 5. Markowitz Efficient Frontier Scatter & Optimal Points
  // =========================================================================
  function renderFrontierChart(canvas, pf) {
    const c = themeColors();
    const { ctx, width, height } = setupCanvas(canvas, 240);
    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, width, height);

    const cloud = pf.cloud || [];
    const frontier = pf.frontier || [];
    const specials = [pf.current, pf.max_sharpe, pf.min_vol].filter(Boolean);
    const pts = [...cloud, ...specials];
    if (!pts.length) return;

    let minX = Math.min(...pts.map((p) => p.vol));
    let maxX = Math.max(...pts.map((p) => p.vol));
    let minY = Math.min(...pts.map((p) => p.ret));
    let maxY = Math.max(...pts.map((p) => p.ret));
    const padX = (maxX - minX) * 0.12 || 2;
    const padY = (maxY - minY) * 0.14 || 2;
    minX = Math.max(0, minX - padX);
    maxX += padX;
    minY -= padY;
    maxY += padY;

    const padL = 44, padR = 16, padT = 18, padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const xAt = (v) => padL + ((v - minX) / (maxX - minX)) * plotW;
    const yAt = (v) => padT + ((maxY - v) / (maxY - minY)) * plotH;

    // Grid
    ctx.font = "10px sans-serif";
    for (let g = 0; g <= 4; g++) {
      const vy = maxY - ((maxY - minY) * g) / 4;
      const y = yAt(vy);
      ctx.strokeStyle = c.border;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(width - padR, y);
      ctx.stroke();
      ctx.fillStyle = c.muted;
      ctx.textAlign = "right";
      ctx.fillText(vy.toFixed(0) + "%", padL - 6, y + 3);
    }
    for (let g = 0; g <= 4; g++) {
      const vx = minX + ((maxX - minX) * g) / 4;
      const x = xAt(vx);
      ctx.fillStyle = c.muted;
      ctx.textAlign = "center";
      ctx.fillText(vx.toFixed(0) + "%", x, height - 12);
    }

    // Axis titles
    ctx.fillStyle = c.secondary;
    ctx.font = "10px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("年率リスク (ボラティリティ%)", padL + plotW / 2, height - 1);

    // Scatter cloud colored by Sharpe ratio
    const shVals = cloud.map((p) => p.sharpe);
    const shMin = Math.min(...shVals, 0);
    const shMax = Math.max(...shVals, 1);
    cloud.forEach((p) => {
      const ratio = (p.sharpe - shMin) / Math.max(0.01, shMax - shMin);
      ctx.fillStyle = ratio > 0.72
        ? "rgba(16, 185, 129, 0.45)"
        : ratio > 0.4
          ? "rgba(14, 165, 233, 0.36)"
          : "rgba(100, 116, 139, 0.28)";
      ctx.beginPath();
      ctx.arc(xAt(p.vol), yAt(p.ret), 2.5, 0, Math.PI * 2);
      ctx.fill();
    });

    // Efficient frontier envelope line
    if (frontier.length >= 2) {
      ctx.strokeStyle = c.bull;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      frontier.forEach((p, idx) => {
        if (idx === 0) ctx.moveTo(xAt(p.vol), yAt(p.ret));
        else ctx.lineTo(xAt(p.vol), yAt(p.ret));
      });
      ctx.stroke();
    }

    // Highlight key points with readable pill labels
    function drawMarker(pt, color, label, dx, dy) {
      if (!pt) return;
      const x = xAt(pt.vol);
      const y = yAt(pt.ret);
      ctx.fillStyle = color;
      ctx.strokeStyle = c.surface;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(x, y, 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.font = "bold 10px sans-serif";
      const tw = ctx.measureText(label).width;
      const lx = Math.max(padL + 2, Math.min(width - padR - tw - 8, x + dx));
      const ly = Math.max(padT + 10, Math.min(height - padB - 6, y + dy));
      ctx.fillStyle = c.surface;
      ctx.globalAlpha = 0.86;
      ctx.fillRect(lx - 3, ly - 10, tw + 6, 13);
      ctx.globalAlpha = 1;
      ctx.fillStyle = c.text;
      ctx.textAlign = "left";
      ctx.fillText(label, lx, ly);
    }

    drawMarker(pf.min_vol, c.accent, "最小リスク", -4, 18);
    drawMarker(pf.max_sharpe, c.bull, "最大シャープ", 8, -7);
    drawMarker(pf.current, c.warn, "現在PF", 9, 4);
  }

  return {
    PALETTE,
    fmtPrice,
    fmtCompactMoney,
    renderCandlestickChart,
    renderFinancialsChart,
    renderCompareChart,
    renderBacktestChart,
    renderFrontierChart,
  };
})();
