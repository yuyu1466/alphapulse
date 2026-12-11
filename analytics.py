"""Quantitative analytics engine for AlphaPulse (pure Python, zero numpy/pandas
required for fast, lightweight Vercel serverless deployment).
"""
from __future__ import annotations

import math
import random
from typing import Any


# ----------------------------------------------------------------------
# Technical Indicators
# ----------------------------------------------------------------------
def sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = round(window_sum / period, 4)
    for i in range(period, len(values)):
        window_sum += values[i] - values[i - period]
        out[i] = round(window_sum / period, 4)
    return out


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2.0 / (period + 1.0)
    prev = sum(values[:period]) / period
    out[period - 1] = round(prev, 4)
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = round(prev, 4)
    return out


def compute_rsi(closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 100.0 if avg_loss == 0 else round(100.0 - (100.0 / (1.0 + avg_gain / avg_loss)), 2)

    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            out[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            out[i] = round(100.0 - (100.0 / (1.0 + rs)), 2)
    return out


def compute_macd(closes: list[float]) -> dict[str, list[float | None]]:
    n = len(closes)
    ema12 = ema(closes, 12)
    ema26 = ema(closes, 26)
    macd_line: list[float | None] = [None] * n
    valid_macd: list[float] = []
    valid_indices: list[int] = []
    for i in range(n):
        if ema12[i] is not None and ema26[i] is not None:
            val = round(ema12[i] - ema26[i], 4)
            macd_line[i] = val
            valid_macd.append(val)
            valid_indices.append(i)

    signal_line: list[float | None] = [None] * n
    hist_line: list[float | None] = [None] * n
    if len(valid_macd) >= 9:
        sig_vals = ema(valid_macd, 9)
        for idx_pos, orig_i in enumerate(valid_indices):
            s = sig_vals[idx_pos]
            if s is not None and macd_line[orig_i] is not None:
                signal_line[orig_i] = round(s, 4)
                hist_line[orig_i] = round(macd_line[orig_i] - s, 4)

    return {"macd": macd_line, "signal": signal_line, "hist": hist_line}


def compute_bollinger(closes: list[float], period: int = 20, mult: float = 2.0) -> dict[str, list[float | None]]:
    n = len(closes)
    mid = sma(closes, period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        if m is None:
            continue
        window = closes[i - period + 1 : i + 1]
        var = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(var)
        upper[i] = round(m + mult * sd, 4)
        lower[i] = round(m - mult * sd, 4)
    return {"upper": upper, "mid": mid, "lower": lower}


def compute_ichimoku(highs: list[float], lows: list[float]) -> dict[str, list[float | None]]:
    n = len(highs)
    tenkan: list[float | None] = [None] * n
    kijun: list[float | None] = [None] * n
    senkou_a: list[float | None] = [None] * n
    senkou_b: list[float | None] = [None] * n

    for i in range(n):
        if i >= 8:
            tenkan[i] = round((max(highs[i - 8 : i + 1]) + min(lows[i - 8 : i + 1])) / 2.0, 4)
        if i >= 25:
            kijun[i] = round((max(highs[i - 25 : i + 1]) + min(lows[i - 25 : i + 1])) / 2.0, 4)

    # Shift Senkou Span A & B forward by 26 bars (aligned to visible candle indices)
    for i in range(n):
        src = i - 26
        if src >= 0:
            if tenkan[src] is not None and kijun[src] is not None:
                senkou_a[i] = round((tenkan[src] + kijun[src]) / 2.0, 4)
            if src >= 51:
                senkou_b[i] = round((max(highs[src - 51 : src + 1]) + min(lows[src - 51 : src + 1])) / 2.0, 4)

    return {
        "tenkan": tenkan,
        "kijun": kijun,
        "senkou_a": senkou_a,
        "senkou_b": senkou_b,
    }


def compute_atr(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < 2:
        return out
    trs: list[float] = [highs[0] - lows[0]]
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    if n <= period:
        out[-1] = round(sum(trs) / len(trs), 4)
        return out
    atr_val = sum(trs[1 : period + 1]) / period
    out[period] = round(atr_val, 4)
    for i in range(period + 1, n):
        atr_val = (atr_val * (period - 1) + trs[i]) / period
        out[i] = round(atr_val, 4)
    return out


def compute_fibonacci(candles: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not candles:
        return None
    hi = max(c["h"] for c in candles)
    lo = min(c["l"] for c in candles)
    diff = hi - lo
    if diff <= 0:
        return None
    ratios = [0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
    levels = [
        {"ratio": r, "label": f"{r * 100:.1f}%", "price": round(hi - diff * r, 4)}
        for r in ratios
    ]
    return {"high": round(hi, 4), "low": round(lo, 4), "levels": levels}


def compute_technicals(candles: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [c["c"] for c in candles]
    highs = [c["h"] for c in candles]
    lows = [c["l"] for c in candles]

    sma25 = sma(closes, 25)
    sma75 = sma(closes, 75)
    sma200 = sma(closes, 200)
    rsi14 = compute_rsi(closes, 14)
    macd = compute_macd(closes)
    bb = compute_bollinger(closes, 20, 2.0)
    ichimoku = compute_ichimoku(highs, lows)
    atr14 = compute_atr(highs, lows, closes, 14)
    fib = compute_fibonacci(candles)

    last_close = closes[-1] if closes else None
    last_sma25 = next((x for x in reversed(sma25) if x is not None), None)
    last_sma75 = next((x for x in reversed(sma75) if x is not None), None)
    last_sma200 = next((x for x in reversed(sma200) if x is not None), None)
    last_rsi = next((x for x in reversed(rsi14) if x is not None), None)
    last_macd = next((x for x in reversed(macd["macd"]) if x is not None), None)
    last_sig = next((x for x in reversed(macd["signal"]) if x is not None), None)
    last_hist = next((x for x in reversed(macd["hist"]) if x is not None), None)
    last_atr = next((x for x in reversed(atr14) if x is not None), None)
    last_sa = ichimoku["senkou_a"][-1] if ichimoku["senkou_a"] else None
    last_sb = ichimoku["senkou_b"][-1] if ichimoku["senkou_b"] else None

    signals: list[dict[str, str]] = []
    if last_close is not None and last_sma25 is not None and last_sma75 is not None:
        if last_close > last_sma25 > last_sma75:
            signals.append({"label": "上昇トレンド", "tone": "bull"})
        elif last_close < last_sma25 < last_sma75:
            signals.append({"label": "下降トレンド", "tone": "bear"})
        else:
            signals.append({"label": "レンジ推移", "tone": "neutral"})

    if last_rsi is not None:
        if last_rsi <= 32:
            signals.append({"label": f"RSI {last_rsi:.0f} 売られすぎ", "tone": "bull"})
        elif last_rsi >= 70:
            signals.append({"label": f"RSI {last_rsi:.0f} 買われすぎ", "tone": "bear"})
        else:
            signals.append({"label": f"RSI {last_rsi:.0f} 中立", "tone": "neutral"})

    if last_macd is not None and last_sig is not None:
        if last_macd > last_sig:
            signals.append({"label": "MACD 強気", "tone": "bull"})
        else:
            signals.append({"label": "MACD 弱気", "tone": "bear"})

    if last_close is not None and last_sa is not None and last_sb is not None:
        top_cloud = max(last_sa, last_sb)
        bot_cloud = min(last_sa, last_sb)
        if last_close > top_cloud:
            signals.append({"label": "一目 雲の上", "tone": "bull"})
        elif last_close < bot_cloud:
            signals.append({"label": "一目 雲の下", "tone": "bear"})
        else:
            signals.append({"label": "一目 雲の中", "tone": "neutral"})

    atr_pct = round((last_atr / last_close) * 100.0, 2) if (last_atr and last_close) else None

    return {
        "sma25": sma25,
        "sma75": sma75,
        "sma200": sma200,
        "rsi14": rsi14,
        "macd": macd,
        "bollinger": bb,
        "ichimoku": ichimoku,
        "atr14": atr14,
        "fibonacci": fib,
        "latest": {
            "close": last_close,
            "sma25": last_sma25,
            "sma75": last_sma75,
            "sma200": last_sma200,
            "rsi14": last_rsi,
            "macd": last_macd,
            "macd_signal": last_sig,
            "macd_hist": last_hist,
            "atr14": last_atr,
            "atr_pct": atr_pct,
        },
        "signals": signals,
    }


# ----------------------------------------------------------------------
# 3-Second Verdict & 4 Basic Checks
# ----------------------------------------------------------------------
def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def evaluate_stock(
    chart: dict[str, Any],
    summary: dict[str, Any],
    technicals: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, Any]:
    quote_type = (summary.get("quote_type") or meta.get("asset_type") or "EQUITY").upper()
    is_equity = quote_type == "EQUITY"
    price = chart.get("price") or technicals["latest"].get("close")
    latest = technicals["latest"]

    # --- Trend & Momentum Score (applies to ALL assets) ---
    trend_score = 50.0
    trend_notes: list[str] = []
    if price and latest.get("sma25"):
        if price > latest["sma25"]:
            trend_score += 10
        else:
            trend_score -= 10
    if latest.get("sma25") and latest.get("sma75"):
        if latest["sma25"] > latest["sma75"]:
            trend_score += 12
            trend_notes.append("中期上昇トレンド")
        else:
            trend_score -= 12
            trend_notes.append("中期調整トレンド")
    if price and latest.get("sma200"):
        if price > latest["sma200"]:
            trend_score += 8
        else:
            trend_score -= 8
    rsi = latest.get("rsi14")
    if rsi is not None:
        if 42 <= rsi <= 65:
            trend_score += 8
        elif rsi < 32:
            trend_score += 6  # rebound opportunity
            trend_notes.append(f"RSI {rsi:.0f}で売られすぎ圏")
        elif rsi > 75:
            trend_score -= 10
            trend_notes.append(f"RSI {rsi:.0f}で短期過熱感")
    if latest.get("macd") is not None and latest.get("macd_signal") is not None:
        if latest["macd"] > latest["macd_signal"]:
            trend_score += 7
        else:
            trend_score -= 7
    trend_score = _clamp(round(trend_score))

    # --- Check 1: 割安さ (Valuation) ---
    pe = summary.get("forward_pe") or summary.get("trailing_pe")
    trailing_pe = summary.get("trailing_pe")
    forward_pe = summary.get("forward_pe")
    pbr = summary.get("price_to_book")
    peg = summary.get("peg_ratio")

    if not is_equity or (pe is None and pbr is None):
        val_check = {
            "key": "valuation",
            "title": "割安さ",
            "status": "na",
            "status_label": "対象外",
            "score": None,
            "summary": "ETF・暗号資産・指数のためPER/PBR判定は対象外です。",
            "metrics": [
                {"label": "PER", "value": "—"},
                {"label": "PBR", "value": "—"},
            ],
        }
    else:
        v_score = 55.0
        parts = []
        if pe is not None and pe > 0:
            if pe < 12:
                v_score += 24
                parts.append(f"PER {pe:.1f}倍は割安水準")
            elif pe < 18:
                v_score += 12
                parts.append(f"PER {pe:.1f}倍は適正〜やや割安")
            elif pe < 28:
                v_score += 0
                parts.append(f"PER {pe:.1f}倍は標準水準")
            elif pe < 45:
                v_score -= 12
                parts.append(f"PER {pe:.1f}倍は成長期待織込み")
            else:
                v_score -= 22
                parts.append(f"PER {pe:.1f}倍はやや割高")
        elif pe is not None and pe <= 0:
            v_score -= 20
            parts.append("赤字のためPER算出不可")

        if pbr is not None and pbr > 0:
            if pbr < 1.0:
                v_score += 16
                parts.append(f"PBR {pbr:.2f}倍の解散価値割れ")
            elif pbr < 2.0:
                v_score += 6
            elif pbr > 6.0:
                v_score -= 8

        v_score = _clamp(round(v_score))
        status = "good" if v_score >= 68 else ("ok" if v_score >= 45 else "warn")
        val_check = {
            "key": "valuation",
            "title": "割安さ",
            "status": status,
            "status_label": {"good": "◎ 割安", "ok": "○ 標準", "warn": "△ 割高注意"}[status],
            "score": v_score,
            "summary": "。".join(parts[:2]) + "。" if parts else "指標データ収集中です。",
            "metrics": [
                {"label": "実績PER", "value": f"{trailing_pe:.1f}倍" if trailing_pe else "—"},
                {"label": "予想PER", "value": f"{forward_pe:.1f}倍" if forward_pe else "—"},
                {"label": "PBR", "value": f"{pbr:.2f}倍" if pbr else "—"},
                {"label": "PEG", "value": f"{peg:.2f}" if peg else "—"},
            ],
        }

    # --- Check 2: 稼ぐ力 (Profitability) ---
    roe = summary.get("roe_pct")
    opm = summary.get("operating_margin_pct")
    pm = summary.get("profit_margin_pct")
    rev_g = summary.get("revenue_growth_pct")

    if not is_equity or (roe is None and opm is None and rev_g is None):
        prof_check = {
            "key": "profitability",
            "title": "稼ぐ力",
            "status": "na",
            "status_label": "対象外",
            "score": None,
            "summary": "企業財務指標がない資産クラスのため対象外です。",
            "metrics": [
                {"label": "ROE", "value": "—"},
                {"label": "営業利益率", "value": "—"},
            ],
        }
    else:
        p_score = 50.0
        parts = []
        if roe is not None:
            if roe >= 18:
                p_score += 22
                parts.append(f"ROE {roe:.1f}%と資本効率が非常に高い")
            elif roe >= 10:
                p_score += 11
                parts.append(f"ROE {roe:.1f}%と堅調な収益力")
            elif roe >= 5:
                p_score += 0
                parts.append(f"ROE {roe:.1f}%は平均的")
            else:
                p_score -= 16
                parts.append(f"ROE {roe:.1f}%は低水準")
        if opm is not None:
            if opm >= 20:
                p_score += 16
            elif opm >= 10:
                p_score += 8
            elif opm < 3:
                p_score -= 12
        if rev_g is not None:
            if rev_g >= 15:
                p_score += 12
                parts.append(f"売上成長 +{rev_g:.1f}%")
            elif rev_g >= 5:
                p_score += 5
            elif rev_g < -5:
                p_score -= 12
                parts.append(f"売上 {rev_g:.1f}%と減収")
        p_score = _clamp(round(p_score))
        status = "good" if p_score >= 68 else ("ok" if p_score >= 45 else "warn")
        prof_check = {
            "key": "profitability",
            "title": "稼ぐ力",
            "status": status,
            "status_label": {"good": "◎ 優秀", "ok": "○ 堅調", "warn": "△ 要注意"}[status],
            "score": p_score,
            "summary": "。".join(parts[:2]) + "。" if parts else "収益データは堅調です。",
            "metrics": [
                {"label": "ROE", "value": f"{roe:.1f}%" if roe is not None else "—"},
                {"label": "営業利益率", "value": f"{opm:.1f}%" if opm is not None else "—"},
                {"label": "純利益率", "value": f"{pm:.1f}%" if pm is not None else "—"},
                {"label": "売上成長", "value": f"{rev_g:+.1f}%" if rev_g is not None else "—"},
            ],
        }

    # --- Check 3: 配当・目標株価 (Dividend & Target Price) ---
    div_y = summary.get("dividend_yield_pct")
    payout = summary.get("payout_ratio_pct")
    target = summary.get("target_mean_price")
    upside = ((target - price) / price * 100.0) if (target and price and price > 0) else None
    rec_key = summary.get("recommendation_key") or ""
    analysts = summary.get("analyst_counts")

    if div_y is None and target is None:
        div_check = {
            "key": "dividend_target",
            "title": "配当・目標株価",
            "status": "na",
            "status_label": "データなし",
            "score": None,
            "summary": "配当やアナリスト目標株価の公表データがありません。",
            "metrics": [
                {"label": "配当利回り", "value": "—"},
                {"label": "目標株価乖離", "value": "—"},
            ],
        }
    else:
        d_score = 50.0
        parts = []
        if div_y is not None:
            if div_y >= 3.5:
                d_score += 18
                parts.append(f"配当利回り {div_y:.2f}%の高配当")
            elif div_y >= 2.0:
                d_score += 8
                parts.append(f"配当利回り {div_y:.2f}%")
            elif div_y > 0:
                d_score += 2
        if upside is not None:
            if upside >= 15:
                d_score += 22
                parts.append(f"目標株価まで +{upside:.1f}%の上値余地")
            elif upside >= 5:
                d_score += 10
                parts.append(f"目標株価まで +{upside:.1f}%")
            elif upside >= -5:
                d_score += 0
                parts.append(f"目標株価付近 ({upside:+.1f}%)")
            else:
                d_score -= 16
                parts.append(f"目標株価を {abs(upside):.1f}%上回る水準")
        d_score = _clamp(round(d_score))
        status = "good" if d_score >= 66 else ("ok" if d_score >= 45 else "warn")
        curr_sym = "¥" if chart.get("currency") == "JPY" else "$"
        target_str = f"{curr_sym}{target:,.0f}" if (target and curr_sym == "¥") else (f"{curr_sym}{target:,.2f}" if target else "—")
        div_check = {
            "key": "dividend_target",
            "title": "配当・目標株価",
            "status": status,
            "status_label": {"good": "◎ 魅力的", "ok": "○ 標準", "warn": "△ 余地小"}[status],
            "score": d_score,
            "summary": "。".join(parts[:2]) + "。" if parts else "配当・アナリスト予想を確認できます。",
            "metrics": [
                {"label": "配当利回り", "value": f"{div_y:.2f}%" if div_y is not None else "0.00%"},
                {"label": "配当性向", "value": f"{payout:.1f}%" if payout is not None else "—"},
                {"label": "平均目標株価", "value": target_str},
                {"label": "目標乖離率", "value": f"{upside:+.1f}%" if upside is not None else "—"},
            ],
            "recommendation_key": rec_key,
            "analyst_counts": analysts,
        }

    # --- Check 4: 決算 (Earnings Surprise & Schedule) ---
    surprises = summary.get("quarterly_surprises") or []
    next_ed = summary.get("next_earnings_date")
    earn_g = summary.get("earnings_growth_pct")

    if not is_equity or (not surprises and not next_ed and earn_g is None):
        earn_check = {
            "key": "earnings",
            "title": "決算",
            "status": "na",
            "status_label": "対象外",
            "score": None,
            "summary": "四半期EPS決算の発表対象外です。",
            "metrics": [
                {"label": "次回決算日", "value": "—"},
                {"label": "予想超え率", "value": "—"},
            ],
        }
    else:
        e_score = 50.0
        valid_beats = [q for q in surprises if q.get("beat") is not None]
        beat_count = sum(1 for q in valid_beats if q["beat"])
        total_q = len(valid_beats)
        last_surp = surprises[-1].get("surprise_pct") if surprises else None
        parts = []
        if total_q > 0:
            ratio = beat_count / total_q
            if ratio >= 0.75:
                e_score += 24
                parts.append(f"直近{total_q}四半期で{beat_count}回予想上振れ")
            elif ratio >= 0.5:
                e_score += 8
                parts.append(f"直近{total_q}四半期で{beat_count}回予想上振れ")
            else:
                e_score -= 18
                parts.append(f"直近{total_q}四半期で予想下振れが目立つ")
        if last_surp is not None:
            if last_surp >= 5:
                e_score += 10
            elif last_surp < -5:
                e_score -= 10
        if earn_g is not None:
            if earn_g >= 15:
                e_score += 10
                parts.append(f"利益成長 +{earn_g:.1f}%")
            elif earn_g < -15:
                e_score -= 10
        e_score = _clamp(round(e_score))
        status = "good" if e_score >= 66 else ("ok" if e_score >= 45 else "warn")
        earn_check = {
            "key": "earnings",
            "title": "決算",
            "status": status,
            "status_label": {"good": "◎ 好決算", "ok": "○ 順調", "warn": "△ 減速気味"}[status],
            "score": e_score,
            "summary": "。".join(parts[:2]) + "。" if parts else "次回決算スケジュールを確認しましょう。",
            "metrics": [
                {"label": "次回決算予定", "value": next_ed or "未定"},
                {"label": "直近Beat率", "value": f"{beat_count}/{total_q}回" if total_q else "—"},
                {"label": "直近サプライズ", "value": f"{last_surp:+.1f}%" if last_surp is not None else "—"},
                {"label": "利益成長", "value": f"{earn_g:+.1f}%" if earn_g is not None else "—"},
            ],
        }

    checks = [val_check, prof_check, div_check, earn_check]

    # --- Composite AlphaPulse Score (0-100) ---
    weighted_sum = trend_score * 0.30
    weight_total = 0.30
    weights = {
        "valuation": 0.22,
        "profitability": 0.22,
        "dividend_target": 0.14,
        "earnings": 0.12,
    }
    for chk in checks:
        if chk["score"] is not None:
            w = weights[chk["key"]]
            weighted_sum += chk["score"] * w
            weight_total += w

    total_score = int(round(_clamp(weighted_sum / weight_total))) if weight_total > 0 else 50

    if total_score >= 76:
        grade, label, tone = "A+", "強い買い検討", "bull"
    elif total_score >= 64:
        grade, label, tone = "A", "買い優勢", "bull"
    elif total_score >= 50:
        grade, label, tone = "B", "中立・押し目待ち", "neutral"
    elif total_score >= 38:
        grade, label, tone = "C", "やや割高・慎重", "warn"
    else:
        grade, label, tone = "D", "警戒・様子見", "bear"

    # Build 3-second readable headline
    highlights: list[str] = []
    if val_check["score"] is not None and val_check["score"] >= 68:
        highlights.append("割安水準")
    if prof_check["score"] is not None and prof_check["score"] >= 68:
        highlights.append("高い稼ぐ力")
    if div_check["score"] is not None and div_check["score"] >= 66:
        highlights.append("配当・上値余地あり")
    if earn_check["score"] is not None and earn_check["score"] >= 66:
        highlights.append("好調な決算実績")
    if trend_score >= 65:
        highlights.append("上昇トレンド継続")
    elif rsi is not None and rsi <= 34:
        highlights.append("売られすぎ反発候補")

    cautions: list[str] = []
    if val_check["score"] is not None and val_check["score"] < 45:
        cautions.append("バリュエーション割高感")
    if prof_check["score"] is not None and prof_check["score"] < 45:
        cautions.append("収益性の弱さ")
    if trend_score < 42:
        cautions.append("弱気チャート推移")

    if highlights and not cautions:
        headline = f"{'・'.join(highlights[:3])}が揃う魅力的な銘柄です。"
    elif highlights and cautions:
        headline = f"{'・'.join(highlights[:2])}が強み。一方、{cautions[0]}には注意が必要です。"
    elif cautions:
        headline = f"{'・'.join(cautions[:2])}が見られ、エントリーは慎重に判断したい局面です。"
    else:
        headline = "財務・チャートともに標準圏内。決算や押し目を待って判断するのが無難です。"

    subscores = [
        {"label": "トレンド", "score": int(trend_score)},
        {"label": "割安さ", "score": val_check["score"]},
        {"label": "稼ぐ力", "score": prof_check["score"]},
        {"label": "配当・目標", "score": div_check["score"]},
        {"label": "決算", "score": earn_check["score"]},
    ]

    return {
        "verdict": {
            "score": total_score,
            "grade": grade,
            "label": label,
            "tone": tone,
            "headline": headline,
            "subscores": subscores,
            "trend_notes": trend_notes,
        },
        "checks": checks,
    }


def compute_trade_guide(
    symbol: str,
    candles: list[dict[str, Any]],
    price: float | None,
    currency: str,
    summary: dict[str, Any],
    technicals: dict[str, Any],
    usdjpy: float = 155.0,
) -> dict[str, Any] | None:
    """Calculate concrete reference buy zone, stop-loss, and take-profit price levels
    plus JPY unit investment cost based on ATR, moving averages, Bollinger Bands,
    recent swing levels, and analyst consensus target price.
    """
    if not price or price <= 0 or not candles:
        return None

    latest = technicals.get("latest") or {}
    atr = latest.get("atr14")
    if not atr or atr <= 0:
        atr = price * 0.025

    sma25 = latest.get("sma25")
    rsi = latest.get("rsi14")
    bb = technicals.get("bollinger") or {}
    bb_upper = next((x for x in reversed(bb.get("upper") or []) if x is not None), None)
    bb_lower = next((x for x in reversed(bb.get("lower") or []) if x is not None), None)

    recent = candles[-60:] if len(candles) >= 60 else candles
    high60 = max(c["h"] for c in recent)
    low60 = min(c["l"] for c in recent)

    # 1. Buy zone (押し目買い・エントリー目安帯)
    if rsi is not None and rsi <= 36:
        buy_high = price
        buy_low = max(price * 0.88, min(price - 1.1 * atr, low60 * 0.99))
        buy_basis = f"RSI {rsi:.0f}の売られすぎ圏（現在値〜押し目帯）"
        in_buy_zone = True
    elif sma25 and price * 0.91 <= sma25 <= price * 0.995:
        buy_high = min(price * 0.992, sma25 + 0.3 * atr)
        buy_low = max(price * 0.86, sma25 - 0.7 * atr)
        buy_basis = "25日移動平均線付近の押し目サポート帯"
        in_buy_zone = False
    elif bb_lower and price * 0.88 <= bb_lower <= price * 0.99:
        buy_high = min(price * 0.99, bb_lower + 0.5 * atr)
        buy_low = max(price * 0.85, bb_lower - 0.4 * atr)
        buy_basis = "ボリンジャーバンド下限(-2σ)付近の押し目帯"
        in_buy_zone = False
    else:
        buy_high = price - 0.4 * atr
        buy_low = max(price * 0.85, price - 1.35 * atr)
        buy_basis = "値動き幅(ATR14)から算出した押し目買い目安"
        in_buy_zone = False

    if buy_low >= buy_high:
        buy_low = buy_high * 0.97

    # 2. Stop-loss line (損切り目安)
    stop_raw = min(buy_low - 0.75 * atr, price - 2.0 * atr)
    stop_loss = max(price * 0.74, min(stop_raw, buy_low * 0.98))
    stop_pct = (stop_loss - price) / price * 100.0
    stop_basis = "買い目安割れ・現在値 − 2×ATR14 基準"

    # 3. Take-profit 1 (短期・スイング利確目安)
    tp1_cand = max(high60, bb_upper or 0.0, price + 2.0 * atr)
    tp1 = max(price + 1.8 * atr, min(tp1_cand, price * 1.28))
    tp1_pct = (tp1 - price) / price * 100.0
    if high60 >= price * 1.03 and abs(tp1 - high60) / price < 0.02:
        tp1_basis = "直近高値（上値抵抗ライン）目安"
    elif bb_upper and abs(tp1 - bb_upper) / price < 0.02:
        tp1_basis = "ボリンジャーバンド上限(+2σ)目安"
    else:
        tp1_basis = "ATR値幅ベースの短期利確目安"

    # 4. Take-profit 2 (中長期・目標株価目安)
    target_mean = summary.get("target_mean_price")
    if target_mean and target_mean > tp1 * 1.015:
        tp2 = float(target_mean)
        tp2_basis = "アナリスト平均目標株価"
    else:
        tp2 = max(tp1 * 1.07, price + 3.5 * atr)
        tp2_basis = "リスクリワード 1:2.5〜3 目標ライン"
    tp2_pct = (tp2 - price) / price * 100.0

    # Rounding helper
    nd = 0 if currency == "JPY" and price >= 100 else (2 if price >= 1 else 4)

    def _r(v: float) -> float:
        return round(v, nd)

    # Unit investment cost in JPY
    is_jp = currency == "JPY" or symbol.endswith(".T")
    is_index = symbol.startswith("^")
    is_crypto = symbol.endswith("-USD")
    fx = 1.0 if is_jp else float(usdjpy)
    unit_shares = 100 if (is_jp and not is_index) else 1
    unit_label = "100株(1単元)" if unit_shares == 100 else ("1 BTC" if is_crypto else "1株")

    buy_mid = (buy_low + buy_high) / 2.0
    rr_tp1 = round((tp1 - price) / max(price - stop_loss, 1e-6), 2)

    # Gauge percentage positions (0% = stop_loss, 100% = tp2)
    span = max(tp2 - stop_loss, 1e-6)
    pos = lambda v: round(max(0.0, min(100.0, (v - stop_loss) / span * 100.0)), 1)

    return {
        "currency": currency,
        "usdjpy": round(fx, 2),
        "price": _r(price),
        "buy_low": _r(buy_low),
        "buy_high": _r(buy_high),
        "buy_low_pct": round((buy_low - price) / price * 100.0, 1),
        "buy_high_pct": round((buy_high - price) / price * 100.0, 1),
        "buy_basis": buy_basis,
        "in_buy_zone": in_buy_zone,
        "stop_loss": _r(stop_loss),
        "stop_pct": round(stop_pct, 1),
        "stop_basis": stop_basis,
        "take_profit_1": _r(tp1),
        "tp1_pct": round(tp1_pct, 1),
        "tp1_basis": tp1_basis,
        "take_profit_2": _r(tp2),
        "tp2_pct": round(tp2_pct, 1),
        "tp2_basis": tp2_basis,
        "rr_ratio": rr_tp1,
        "unit_shares": unit_shares,
        "unit_label": unit_label,
        "current_unit_jpy": round(price * fx * unit_shares),
        "buy_unit_jpy": round(buy_mid * fx * unit_shares),
        "tp1_unit_profit_jpy": round((tp1 - buy_mid) * fx * unit_shares),
        "stop_unit_loss_jpy": round((stop_loss - buy_mid) * fx * unit_shares),
        "gauge": {
            "buy_low_pos": pos(buy_low),
            "buy_high_pos": pos(buy_high),
            "price_pos": pos(price),
            "tp1_pos": pos(tp1),
        },
    }


# ----------------------------------------------------------------------
# Purpose-Built Rankings
# ----------------------------------------------------------------------
def score_for_ranking(item: dict[str, Any], category: str) -> tuple[float, str, str]:
    """Return (sort_score, highlight_badge, reason_text) for a stock item."""
    verdict_score = item["score"]
    div_y = item.get("dividend_yield_pct") or 0.0
    pe = item.get("pe")
    pbr = item.get("pbr")
    roe = item.get("roe_pct") or 0.0
    opm = item.get("operating_margin_pct") or 0.0
    rev_g = item.get("revenue_growth_pct") or 0.0
    rsi = item.get("rsi14")

    if category == "dividend_value":
        pe_bonus = max(0.0, (25.0 - pe) * 1.5) if (pe and pe > 0) else 0.0
        pbr_bonus = max(0.0, (2.2 - pbr) * 12.0) if (pbr and pbr > 0) else 0.0
        sc = div_y * 16.0 + pe_bonus + pbr_bonus + verdict_score * 0.25
        badge = f"配当 {div_y:.2f}%" + (f" / PER {pe:.1f}倍" if pe else "")
        reason = "高配当と割安バリュエーションを両立" if div_y >= 2.5 else "割安指標が魅力のバリュー候補"
        return sc, badge, reason

    if category == "quality":
        sc = min(roe, 60.0) * 1.2 + min(opm, 50.0) * 1.1 + max(-10.0, min(rev_g, 50.0)) * 0.7 + verdict_score * 0.3
        badge = f"ROE {roe:.1f}%" + (f" / 営業利益率 {opm:.1f}%" if opm else "")
        reason = "高い資本効率と利益率を誇る優良ビジネス"
        return sc, badge, reason

    if category == "oversold":
        rsi_val = rsi if rsi is not None else 55.0
        # Lower RSI + decent fundamental score = better rebound candidate
        sc = max(0.0, 75.0 - rsi_val) * 1.8 + verdict_score * 0.4
        badge = f"RSI {rsi_val:.1f}"
        reason = "短期売られすぎ圏からの自律反発狙い" if rsi_val <= 42 else "押し目水準の反発候補"
        return sc, badge, reason

    # overall, jp, us, favorites
    badge = f"総合 {verdict_score}点"
    if item.get("upside_pct") is not None and item["upside_pct"] > 5:
        badge += f" / 目標 +{item['upside_pct']:.0f}%"
    elif div_y >= 2.5:
        badge += f" / 配当 {div_y:.1f}%"
    return float(verdict_score), badge, item.get("headline", "")


# ----------------------------------------------------------------------
# Multi-Stock Comparison & Correlation Matrix
# ----------------------------------------------------------------------
def _pearson(xs: list[float], ys: list[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 3:
        return 0.0
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    dx = math.sqrt(sum((xs[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ys[i] - my) ** 2 for i in range(n)))
    if dx == 0 or dy == 0:
        return 0.0
    return max(-1.0, min(1.0, num / (dx * dy)))


def compute_comparison(stock_datasets: list[dict[str, Any]]) -> dict[str, Any]:
    """Align dates across 2-6 stocks, produce Base=100 series, stats, and correlation matrix."""
    if not stock_datasets:
        return {"dates": [], "series": [], "stats": [], "correlation": {"symbols": [], "matrix": []}}

    # Build date->close maps and union sorted dates (forward-filling holiday differences between JP & US!)
    all_dates_set: set[str] = set()
    maps: list[dict[str, float]] = []
    for ds in stock_datasets:
        m = {c["date"]: c["c"] for c in ds["candles"]}
        maps.append(m)
        all_dates_set.update(m.keys())

    # Start from the latest first date so all series start at 100 together
    first_dates = [min(m.keys()) for m in maps if m]
    start_date = max(first_dates) if first_dates else ""
    dates = sorted(d for d in all_dates_set if d >= start_date)

    aligned_prices: list[list[float]] = []
    daily_returns: list[list[float]] = []
    series_out: list[dict[str, Any]] = []
    stats_out: list[dict[str, Any]] = []

    for idx, ds in enumerate(stock_datasets):
        m = maps[idx]
        prices: list[float] = []
        last_val: float | None = None
        for d in dates:
            if d in m:
                last_val = m[d]
            if last_val is not None:
                prices.append(last_val)
            else:
                # Find earliest available price
                first_k = min(m.keys())
                last_val = m[first_k]
                prices.append(last_val)

        aligned_prices.append(prices)
        base = prices[0] if prices and prices[0] > 0 else 1.0
        norm = [round((p / base) * 100.0, 2) for p in prices]

        rets = []
        for i in range(1, len(prices)):
            if prices[i - 1] > 0:
                rets.append((prices[i] - prices[i - 1]) / prices[i - 1])
        daily_returns.append(rets)

        total_ret = ((prices[-1] / base) - 1.0) * 100.0 if prices else 0.0
        mean_r = sum(rets) / len(rets) if rets else 0.0
        var_r = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1) if len(rets) > 1 else 0.0
        ann_vol = math.sqrt(var_r) * math.sqrt(252) * 100.0
        ann_ret = mean_r * 252 * 100.0
        sharpe = (ann_ret - 0.5) / ann_vol if ann_vol > 0 else 0.0

        # Max drawdown
        peak = prices[0] if prices else 1.0
        mdd = 0.0
        for p in prices:
            if p > peak:
                peak = p
            dd = (p - peak) / peak * 100.0 if peak > 0 else 0.0
            if dd < mdd:
                mdd = dd

        series_out.append(
            {
                "symbol": ds["symbol"],
                "name": ds["name"],
                "values": norm,
            }
        )
        stats_out.append(
            {
                "symbol": ds["symbol"],
                "name": ds["name"],
                "market": ds["market"],
                "currency": ds["currency"],
                "price": ds["price"],
                "return_pct": round(total_ret, 2),
                "ann_vol_pct": round(ann_vol, 2),
                "sharpe": round(sharpe, 2),
                "max_dd_pct": round(mdd, 2),
                "pe": ds.get("pe"),
                "pbr": ds.get("pbr"),
                "roe_pct": ds.get("roe_pct"),
                "dividend_yield_pct": ds.get("dividend_yield_pct"),
                "score": ds.get("score"),
            }
        )

    # Correlation Matrix
    k = len(stock_datasets)
    matrix: list[list[float]] = []
    off_diag: list[float] = []
    for i in range(k):
        row = []
        for j in range(k):
            if i == j:
                row.append(1.0)
            else:
                corr = round(_pearson(daily_returns[i], daily_returns[j]), 2)
                row.append(corr)
                if j > i:
                    off_diag.append(corr)
        matrix.append(row)

    avg_corr = round(sum(off_diag) / len(off_diag), 2) if off_diag else 0.0
    if avg_corr < 0.35:
        corr_comment = f"平均相関 {avg_corr:.2f} — 値動きの連動性が低く、高い分散効果が期待できる組み合わせです。"
    elif avg_corr < 0.65:
        corr_comment = f"平均相関 {avg_corr:.2f} — 程よい分散バランスです。異業種や債券・金ETFを加えるとさらに安定します。"
    else:
        corr_comment = f"平均相関 {avg_corr:.2f} — 同じ方向に動きやすい構成です。リスク分散のため値動きの異なる資産も検討しましょう。"

    return {
        "dates": dates,
        "series": series_out,
        "stats": stats_out,
        "correlation": {
            "symbols": [ds["symbol"] for ds in stock_datasets],
            "names": [ds["name"] for ds in stock_datasets],
            "matrix": matrix,
            "avg_corr": avg_corr,
            "comment": corr_comment,
        },
    }


# ----------------------------------------------------------------------
# ATR Position Sizing Calculator
# ----------------------------------------------------------------------
def compute_position_size(
    symbol: str,
    name: str,
    price: float,
    currency: str,
    atr14: float,
    usdjpy: float,
    capital_jpy: float,
    risk_pct: float = 2.0,
    atr_mult: float = 2.0,
    rr_ratio: float = 2.0,
    manual_stop_price: float | None = None,
    allow_fractional: bool = False,
) -> dict[str, Any]:
    is_jp = currency == "JPY" or symbol.endswith(".T")
    is_crypto = symbol.endswith("-USD")
    fx = 1.0 if is_jp else usdjpy

    risk_budget_jpy = capital_jpy * (risk_pct / 100.0)
    if manual_stop_price is not None and 0 < manual_stop_price < price:
        stop_price = manual_stop_price
    else:
        stop_dist = max(atr14 * atr_mult, price * 0.01)
        stop_price = max(price - stop_dist, price * 0.05)

    stop_distance = max(price - stop_price, 1e-6)
    stop_pct = (stop_distance / price) * 100.0
    take_profit_price = price + stop_distance * rr_ratio
    tp_pct = (take_profit_price - price) / price * 100.0

    risk_per_share_jpy = stop_distance * fx
    price_jpy = price * fx

    # Raw ideal shares bounded by both risk budget and total capital
    ideal_by_risk = risk_budget_jpy / risk_per_share_jpy if risk_per_share_jpy > 0 else 0.0
    max_by_capital = capital_jpy / price_jpy if price_jpy > 0 else 0.0
    raw_shares = min(ideal_by_risk, max_by_capital)

    lot_size = 100 if (is_jp and not allow_fractional) else 1
    if is_crypto:
        shares = round(raw_shares, 5)
    elif is_jp and not allow_fractional:
        shares = int(raw_shares // 100) * 100
    else:
        shares = int(math.floor(raw_shares))

    odd_lot_shares = int(math.floor(raw_shares)) if is_jp else shares

    position_jpy = shares * price_jpy
    position_local = shares * price
    actual_loss_jpy = shares * risk_per_share_jpy
    expected_gain_jpy = shares * (take_profit_price - price) * fx
    allocation_pct = (position_jpy / capital_jpy * 100.0) if capital_jpy > 0 else 0.0

    note = ""
    if is_jp and not allow_fractional and shares == 0 and odd_lot_shares > 0:
        note = (
            f"100株単元では許容リスク(¥{risk_budget_jpy:,.0f})または資金を超過します。"
            f"単元未満株(S株/かぶミニ)なら最大 {odd_lot_shares}株（約¥{odd_lot_shares * price_jpy:,.0f}）が適正目安です。"
        )
    elif is_jp and not allow_fractional:
        note = f"東証の単元株（100株単位）で算出しています。単元未満株なら {odd_lot_shares}株まで調整可能です。"
    elif is_crypto:
        note = "暗号資産は小数点単位（0.00001 BTC等）での購入を前提に算出しています。"
    else:
        note = f"為替レート 1ドル = {usdjpy:.2f}円 で円換算しています。"

    return {
        "symbol": symbol,
        "name": name,
        "currency": currency,
        "usdjpy": round(usdjpy, 2),
        "price": round(price, 4),
        "price_jpy": round(price_jpy, 1),
        "atr14": round(atr14, 4),
        "atr_pct": round(atr14 / price * 100.0, 2) if price > 0 else 0.0,
        "lot_size": lot_size,
        "recommended_shares": shares,
        "odd_lot_shares": odd_lot_shares,
        "stop_price": round(stop_price, 4),
        "stop_pct": round(stop_pct, 2),
        "take_profit_price": round(take_profit_price, 4),
        "take_profit_pct": round(tp_pct, 2),
        "position_value_jpy": round(position_jpy),
        "position_value_local": round(position_local, 2),
        "allocation_pct": round(allocation_pct, 1),
        "risk_budget_jpy": round(risk_budget_jpy),
        "actual_risk_jpy": round(actual_loss_jpy),
        "expected_gain_jpy": round(expected_gain_jpy),
        "note": note,
    }


# ----------------------------------------------------------------------
# Backtest Engine (Presets + Custom Composite Rules + Long/Short/Hedge)
# ----------------------------------------------------------------------
def _eval_single_condition(cond: dict[str, Any], i: int, ind: dict[str, Any]) -> bool:
    ctype = cond.get("type", "")
    val = float(cond.get("value", 0) or 0)
    c = ind["closes"][i]
    s25 = ind["sma25"][i]
    s75 = ind["sma75"][i]
    rsi = ind["rsi14"][i]
    m = ind["macd"][i]
    ms = ind["macd_sig"][i]
    bb_u = ind["bb_u"][i]
    bb_l = ind["bb_l"][i]
    hi20 = ind["hi20"][i]
    lo20 = ind["lo20"][i]

    if ctype == "sma25_above_sma75":
        return s25 is not None and s75 is not None and s25 > s75
    if ctype == "sma25_below_sma75":
        return s25 is not None and s75 is not None and s25 < s75
    if ctype == "price_above_sma25":
        return s25 is not None and c > s25
    if ctype == "price_below_sma25":
        return s25 is not None and c < s25
    if ctype == "rsi_below":
        thresh = val if val > 0 else 35.0
        return rsi is not None and rsi < thresh
    if ctype == "rsi_above":
        thresh = val if val > 0 else 65.0
        return rsi is not None and rsi > thresh
    if ctype == "macd_bull":
        return m is not None and ms is not None and m > ms
    if ctype == "macd_bear":
        return m is not None and ms is not None and m < ms
    if ctype == "bb_below_lower":
        return bb_l is not None and c < bb_l
    if ctype == "bb_above_upper":
        return bb_u is not None and c > bb_u
    if ctype == "breakout_high":
        return hi20 is not None and c >= hi20
    if ctype == "breakdown_low":
        return lo20 is not None and c <= lo20
    return False


def _eval_rule_group(conditions: list[dict[str, Any]], logic: str, i: int, ind: dict[str, Any]) -> bool:
    if not conditions:
        return False
    results = [_eval_single_condition(cond, i, ind) for cond in conditions]
    return all(results) if logic.upper() == "AND" else any(results)


def run_backtest(
    candles: list[dict[str, Any]],
    strategy: str = "sma_cross",
    mode: str = "long_only",
    initial_capital: float = 1_000_000.0,
    commission_pct: float = 0.1,
    stop_loss_pct: float = 0.0,
    take_profit_pct: float = 0.0,
    custom_rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    n = len(candles)
    if n < 30:
        raise ValueError("バックテストには30営業日以上の価格データが必要です。")

    closes = [c["c"] for c in candles]
    highs = [c["h"] for c in candles]
    lows = [c["l"] for c in candles]
    dates = [c["date"] for c in candles]

    sma25 = sma(closes, 25)
    sma75 = sma(closes, 75)
    rsi14 = compute_rsi(closes, 14)
    macd_d = compute_macd(closes)
    bb = compute_bollinger(closes, 20, 2.0)

    hi20: list[float | None] = [None] * n
    lo20: list[float | None] = [None] * n
    for i in range(20, n):
        hi20[i] = max(highs[i - 20 : i])
        lo20[i] = min(lows[i - 20 : i])

    ind = {
        "closes": closes,
        "sma25": sma25,
        "sma75": sma75,
        "rsi14": rsi14,
        "macd": macd_d["macd"],
        "macd_sig": macd_d["signal"],
        "bb_u": bb["upper"],
        "bb_l": bb["lower"],
        "hi20": hi20,
        "lo20": lo20,
    }

    # Resolve entry/exit rules
    if strategy == "custom" and custom_rules:
        logic = custom_rules.get("logic", "AND")
        entry_conds = custom_rules.get("entry") or [{"type": "sma25_above_sma75"}]
        exit_conds = custom_rules.get("exit") or [{"type": "sma25_below_sma75"}]
    elif strategy == "rsi_reversion":
        logic = "AND"
        entry_conds = [{"type": "rsi_below", "value": 32}]
        exit_conds = [{"type": "rsi_above", "value": 68}]
    elif strategy == "macd_cross":
        logic = "AND"
        entry_conds = [{"type": "macd_bull"}]
        exit_conds = [{"type": "macd_bear"}]
    elif strategy == "bb_reversion":
        logic = "AND"
        entry_conds = [{"type": "bb_below_lower"}]
        exit_conds = [{"type": "bb_above_upper"}]
    elif strategy == "breakout":
        logic = "AND"
        entry_conds = [{"type": "breakout_high"}]
        exit_conds = [{"type": "breakdown_low"}]
    else:
        # Default: sma_cross
        logic = "AND"
        entry_conds = [{"type": "sma25_above_sma75"}]
        exit_conds = [{"type": "sma25_below_sma75"}]

    fee = commission_pct / 100.0
    equity = initial_capital
    bh_start = closes[0]

    # Position states:
    # long_only: pos in {0, +1}
    # long_short: pos in {0, +1, -1}
    # hedge: core long (+1) always held after first entry, plus tactical short (-0.8) hedge on exit trigger
    pos: float = 0.0
    entry_price: float = 0.0
    entry_date: str = ""
    short_hedge_active: bool = False
    hedge_entry_price: float = 0.0
    hedge_entry_date: str = ""

    equity_curve: list[float] = []
    bh_curve: list[float] = []
    dd_curve: list[float] = []
    trades: list[dict[str, Any]] = []
    markers: list[dict[str, Any]] = []

    peak_eq = initial_capital
    max_dd = 0.0
    daily_eq_rets: list[float] = []

    for i in range(n):
        price = closes[i]
        prev_price = closes[i - 1] if i > 0 else price
        prev_eq = equity

        # Mark-to-market daily PnL
        if i > 0 and prev_price > 0:
            day_ret = (price - prev_price) / prev_price
            if mode == "hedge":
                net_exp = (1.0 if pos > 0 else 0.0) - (0.75 if short_hedge_active else 0.0)
                equity *= 1.0 + net_exp * day_ret
            else:
                equity *= 1.0 + pos * day_ret

        enter_sig = _eval_rule_group(entry_conds, logic, i, ind)
        exit_sig = _eval_rule_group(exit_conds, logic, i, ind)

        # Check Stop-Loss / Take-Profit for active single position
        sl_tp_hit = False
        if mode != "hedge" and pos != 0 and entry_price > 0:
            pnl_pct = ((price - entry_price) / entry_price * 100.0) * (1.0 if pos > 0 else -1.0)
            if stop_loss_pct > 0 and pnl_pct <= -stop_loss_pct:
                sl_tp_hit = True
            elif take_profit_pct > 0 and pnl_pct >= take_profit_pct:
                sl_tp_hit = True

        if mode == "long_only":
            if pos == 0 and enter_sig and not exit_sig:
                pos = 1.0
                entry_price = price
                entry_date = dates[i]
                equity *= 1.0 - fee
                markers.append({"i": i, "date": dates[i], "type": "buy", "price": price})
            elif pos == 1.0 and (exit_sig or sl_tp_hit):
                ret_pct = ((price - entry_price) / entry_price) * 100.0 - commission_pct * 2
                trades.append(
                    {
                        "side": "買い (Long)",
                        "entry_date": entry_date,
                        "entry_price": round(entry_price, 2),
                        "exit_date": dates[i],
                        "exit_price": round(price, 2),
                        "pnl_pct": round(ret_pct, 2),
                        "reason": "SL/TP" if sl_tp_hit else "シグナル",
                    }
                )
                pos = 0.0
                equity *= 1.0 - fee
                markers.append({"i": i, "date": dates[i], "type": "sell", "price": price})

        elif mode == "long_short":
            if pos == 0:
                if enter_sig and not exit_sig:
                    pos = 1.0
                    entry_price = price
                    entry_date = dates[i]
                    equity *= 1.0 - fee
                    markers.append({"i": i, "date": dates[i], "type": "buy", "price": price})
                elif exit_sig and not enter_sig:
                    pos = -1.0
                    entry_price = price
                    entry_date = dates[i]
                    equity *= 1.0 - fee
                    markers.append({"i": i, "date": dates[i], "type": "short", "price": price})
            elif pos == 1.0 and (exit_sig or sl_tp_hit):
                ret_pct = ((price - entry_price) / entry_price) * 100.0 - commission_pct * 2
                trades.append(
                    {
                        "side": "買い (Long)",
                        "entry_date": entry_date,
                        "entry_price": round(entry_price, 2),
                        "exit_date": dates[i],
                        "exit_price": round(price, 2),
                        "pnl_pct": round(ret_pct, 2),
                        "reason": "SL/TP" if sl_tp_hit else "ドテン売",
                    }
                )
                equity *= 1.0 - fee
                if exit_sig and not sl_tp_hit:
                    pos = -1.0
                    entry_price = price
                    entry_date = dates[i]
                    equity *= 1.0 - fee
                    markers.append({"i": i, "date": dates[i], "type": "short", "price": price})
                else:
                    pos = 0.0
                    markers.append({"i": i, "date": dates[i], "type": "sell", "price": price})
            elif pos == -1.0 and (enter_sig or sl_tp_hit):
                ret_pct = ((entry_price - price) / entry_price) * 100.0 - commission_pct * 2
                trades.append(
                    {
                        "side": "空売り (Short)",
                        "entry_date": entry_date,
                        "entry_price": round(entry_price, 2),
                        "exit_date": dates[i],
                        "exit_price": round(price, 2),
                        "pnl_pct": round(ret_pct, 2),
                        "reason": "SL/TP" if sl_tp_hit else "ドテン買",
                    }
                )
                equity *= 1.0 - fee
                if enter_sig and not sl_tp_hit:
                    pos = 1.0
                    entry_price = price
                    entry_date = dates[i]
                    equity *= 1.0 - fee
                    markers.append({"i": i, "date": dates[i], "type": "buy", "price": price})
                else:
                    pos = 0.0
                    markers.append({"i": i, "date": dates[i], "type": "cover", "price": price})

        elif mode == "hedge":
            # Core long established on first entry (or bar 25 if no entry yet)
            if pos == 0 and (enter_sig or i == 25):
                pos = 1.0
                entry_price = price
                entry_date = dates[i]
                equity *= 1.0 - fee
                markers.append({"i": i, "date": dates[i], "type": "buy", "price": price})
            elif pos > 0:
                if not short_hedge_active and exit_sig:
                    short_hedge_active = True
                    hedge_entry_price = price
                    hedge_entry_date = dates[i]
                    equity *= 1.0 - fee * 0.75
                    markers.append({"i": i, "date": dates[i], "type": "short", "price": price})
                elif short_hedge_active and enter_sig:
                    h_ret = ((hedge_entry_price - price) / hedge_entry_price) * 100.0 - commission_pct * 2
                    trades.append(
                        {
                            "side": "両建てヘッジ (Short)",
                            "entry_date": hedge_entry_date,
                            "entry_price": round(hedge_entry_price, 2),
                            "exit_date": dates[i],
                            "exit_price": round(price, 2),
                            "pnl_pct": round(h_ret, 2),
                            "reason": "ヘッジ解除",
                        }
                    )
                    short_hedge_active = False
                    equity *= 1.0 - fee * 0.75
                    markers.append({"i": i, "date": dates[i], "type": "cover", "price": price})

        if equity > peak_eq:
            peak_eq = equity
        dd = ((equity - peak_eq) / peak_eq * 100.0) if peak_eq > 0 else 0.0
        if dd < max_dd:
            max_dd = dd

        if i > 0 and prev_eq > 0:
            daily_eq_rets.append((equity - prev_eq) / prev_eq)

        equity_curve.append(round(equity, 2))
        bh_curve.append(round(initial_capital * (price / bh_start), 2))
        dd_curve.append(round(dd, 2))

    # Close open trade summary (informational)
    if mode != "hedge" and pos != 0 and entry_price > 0:
        last_p = closes[-1]
        ret_pct = ((last_p - entry_price) / entry_price * 100.0) * (1.0 if pos > 0 else -1.0)
        trades.append(
            {
                "side": "買い (保有中)" if pos > 0 else "空売り (保有中)",
                "entry_date": entry_date,
                "entry_price": round(entry_price, 2),
                "exit_date": dates[-1],
                "exit_price": round(last_p, 2),
                "pnl_pct": round(ret_pct, 2),
                "reason": "評価中",
            }
        )

    total_return_pct = ((equity / initial_capital) - 1.0) * 100.0
    bh_return_pct = ((closes[-1] / bh_start) - 1.0) * 100.0
    years = max(n / 252.0, 0.1)
    cagr_pct = (((equity / initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if equity > 0 else -100.0

    mean_r = sum(daily_eq_rets) / len(daily_eq_rets) if daily_eq_rets else 0.0
    var_r = sum((r - mean_r) ** 2 for r in daily_eq_rets) / max(1, len(daily_eq_rets) - 1) if len(daily_eq_rets) > 1 else 0.0
    ann_vol = math.sqrt(var_r) * math.sqrt(252)
    sharpe = (mean_r * 252 - 0.005) / ann_vol if ann_vol > 0 else 0.0

    closed = [t for t in trades if t["reason"] != "評価中"]
    wins = [t for t in closed if t["pnl_pct"] > 0]
    losses = [t for t in closed if t["pnl_pct"] <= 0]
    win_rate = (len(wins) / len(closed) * 100.0) if closed else 0.0
    gross_win = sum(t["pnl_pct"] for t in wins)
    gross_loss = abs(sum(t["pnl_pct"] for t in losses))
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (9.99 if gross_win > 0 else 0.0)

    return {
        "dates": dates,
        "equity_curve": equity_curve,
        "bh_curve": bh_curve,
        "drawdown_curve": dd_curve,
        "markers": markers[-80:],
        "metrics": {
            "final_equity": round(equity),
            "total_return_pct": round(total_return_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "bh_return_pct": round(bh_return_pct, 2),
            "excess_return_pct": round(total_return_pct - bh_return_pct, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "sharpe": round(sharpe, 2),
            "win_rate_pct": round(win_rate, 1),
            "profit_factor": profit_factor,
            "num_trades": len(closed),
        },
        "trades": list(reversed(trades))[:40],
    }


PRESET_STRATEGIES: list[dict[str, str]] = [
    {
        "id": "sma_cross",
        "label": "移動平均クロス (25日/75日)",
        "desc": "25日線が75日線を上抜けで買い・下抜けで売り",
    },
    {
        "id": "rsi_reversion",
        "label": "RSI逆張り (32買 / 68売)",
        "desc": "RSIが32以下で買い・68以上で利確売り",
    },
    {
        "id": "macd_cross",
        "label": "MACDクロスオーバー",
        "desc": "MACDがシグナルを上抜けで買い・下抜けで売り",
    },
    {
        "id": "bb_reversion",
        "label": "ボリンジャー逆張り (±2σ)",
        "desc": "-2σ割れで買い・+2σ到達で売り",
    },
    {
        "id": "breakout",
        "label": "20日高値ブレイクアウト",
        "desc": "20日高値更新で買い・20日安値割れで売り",
    },
]


def find_best_strategy(
    candles: list[dict[str, Any]],
    range_label: str = "1y",
    initial_capital: float = 1_000_000.0,
) -> dict[str, Any] | None:
    """Run all 5 preset strategies on historical candles and identify the best performer."""
    if len(candles) < 40:
        return None

    results: list[dict[str, Any]] = []
    for preset in PRESET_STRATEGIES:
        try:
            bt = run_backtest(
                candles=candles,
                strategy=preset["id"],
                mode="long_only",
                initial_capital=initial_capital,
                commission_pct=0.1,
            )
            m = bt["metrics"]
            trades = bt.get("trades") or []
            is_holding = bool(trades and trades[0].get("reason") == "評価中")
            total_trades_incl_open = len(trades)
            if is_holding:
                sig_label = "買い保有シグナル中"
                sig_tone = "bull"
            else:
                sig_label = "現金待機・押し目待ち"
                sig_tone = "neutral"

            results.append(
                {
                    "strategy": preset["id"],
                    "label": preset["label"],
                    "desc": preset["desc"],
                    "total_return_pct": m["total_return_pct"],
                    "final_equity": m["final_equity"],
                    "bh_return_pct": m["bh_return_pct"],
                    "excess_return_pct": m["excess_return_pct"],
                    "max_drawdown_pct": m["max_drawdown_pct"],
                    "sharpe": m["sharpe"],
                    "win_rate_pct": m["win_rate_pct"],
                    "profit_factor": m["profit_factor"],
                    "num_trades": m["num_trades"],
                    "total_signals": total_trades_incl_open,
                    "current_signal": sig_label,
                    "current_signal_tone": sig_tone,
                }
            )
        except Exception:
            continue

    if not results:
        return None

    # Prefer strategies that actually traded, sorted by total return then Sharpe ratio
    results.sort(
        key=lambda r: (
            1 if r["total_signals"] > 0 else 0,
            r["total_return_pct"],
            r["sharpe"],
        ),
        reverse=True,
    )
    for idx, item in enumerate(results, start=1):
        item["rank"] = idx

    range_names = {"1y": "過去1年", "2y": "過去2年", "3y": "過去3年", "5y": "過去5年"}
    return {
        "range": range_label,
        "range_label": range_names.get(range_label, "過去1年"),
        "period_days": len(candles),
        "initial_capital": round(initial_capital),
        "best": results[0],
        "ranking": results,
    }


# ----------------------------------------------------------------------
# JPY Portfolio Balance & Markowitz Efficient Frontier Optimization
# ----------------------------------------------------------------------
def optimize_portfolio(
    holdings: list[dict[str, Any]],
    usdjpy: float,
    fx_candles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute JPY portfolio allocation, risk/return, Markowitz Efficient Frontier,
    Max Sharpe and Min Volatility allocations + exact JPY rebalancing orders.
    """
    if len(holdings) < 2:
        raise ValueError("効率的フロンティア計算には2銘柄以上が必要です。")

    # Align dates across all holdings
    fx_map = {c["date"]: c["c"] for c in (fx_candles or [])}
    all_dates: set[str] = set()
    price_maps: list[dict[str, float]] = []
    for h in holdings:
        m = {c["date"]: c["c"] for c in h["candles"]}
        price_maps.append(m)
        all_dates.update(m.keys())

    first_dates = [min(m.keys()) for m in price_maps if m]
    start_date = max(first_dates) if first_dates else ""
    dates = sorted(d for d in all_dates if d >= start_date)

    k = len(holdings)
    returns_mat: list[list[float]] = []

    for idx, h in enumerate(holdings):
        m = price_maps[idx]
        is_usd = h["currency"] != "JPY"
        series: list[float] = []
        last_p = m[min(m.keys())]
        last_fx = usdjpy
        for d in dates:
            if d in m:
                last_p = m[d]
            if d in fx_map:
                last_fx = fx_map[d]
            # Convert USD asset historical prices into JPY so risk reflects JPY-based investor!
            series.append(last_p * (last_fx if is_usd else 1.0))
        rets = []
        for i in range(1, len(series)):
            if series[i - 1] > 0:
                rets.append((series[i] - series[i - 1]) / series[i - 1])
        returns_mat.append(rets)

    t_len = min(len(r) for r in returns_mat) if returns_mat else 0
    if t_len < 10:
        raise ValueError("共通の価格履歴が不足しています。")

    # Annualized expected returns & covariance matrix (252 trading days)
    mu: list[float] = []
    for i in range(k):
        r = returns_mat[i][:t_len]
        mu.append((sum(r) / t_len) * 252.0)

    cov: list[list[float]] = [[0.0] * k for _ in range(k)]
    means_d = [sum(returns_mat[i][:t_len]) / t_len for i in range(k)]
    for i in range(k):
        for j in range(i, k):
            s = sum((returns_mat[i][t] - means_d[i]) * (returns_mat[j][t] - means_d[j]) for t in range(t_len))
            c_val = (s / max(1, t_len - 1)) * 252.0
            cov[i][j] = c_val
            cov[j][i] = c_val

    rf = 0.005  # 0.5% JPY risk-free rate

    def eval_weights(w: list[float]) -> tuple[float, float, float]:
        ret = sum(w[i] * mu[i] for i in range(k))
        var = 0.0
        for i in range(k):
            wi = w[i]
            for j in range(k):
                var += wi * w[j] * cov[i][j]
        vol = math.sqrt(max(var, 1e-12))
        sharpe = (ret - rf) / vol if vol > 0 else 0.0
        return ret, vol, sharpe

    # Current portfolio weights
    total_jpy = sum(h["amount_jpy"] for h in holdings)
    if total_jpy <= 0:
        total_jpy = 1_000_000.0
        cur_w = [1.0 / k] * k
    else:
        cur_w = [h["amount_jpy"] / total_jpy for h in holdings]

    cur_ret, cur_vol, cur_sharpe = eval_weights(cur_w)

    # Deterministic PRNG seeded by symbols so chart doesn't jitter wildly on repeat clicks
    rng = random.Random(hash(tuple(h["symbol"] for h in holdings)) & 0xFFFFFFFF)

    samples: list[dict[str, Any]] = []
    best_sharpe = (-1e9, cur_w, cur_ret, cur_vol)
    best_minvol = (1e9, cur_w, cur_ret, cur_vol)

    def _consider(w: list[float], record_sample: bool = True) -> None:
        nonlocal best_sharpe, best_minvol
        r, v, sh = eval_weights(w)
        if sh > best_sharpe[0]:
            best_sharpe = (sh, w, r, v)
        if v < best_minvol[0]:
            best_minvol = (v, w, r, v)
        if record_sample:
            samples.append({"vol": round(v * 100.0, 2), "ret": round(r * 100.0, 2), "sharpe": round(sh, 2)})

    # Include corners (100% single asset), equal weight, current weight, and 1,100 Dirichlet samples
    _consider(cur_w, record_sample=False)
    _consider([1.0 / k] * k)
    for i in range(k):
        corner = [1.0 if j == i else 0.0 for j in range(k)]
        _consider(corner)

    for idx_s in range(1100):
        # Mix concentrated (exp) and balanced (uniform) sampling to populate the entire frontier cleanly
        if idx_s % 3 == 0:
            raw = [(-math.log(max(rng.random(), 1e-9))) ** 1.4 for _ in range(k)]
        else:
            raw = [rng.random() ** 2.0 for _ in range(k)]
        s = sum(raw) or 1.0
        w = [x / s for x in raw]
        _consider(w, record_sample=(idx_s < 450))

    # Local hill-climbing refinement for Max Sharpe & Min Vol
    def _refine(start_w: list[float], objective: str) -> tuple[list[float], float, float, float]:
        w = list(start_w)
        r, v, sh = eval_weights(w)
        best_val = sh if objective == "sharpe" else -v
        for step in (0.05, 0.02, 0.008, 0.003):
            improved = True
            iters = 0
            while improved and iters < 30:
                improved = False
                iters += 1
                for i in range(k):
                    for j in range(k):
                        if i == j or w[j] < step:
                            continue
                        cand = list(w)
                        cand[i] += step
                        cand[j] -= step
                        cr, cv, csh = eval_weights(cand)
                        val = csh if objective == "sharpe" else -cv
                        if val > best_val + 1e-7:
                            w, r, v, sh, best_val = cand, cr, cv, csh, val
                            improved = True
        return w, r, v, sh

    ms_w, ms_ret, ms_vol, ms_sh = _refine(best_sharpe[1], "sharpe")
    mv_w, mv_ret, mv_vol, mv_sh = _refine(best_minvol[1], "minvol")

    # Build upper frontier envelope line from sampled + optimized points
    all_pts = samples + [
        {"vol": round(mv_vol * 100.0, 2), "ret": round(mv_ret * 100.0, 2), "sharpe": round(mv_sh, 2)},
        {"vol": round(ms_vol * 100.0, 2), "ret": round(ms_ret * 100.0, 2), "sharpe": round(ms_sh, 2)},
    ]
    all_pts.sort(key=lambda p: p["vol"])
    frontier_line: list[dict[str, float]] = []
    max_ret_so_far = -1e9
    for pt in all_pts:
        if pt["vol"] >= round(mv_vol * 100.0, 2) - 0.1 and pt["ret"] > max_ret_so_far:
            max_ret_so_far = pt["ret"]
            frontier_line.append({"vol": pt["vol"], "ret": pt["ret"]})

    # Currency & Market Breakdown
    breakdown_market: dict[str, float] = {}
    breakdown_currency: dict[str, float] = {"JPY": 0.0, "USD": 0.0}
    assets_out: list[dict[str, Any]] = []
    for i, h in enumerate(holdings):
        amt = h["amount_jpy"]
        mkt = h.get("market", "US")
        breakdown_market[mkt] = breakdown_market.get(mkt, 0.0) + amt
        cur_bucket = "JPY" if h["currency"] == "JPY" else "USD"
        breakdown_currency[cur_bucket] = breakdown_currency.get(cur_bucket, 0.0) + amt

        cur_pct = round(cur_w[i] * 100.0, 1)
        ms_pct = round(ms_w[i] * 100.0, 1)
        mv_pct = round(mv_w[i] * 100.0, 1)
        rebal_ms = round((ms_w[i] - cur_w[i]) * total_jpy)
        rebal_mv = round((mv_w[i] - cur_w[i]) * total_jpy)

        assets_out.append(
            {
                "symbol": h["symbol"],
                "name": h["name"],
                "market": mkt,
                "currency": h["currency"],
                "price": h["price"],
                "amount_jpy": round(amt),
                "current_pct": cur_pct,
                "max_sharpe_pct": ms_pct,
                "min_vol_pct": mv_pct,
                "rebalance_max_sharpe_jpy": rebal_ms,
                "rebalance_min_vol_jpy": rebal_mv,
                "ann_return_pct": round(mu[i] * 100.0, 1),
                "ann_vol_pct": round(math.sqrt(max(cov[i][i], 0.0)) * 100.0, 1),
            }
        )

    return {
        "total_jpy": round(total_jpy),
        "usdjpy": round(usdjpy, 2),
        "breakdown_market": {k_: round(v_ / total_jpy * 100.0, 1) for k_, v_ in breakdown_market.items()},
        "breakdown_currency": {k_: round(v_ / total_jpy * 100.0, 1) for k_, v_ in breakdown_currency.items()},
        "current": {
            "ret": round(cur_ret * 100.0, 2),
            "vol": round(cur_vol * 100.0, 2),
            "sharpe": round(cur_sharpe, 2),
        },
        "max_sharpe": {
            "ret": round(ms_ret * 100.0, 2),
            "vol": round(ms_vol * 100.0, 2),
            "sharpe": round(ms_sh, 2),
        },
        "min_vol": {
            "ret": round(mv_ret * 100.0, 2),
            "vol": round(mv_vol * 100.0, 2),
            "sharpe": round(mv_sh, 2),
        },
        "cloud": samples,
        "frontier": frontier_line,
        "assets": assets_out,
    }
