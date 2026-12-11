"""AlphaPulse FastAPI Backend — US & Japan Real-Time Stock Analysis Web App.
Compatible with both local `uvicorn server:app` and Vercel Serverless (`api/index.py`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analytics import (
    compute_comparison,
    compute_position_size,
    compute_technicals,
    compute_trade_guide,
    evaluate_stock,
    find_best_strategy,
    optimize_portfolio,
    run_backtest,
    score_for_ranking,
)
from yahoo_client import RANKING_UNIVERSE, client

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="AlphaPulse API",
    description="APIキー不要のリアルタイム日米株価分析Webアプリ",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ----------------------------------------------------------------------
# Request Models
# ----------------------------------------------------------------------
class CompareRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=2, max_length=6)
    range: str = Field(default="1y")


class BacktestRequest(BaseModel):
    symbol: str = Field(default="7203.T")
    range: str = Field(default="3y")
    strategy: str = Field(default="sma_cross")
    mode: str = Field(default="long_only")
    initial_capital: float = Field(default=1_000_000.0, gt=0)
    commission_pct: float = Field(default=0.1, ge=0, le=5.0)
    stop_loss_pct: float = Field(default=0.0, ge=0, le=50.0)
    take_profit_pct: float = Field(default=0.0, ge=0, le=200.0)
    custom_rules: dict[str, Any] | None = None


class HoldingItem(BaseModel):
    symbol: str
    amount_jpy: float | None = Field(default=None, ge=0)
    shares: float | None = Field(default=None, ge=0)


class PortfolioRequest(BaseModel):
    holdings: list[HoldingItem] = Field(..., min_length=2, max_length=15)
    range: str = Field(default="1y")


# ----------------------------------------------------------------------
# Static / PWA Routes
# ----------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def serve_index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"error": "Frontend not found"}, status_code=404)
    return FileResponse(str(index_path), media_type="text/html; charset=utf-8")


@app.get("/manifest.json", include_in_schema=False)
def serve_manifest():
    manifest_path = STATIC_DIR / "manifest.json"
    if not manifest_path.exists():
        return JSONResponse({"error": "Manifest not found"}, status_code=404)
    return FileResponse(str(manifest_path), media_type="application/manifest+json")


# ----------------------------------------------------------------------
# Core API Endpoints
# ----------------------------------------------------------------------
@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "app": "AlphaPulse",
        "timestamp": int(time.time()),
        "cache": client.cache.info(),
    }


@app.get("/api/market")
def api_market(refresh: int = Query(default=0)):
    return client.fetch_market_bar(force_refresh=bool(refresh))


@app.get("/api/search")
def api_search(q: str = Query(default=""), limit: int = Query(default=12, ge=1, le=25)):
    results = client.search_symbols(q, limit=limit)
    return {"query": q, "results": results}


def _build_stock_analysis(symbol: str, range_str: str = "1y", refresh: bool = False, include_news: bool = True) -> dict[str, Any]:
    sym = client.normalize_symbol(symbol)
    meta = client.get_symbol_meta(sym)

    # Fetch chart, summary, and news concurrently
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_chart = pool.submit(client.fetch_chart, sym, range_str, None, refresh)
        f_summary = pool.submit(client.fetch_quote_summary, sym, refresh)
        f_news = pool.submit(client.fetch_news, sym, refresh) if include_news else None

        try:
            chart = f_chart.result()
        except Exception as e:
            raise HTTPException(status_code=404, detail=f"銘柄「{sym}」のデータを取得できませんでした: {e}")

        try:
            summary = f_summary.result()
        except Exception:
            summary = {"symbol": sym, "_source": "empty"}

        news: list[dict[str, Any]] = []
        if f_news is not None:
            try:
                news = f_news.result()
            except Exception:
                news = []

    candles = chart.get("candles") or []
    technicals = compute_technicals(candles)
    eval_res = evaluate_stock(chart, summary, technicals, meta)

    display_name = meta.get("jp_name") or summary.get("short_name") or chart.get("short_name") or sym
    en_name = summary.get("long_name") or chart.get("long_name") or meta.get("en_name") or sym

    # 52W range helper
    hi52 = chart.get("fifty_two_week_high")
    lo52 = chart.get("fifty_two_week_low")
    if (hi52 is None or lo52 is None) and candles:
        recent = candles[-252:]
        hi52 = max(c["h"] for c in recent)
        lo52 = min(c["l"] for c in recent)

    price = chart.get("price") or (candles[-1]["c"] if candles else None)
    currency = chart.get("currency") or summary.get("currency") or ("JPY" if sym.endswith(".T") else "USD")
    usdjpy = 1.0 if currency == "JPY" else client.get_usdjpy_rate()
    trade_guide = compute_trade_guide(
        symbol=sym,
        candles=candles,
        price=price,
        currency=currency,
        summary=summary,
        technicals=technicals,
        usdjpy=usdjpy,
    )

    # Best performing trading rule (always evaluate on at least 1y of candles)
    bt_candles = candles
    bt_range = range_str
    if len(bt_candles) < 120:
        try:
            ch_1y = client.fetch_chart(sym, range_str="1y", force_refresh=False)
            if len(ch_1y.get("candles") or []) >= 40:
                bt_candles = ch_1y["candles"]
                bt_range = "1y"
        except Exception:
            pass
    best_strategy = find_best_strategy(bt_candles, range_label=bt_range)

    pos52 = None
    if price is not None and hi52 is not None and lo52 is not None and hi52 > lo52:
        pos52 = round(max(0.0, min(100.0, (price - lo52) / (hi52 - lo52) * 100.0)), 1)

    return {
        "symbol": sym,
        "name": display_name,
        "en_name": en_name,
        "market": meta.get("market", "JP" if sym.endswith(".T") else "US"),
        "asset_type": summary.get("quote_type") or meta.get("asset_type") or chart.get("instrument_type") or "EQUITY",
        "exchange": chart.get("exchange") or "",
        "sector": summary.get("sector") or "",
        "industry": summary.get("industry") or "",
        "currency": currency,
        "price": price,
        "prev_close": chart.get("prev_close"),
        "change": chart.get("change", 0.0),
        "change_pct": chart.get("change_pct", 0.0),
        "market_cap": summary.get("market_cap"),
        "fifty_two_week": {
            "high": round(float(hi52), 4) if hi52 is not None else None,
            "low": round(float(lo52), 4) if lo52 is not None else None,
            "position_pct": pos52,
        },
        "range": range_str,
        "verdict": eval_res["verdict"],
        "trade_guide": trade_guide,
        "best_strategy": best_strategy,
        "checks": eval_res["checks"],
        "candles": candles,
        "technicals": technicals,
        "financials": summary.get("yearly_financials") or [],
        "quarterly_surprises": summary.get("quarterly_surprises") or [],
        "fundamentals": {
            "trailing_pe": summary.get("trailing_pe"),
            "forward_pe": summary.get("forward_pe"),
            "price_to_book": summary.get("price_to_book"),
            "peg_ratio": summary.get("peg_ratio"),
            "roe_pct": summary.get("roe_pct"),
            "operating_margin_pct": summary.get("operating_margin_pct"),
            "profit_margin_pct": summary.get("profit_margin_pct"),
            "revenue_growth_pct": summary.get("revenue_growth_pct"),
            "earnings_growth_pct": summary.get("earnings_growth_pct"),
            "dividend_yield_pct": summary.get("dividend_yield_pct"),
            "payout_ratio_pct": summary.get("payout_ratio_pct"),
            "beta": summary.get("beta"),
            "target_mean_price": summary.get("target_mean_price"),
            "num_analysts": summary.get("num_analysts"),
            "recommendation_key": summary.get("recommendation_key"),
            "analyst_counts": summary.get("analyst_counts"),
            "next_earnings_date": summary.get("next_earnings_date"),
        },
        "news": news,
        "sources": {
            "chart": chart.get("_source", "live"),
            "summary": summary.get("_source", "live"),
        },
        "updated_at": int(time.time()),
    }


@app.get("/api/stock/{symbol:path}")
def api_stock(
    symbol: str,
    range: str = Query(default="1y"),
    refresh: int = Query(default=0),
):
    return _build_stock_analysis(symbol, range_str=range, refresh=bool(refresh), include_news=True)


def _snapshot_for_ranking(sym: str, force_refresh: bool = False) -> dict[str, Any] | None:
    """Fast ranking snapshot using 1y chart + summary (seed-accelerated for sub-second first load)."""
    cache_key = f"rank_snap:{sym}"
    if not force_refresh:
        cached = client.cache.get(cache_key, ttl_sec=300)
        if cached is not None:
            return cached

    try:
        # Use seed directly if present and no live cache yet? No — try cache/live with fast fallback!
        # For universe rankings, if not in memory/disk cache yet and seed exists, we can load seed first
        # when force_refresh is False ONLY if Yahoo is slow? Even better: fetch chart+summary concurrently
        # with cache-first; if seed exists and not refreshing, check seed only when live fails OR use seed
        # for instant cold start on Vercel if uncached!
        meta = client.get_symbol_meta(sym)

        # Smart cold-start acceleration for Vercel: if force_refresh=False and seed exists for this symbol,
        # use seed immediately if not in hot cache (user can tap "最新に更新" anytime for live refresh).
        chart = client.cache.get(f"chart:{sym}:1y:1d", ttl_sec=300)
        summary = client.cache.get(f"summary:{sym}", ttl_sec=600)

        if not force_refresh and chart is None:
            seed_ch = client.cache.get_seed("charts", sym)
            if seed_ch is not None:
                chart = {**client._slice_seed_chart(seed_ch, "1y"), "_source": "seed"}
        if not force_refresh and summary is None:
            seed_sm = client.cache.get_seed("summaries", sym)
            if seed_sm is not None:
                summary = {**seed_sm, "_source": "seed"}

        if chart is None:
            chart = client.fetch_chart(sym, range_str="1y", force_refresh=force_refresh)
        if summary is None:
            summary = client.fetch_quote_summary(sym, force_refresh=force_refresh)

        candles = chart.get("candles") or []
        tech = compute_technicals(candles)
        ev = evaluate_stock(chart, summary, tech, meta)

        price = chart.get("price") or (candles[-1]["c"] if candles else None)
        target = summary.get("target_mean_price")
        upside = round((target - price) / price * 100.0, 1) if (target and price and price > 0) else None
        pe = summary.get("forward_pe") or summary.get("trailing_pe")

        snap = {
            "symbol": sym,
            "name": meta.get("jp_name") or summary.get("short_name") or chart.get("short_name") or sym,
            "en_name": summary.get("short_name") or meta.get("en_name") or sym,
            "market": meta.get("market", "JP" if sym.endswith(".T") else "US"),
            "asset_type": summary.get("quote_type") or meta.get("asset_type") or "EQUITY",
            "currency": chart.get("currency") or ("JPY" if sym.endswith(".T") else "USD"),
            "price": price,
            "change_pct": chart.get("change_pct", 0.0),
            "score": ev["verdict"]["score"],
            "grade": ev["verdict"]["grade"],
            "verdict_label": ev["verdict"]["label"],
            "tone": ev["verdict"]["tone"],
            "headline": ev["verdict"]["headline"],
            "pe": round(float(pe), 1) if pe else None,
            "pbr": round(float(summary["price_to_book"]), 2) if summary.get("price_to_book") else None,
            "roe_pct": summary.get("roe_pct"),
            "operating_margin_pct": summary.get("operating_margin_pct"),
            "revenue_growth_pct": summary.get("revenue_growth_pct"),
            "dividend_yield_pct": summary.get("dividend_yield_pct"),
            "upside_pct": upside,
            "rsi14": tech["latest"].get("rsi14"),
            "source": chart.get("_source", "live"),
        }
        client.cache.set(cache_key, snap)
        return snap
    except Exception:
        return None


@app.get("/api/rankings")
def api_rankings(
    category: str = Query(default="overall"),
    symbols: str = Query(default=""),
    refresh: int = Query(default=0),
):
    force = bool(refresh)
    if category == "favorites":
        raw_syms = [client.normalize_symbol(s) for s in symbols.split(",") if s.strip()]
        target_syms = list(dict.fromkeys(raw_syms))[:20]
        if not target_syms:
            return {"category": "favorites", "items": [], "updated_at": int(time.time())}
    else:
        target_syms = list(RANKING_UNIVERSE)

    snaps: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_snapshot_for_ranking, s, force) for s in target_syms]
        for fut in as_completed(futs):
            res = fut.result()
            if res is not None:
                snaps.append(res)

    # Category filtering
    if category == "jp":
        snaps = [s for s in snaps if s["market"] == "JP"]
    elif category == "us":
        snaps = [s for s in snaps if s["market"] == "US"]
    elif category == "dividend_value":
        snaps = [s for s in snaps if s["asset_type"] == "EQUITY" and ((s.get("dividend_yield_pct") or 0) > 0 or (s.get("pe") and s["pe"] < 25))]
    elif category == "quality":
        snaps = [s for s in snaps if s["asset_type"] == "EQUITY" and (s.get("roe_pct") is not None or s.get("operating_margin_pct") is not None)]

    ranked: list[tuple[float, dict[str, Any]]] = []
    for item in snaps:
        sort_sc, badge, reason = score_for_ranking(item, category)
        ranked.append(
            (
                sort_sc,
                {
                    **item,
                    "category_score": round(sort_sc, 1),
                    "highlight_badge": badge,
                    "reason": reason,
                },
            )
        )

    ranked.sort(key=lambda x: -x[0])
    out = []
    for idx, (_, item) in enumerate(ranked, start=1):
        out.append({**item, "rank": idx})

    return {
        "category": category,
        "items": out,
        "updated_at": int(time.time()),
    }


@app.post("/api/compare")
def api_compare(req: CompareRequest):
    syms = list(dict.fromkeys(client.normalize_symbol(s) for s in req.symbols if s.strip()))
    if len(syms) < 2:
        raise HTTPException(status_code=400, detail="比較するには2銘柄以上を指定してください。")

    def _load(sym: str) -> dict[str, Any] | None:
        try:
            meta = client.get_symbol_meta(sym)
            chart = client.fetch_chart(sym, range_str=req.range)
            summary = client.fetch_quote_summary(sym)
            candles = chart.get("candles") or []
            if len(candles) < 5:
                return None
            tech = compute_technicals(candles)
            ev = evaluate_stock(chart, summary, tech, meta)
            pe = summary.get("forward_pe") or summary.get("trailing_pe")
            return {
                "symbol": sym,
                "name": meta.get("jp_name") or summary.get("short_name") or chart.get("short_name") or sym,
                "market": meta.get("market", "JP" if sym.endswith(".T") else "US"),
                "currency": chart.get("currency") or ("JPY" if sym.endswith(".T") else "USD"),
                "price": chart.get("price") or candles[-1]["c"],
                "candles": candles,
                "pe": round(float(pe), 1) if pe else None,
                "pbr": round(float(summary["price_to_book"]), 2) if summary.get("price_to_book") else None,
                "roe_pct": summary.get("roe_pct"),
                "dividend_yield_pct": summary.get("dividend_yield_pct"),
                "score": ev["verdict"]["score"],
            }
        except Exception:
            return None

    datasets: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=len(syms)) as pool:
        fut_map = {pool.submit(_load, s): s for s in syms}
        loaded: dict[str, dict[str, Any]] = {}
        for fut in as_completed(fut_map):
            res = fut.result()
            if res is not None:
                loaded[fut_map[fut]] = res
    for s in syms:
        if s in loaded:
            datasets.append(loaded[s])

    if len(datasets) < 2:
        raise HTTPException(status_code=400, detail="有効な価格データを2銘柄以上取得できませんでした。")

    return compute_comparison(datasets)


@app.get("/api/position-size")
def api_position_size(
    symbol: str = Query(default="7203.T"),
    capital: float = Query(default=1_000_000.0, gt=0),
    risk_pct: float = Query(default=2.0, gt=0.1, le=25.0),
    atr_mult: float = Query(default=2.0, gt=0.2, le=10.0),
    rr_ratio: float = Query(default=2.0, gt=0.2, le=10.0),
    stop_price: float | None = Query(default=None),
    fractional: bool = Query(default=False),
):
    sym = client.normalize_symbol(symbol)
    meta = client.get_symbol_meta(sym)
    try:
        chart = client.fetch_chart(sym, range_str="6mo")
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"銘柄「{sym}」の価格を取得できませんでした: {e}")

    candles = chart.get("candles") or []
    if len(candles) < 5:
        raise HTTPException(status_code=400, detail="ATR計算に十分な価格履歴がありません。")

    tech = compute_technicals(candles)
    price = float(chart.get("price") or candles[-1]["c"])
    atr14 = tech["latest"].get("atr14") or (price * 0.02)
    usdjpy = client.get_usdjpy_rate()
    name = meta.get("jp_name") or chart.get("short_name") or sym

    return compute_position_size(
        symbol=sym,
        name=name,
        price=price,
        currency=chart.get("currency") or ("JPY" if sym.endswith(".T") else "USD"),
        atr14=float(atr14),
        usdjpy=usdjpy,
        capital_jpy=capital,
        risk_pct=risk_pct,
        atr_mult=atr_mult,
        rr_ratio=rr_ratio,
        manual_stop_price=stop_price,
        allow_fractional=fractional,
    )


@app.post("/api/backtest")
def api_backtest(req: BacktestRequest):
    sym = client.normalize_symbol(req.symbol)
    meta = client.get_symbol_meta(sym)
    try:
        chart = client.fetch_chart(sym, range_str=req.range)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"銘柄「{sym}」の履歴データを取得できませんでした: {e}")

    candles = chart.get("candles") or []
    try:
        result = run_backtest(
            candles=candles,
            strategy=req.strategy,
            mode=req.mode,
            initial_capital=req.initial_capital,
            commission_pct=req.commission_pct,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
            custom_rules=req.custom_rules,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "symbol": sym,
        "name": meta.get("jp_name") or chart.get("short_name") or sym,
        "currency": chart.get("currency") or ("JPY" if sym.endswith(".T") else "USD"),
        "range": req.range,
        "strategy": req.strategy,
        "mode": req.mode,
        "initial_capital": req.initial_capital,
        **result,
    }


@app.post("/api/portfolio/optimize")
def api_portfolio_optimize(req: PortfolioRequest):
    usdjpy = client.get_usdjpy_rate()
    try:
        fx_chart = client.fetch_chart("JPY=X", range_str=req.range)
        fx_candles = fx_chart.get("candles") or []
    except Exception:
        fx_candles = []

    def _load_holding(item: HoldingItem) -> dict[str, Any] | None:
        sym = client.normalize_symbol(item.symbol)
        meta = client.get_symbol_meta(sym)
        try:
            chart = client.fetch_chart(sym, range_str=req.range)
            candles = chart.get("candles") or []
            if len(candles) < 15:
                return None
            price = float(chart.get("price") or candles[-1]["c"])
            currency = chart.get("currency") or ("JPY" if sym.endswith(".T") else "USD")
            fx = 1.0 if currency == "JPY" else usdjpy
            if item.amount_jpy is not None and item.amount_jpy > 0:
                amt_jpy = float(item.amount_jpy)
            elif item.shares is not None and item.shares > 0:
                amt_jpy = float(item.shares) * price * fx
            else:
                amt_jpy = 100_000.0
            return {
                "symbol": sym,
                "name": meta.get("jp_name") or chart.get("short_name") or sym,
                "market": meta.get("market", "JP" if sym.endswith(".T") else "US"),
                "currency": currency,
                "price": price,
                "amount_jpy": amt_jpy,
                "candles": candles,
            }
        except Exception:
            return None

    loaded: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(8, len(req.holdings))) as pool:
        futs = [pool.submit(_load_holding, h) for h in req.holdings]
        for fut in futs:
            res = fut.result()
            if res is not None:
                loaded.append(res)

    # Deduplicate symbols by summing amount_jpy
    dedup: dict[str, dict[str, Any]] = {}
    for h in loaded:
        if h["symbol"] in dedup:
            dedup[h["symbol"]]["amount_jpy"] += h["amount_jpy"]
        else:
            dedup[h["symbol"]] = h

    holdings_list = list(dedup.values())
    if len(holdings_list) < 2:
        raise HTTPException(status_code=400, detail="有効な銘柄データを2銘柄以上取得できませんでした。")

    try:
        return optimize_portfolio(holdings_list, usdjpy=usdjpy, fx_candles=fx_candles)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
