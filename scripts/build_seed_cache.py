"""Populate data/seed_cache.json with live Yahoo Finance snapshots for instant
initial display on Vercel cold starts and offline/rate-limit fallback.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from yahoo_client import MARKET_INDICES, RANKING_UNIVERSE, SEED_CACHE_PATH, client  # noqa: E402


def main() -> None:
    print("Building seed cache from live Yahoo Finance API...")
    seed: dict = {
        "generated_at": int(time.time()),
        "market_bar": {},
        "charts": {},
        "summaries": {},
        "news": {},
    }

    # 1. Market bar indices
    for cfg in MARKET_INDICES:
        sym = cfg["symbol"]
        try:
            ch = client.fetch_chart(sym, range_str="1y", interval="1d", force_refresh=True)
            ch.pop("_source", None)
            seed["charts"][sym] = ch
            seed["market_bar"][sym] = {
                "price": ch.get("price"),
                "change": ch.get("change", 0.0),
                "change_pct": ch.get("change_pct", 0.0),
            }
            print(f"  [index] {sym}: {ch.get('price')} ({ch.get('change_pct'):+.2f}%)")
        except Exception as e:
            print(f"  [index] {sym} FAILED: {e}")

    # 2. Ranking universe (chart 1y + summary)
    def fetch_stock(sym: str):
        ch = None
        sm = None
        nw = []
        try:
            ch = client.fetch_chart(sym, range_str="1y", interval="1d", force_refresh=True)
            ch.pop("_source", None)
        except Exception as e:
            print(f"  [chart] {sym} FAILED: {e}")
        try:
            sm = client.fetch_quote_summary(sym, force_refresh=True)
            sm.pop("_source", None)
        except Exception as e:
            print(f"  [summary] {sym} FAILED: {e}")
        if sym in ("7203.T", "AAPL", "NVDA", "6758.T", "BTC-USD"):
            try:
                nw = client.fetch_news(sym, force_refresh=True)[:5]
            except Exception:
                nw = []
        return sym, ch, sm, nw

    # Warm crumb first
    client._ensure_crumb(force=True)

    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = [pool.submit(fetch_stock, s) for s in RANKING_UNIVERSE]
        for fut in as_completed(futs):
            sym, ch, sm, nw = fut.result()
            if ch:
                seed["charts"][sym] = ch
            if sm and len(sm) > 2:
                seed["summaries"][sym] = sm
            if nw:
                seed["news"][sym] = nw
            print(f"  [stock] {sym}: chart={len(ch['candles']) if ch else 0} bars, summary={'ok' if sm else 'no'}")

    SEED_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEED_CACHE_PATH.write_text(json.dumps(seed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = SEED_CACHE_PATH.stat().st_size / 1024.0
    print(f"Saved {SEED_CACHE_PATH} ({size_kb:.1f} KB, {len(seed['charts'])} charts, {len(seed['summaries'])} summaries)")


if __name__ == "__main__":
    main()
