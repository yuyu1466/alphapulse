"""Yahoo Finance API client (v8 chart / v10 quoteSummary / v1 search) with
Japanese ticker/name resolution and Vercel read-only safe 3-tier caching.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
from typing import Any
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = Path(__file__).resolve().parent
SEED_CACHE_PATH = BASE_DIR / "data" / "seed_cache.json"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)

YAHOO_HOSTS = [
    "https://query2.finance.yahoo.com",
    "https://query1.finance.yahoo.com",
]

QUOTE_SUMMARY_MODULES = (
    "price,summaryDetail,defaultKeyStatistics,financialData,"
    "earningsHistory,earningsTrend,incomeStatementHistory,"
    "recommendationTrend,calendarEvents,assetProfile,earnings"
)

MARKET_INDICES = [
    {"symbol": "^N225", "label": "日経平均", "short": "日経", "unit": "円", "decimals": 0},
    {"symbol": "^GSPC", "label": "S&P500", "short": "S&P500", "unit": "pt", "decimals": 1},
    {"symbol": "JPY=X", "label": "USD/JPY", "short": "ドル円", "unit": "円", "decimals": 2},
    {"symbol": "^VIX", "label": "VIX恐怖指数", "short": "VIX", "unit": "", "decimals": 2},
]

# Curated ranking universe (flagship JP + US + ETF + BTC)
RANKING_UNIVERSE: list[str] = [
    # Japan Stocks (12)
    "7203.T",  # Toyota
    "6758.T",  # Sony
    "8306.T",  # MUFG
    "8058.T",  # Mitsubishi Corp
    "8035.T",  # Tokyo Electron
    "7974.T",  # Nintendo
    "6501.T",  # Hitachi
    "9983.T",  # Fast Retailing
    "9432.T",  # NTT
    "2914.T",  # JT
    "6861.T",  # Keyence
    "8001.T",  # Itochu
    # US Stocks (10)
    "AAPL",
    "NVDA",
    "MSFT",
    "AMZN",
    "GOOGL",
    "META",
    "TSLA",
    "AVGO",
    "KO",
    "JPM",
    # ETF & Crypto (3)
    "VOO",
    "QQQ",
    "BTC-USD",
]

# Comprehensive Japanese/English stock, ETF, index & crypto search directory
# Format: (symbol, jp_name, en_name, market, asset_type, aliases)
STOCK_DIRECTORY: list[tuple[str, str, str, str, str, list[str]]] = [
    # --- Japanese Major Stocks ---
    ("7203.T", "トヨタ自動車", "Toyota Motor", "JP", "EQUITY", ["トヨタ", "とよた", "toyota", "7203"]),
    ("6758.T", "ソニーグループ", "Sony Group", "JP", "EQUITY", ["ソニー", "そにー", "sony", "6758"]),
    ("8306.T", "三菱UFJフィナンシャル・グループ", "Mitsubishi UFJ Financial", "JP", "EQUITY", ["三菱UFJ", "三菱ufj", "MUFG", "mufg", "みずほ", "銀行", "8306"]),
    ("8316.T", "三井住友フィナンシャルグループ", "Sumitomo Mitsui Financial", "JP", "EQUITY", ["三井住友", "SMBC", "smbc", "8316"]),
    ("8411.T", "みずほフィナンシャルグループ", "Mizuho Financial", "JP", "EQUITY", ["みずほ", "mizuho", "8411"]),
    ("8058.T", "三菱商事", "Mitsubishi Corp", "JP", "EQUITY", ["三菱商事", "商社", "mitsubishi", "8058"]),
    ("8031.T", "三井物産", "Mitsui & Co", "JP", "EQUITY", ["三井物産", "商社", "mitsui", "8031"]),
    ("8001.T", "伊藤忠商事", "Itochu Corp", "JP", "EQUITY", ["伊藤忠", "いとうちゅう", "itochu", "商社", "8001"]),
    ("8002.T", "丸紅", "Marubeni Corp", "JP", "EQUITY", ["丸紅", "まるべに", "marubeni", "8002"]),
    ("8053.T", "住友商事", "Sumitomo Corp", "JP", "EQUITY", ["住友商事", "sumitomo", "8053"]),
    ("8035.T", "東京エレクトロン", "Tokyo Electron", "JP", "EQUITY", ["東エレク", "東京エレク", "半導体", "tel", "8035"]),
    ("6857.T", "アドバンテスト", "Advantest", "JP", "EQUITY", ["アドバンテスト", "半導体", "advantest", "6857"]),
    ("6920.T", "レーザーテック", "Lasertec", "JP", "EQUITY", ["レーザーテック", "半導体", "lasertec", "6920"]),
    ("6146.T", "ディスコ", "Disco Corp", "JP", "EQUITY", ["ディスコ", "半導体", "disco", "6146"]),
    ("6861.T", "キーエンス", "Keyence", "JP", "EQUITY", ["キーエンス", "きーえんす", "keyence", "6861"]),
    ("6501.T", "日立製作所", "Hitachi", "JP", "EQUITY", ["日立", "ひたち", "hitachi", "6501"]),
    ("7011.T", "三菱重工業", "Mitsubishi Heavy Industries", "JP", "EQUITY", ["三菱重工", "重工", "防衛", "mhi", "7011"]),
    ("7012.T", "川崎重工業", "Kawasaki Heavy Industries", "JP", "EQUITY", ["川崎重工", "川重", "khi", "7012"]),
    ("7013.T", "IHI", "IHI Corp", "JP", "EQUITY", ["IHI", "ihi", "防衛", "7013"]),
    ("7974.T", "任天堂", "Nintendo", "JP", "EQUITY", ["任天堂", "にんてんどう", "ニンテンドー", "nintendo", "スイッチ", "7974"]),
    ("9697.T", "カプコン", "Capcom", "JP", "EQUITY", ["カプコン", "capcom", "9697"]),
    ("7832.T", "バンダイナムコHD", "Bandai Namco", "JP", "EQUITY", ["バンナム", "バンダイ", "bandai", "7832"]),
    ("8136.T", "サンリオ", "Sanrio", "JP", "EQUITY", ["サンリオ", "キティ", "sanrio", "8136"]),
    ("4661.T", "オリエンタルランド", "Oriental Land", "JP", "EQUITY", ["オリエンタルランド", "OLC", "ディズニー", "disney", "4661"]),
    ("9983.T", "ファーストリテイリング", "Fast Retailing", "JP", "EQUITY", ["ファストリ", "ユニクロ", "uniqlo", "9983"]),
    ("9984.T", "ソフトバンクグループ", "SoftBank Group", "JP", "EQUITY", ["ソフトバンクG", "SBG", "sbg", "そふとばんく", "9984"]),
    ("9434.T", "ソフトバンク", "SoftBank Corp", "JP", "EQUITY", ["ソフトバンク", "通信", "9434"]),
    ("9432.T", "日本電信電話 (NTT)", "NTT", "JP", "EQUITY", ["NTT", "ntt", "ドコモ", "通信", "9432"]),
    ("9433.T", "KDDI", "KDDI Corp", "JP", "EQUITY", ["KDDI", "kddi", "au", "通信", "9433"]),
    ("6098.T", "リクルートHD", "Recruit Holdings", "JP", "EQUITY", ["リクルート", "recruit", "6098"]),
    ("4063.T", "信越化学工業", "Shin-Etsu Chemical", "JP", "EQUITY", ["信越化学", "信越", "shin-etsu", "4063"]),
    ("6367.T", "ダイキン工業", "Daikin Industries", "JP", "EQUITY", ["ダイキン", "daikin", "6367"]),
    ("6594.T", "ニデック", "Nidec Corp", "JP", "EQUITY", ["ニデック", "日本電産", "nidec", "6594"]),
    ("6981.T", "村田製作所", "Murata Manufacturing", "JP", "EQUITY", ["村田", "村田製作所", "murata", "6981"]),
    ("6762.T", "TDK", "TDK Corp", "JP", "EQUITY", ["TDK", "tdk", "6762"]),
    ("7741.T", "HOYA", "HOYA Corp", "JP", "EQUITY", ["HOYA", "hoya", "ホヤ", "7741"]),
    ("4502.T", "武田薬品工業", "Takeda Pharmaceutical", "JP", "EQUITY", ["武田", "武田薬品", "takeda", "4502"]),
    ("4519.T", "中外製薬", "Chugai Pharmaceutical", "JP", "EQUITY", ["中外製薬", "中外", "chugai", "4519"]),
    ("4568.T", "第一三共", "Daiichi Sankyo", "JP", "EQUITY", ["第一三共", "daiichi", "4568"]),
    ("2914.T", "日本たばこ産業 (JT)", "Japan Tobacco", "JP", "EQUITY", ["JT", "jt", "たばこ", "高配当", "2914"]),
    ("7267.T", "本田技研工業 (ホンダ)", "Honda Motor", "JP", "EQUITY", ["ホンダ", "本田", "honda", "7267"]),
    ("7201.T", "日産自動車", "Nissan Motor", "JP", "EQUITY", ["日産", "ニッサン", "nissan", "7201"]),
    ("7269.T", "スズキ", "Suzuki Motor", "JP", "EQUITY", ["スズキ", "suzuki", "7269"]),
    ("6902.T", "デンソー", "Denso Corp", "JP", "EQUITY", ["デンソー", "denso", "6902"]),
    ("5108.T", "ブリヂストン", "Bridgestone", "JP", "EQUITY", ["ブリヂストン", "bridgestone", "5108"]),
    ("3382.T", "セブン＆アイ・HD", "Seven & i Holdings", "JP", "EQUITY", ["セブン", "セブンイレブン", "seven", "3382"]),
    ("8267.T", "イオン", "AEON Co", "JP", "EQUITY", ["イオン", "aeon", "8267"]),
    ("4755.T", "楽天グループ", "Rakuten Group", "JP", "EQUITY", ["楽天", "らくてん", "rakuten", "4755"]),
    ("4385.T", "メルカリ", "Mercari", "JP", "EQUITY", ["メルカリ", "mercari", "4385"]),
    ("4751.T", "サイバーエージェント", "CyberAgent", "JP", "EQUITY", ["サイバー", "サイバーエージェント", "abema", "4751"]),
    ("6701.T", "NEC", "NEC Corp", "JP", "EQUITY", ["NEC", "nec", "日本電気", "6701"]),
    ("6702.T", "富士通", "Fujitsu", "JP", "EQUITY", ["富士通", "ふじつう", "fujitsu", "6702"]),
    ("6752.T", "パナソニックHD", "Panasonic Holdings", "JP", "EQUITY", ["パナソニック", "panasonic", "6752"]),
    ("7751.T", "キヤノン", "Canon", "JP", "EQUITY", ["キヤノン", "キャノン", "canon", "7751"]),
    ("8766.T", "東京海上HD", "Tokio Marine", "JP", "EQUITY", ["東京海上", "保険", "tokio marine", "8766"]),
    ("8591.T", "オリックス", "ORIX Corp", "JP", "EQUITY", ["オリックス", "orix", "8591"]),
    ("8801.T", "三井不動産", "Mitsui Fudosan", "JP", "EQUITY", ["三井不動産", "不動産", "8801"]),
    ("9020.T", "JR東日本", "East Japan Railway", "JP", "EQUITY", ["JR東", "JR東日本", "東日本旅客鉄道", "9020"]),
    ("9022.T", "JR東海", "Central Japan Railway", "JP", "EQUITY", ["JR東海", "新幹線", "9022"]),
    ("9101.T", "日本郵船", "Nippon Yusen (NYK)", "JP", "EQUITY", ["日本郵船", "郵船", "海運", "nyk", "9101"]),
    ("9104.T", "商船三井", "Mitsui O.S.K. Lines", "JP", "EQUITY", ["商船三井", "海運", "mol", "9104"]),
    ("9201.T", "日本航空 (JAL)", "Japan Airlines", "JP", "EQUITY", ["JAL", "jal", "日本航空", "9201"]),
    ("9202.T", "ANAホールディングス", "ANA Holdings", "JP", "EQUITY", ["ANA", "ana", "全日空", "9202"]),
    ("1605.T", "INPEX", "INPEX Corp", "JP", "EQUITY", ["INPEX", "inpex", "インペックス", "石油", "1605"]),
    ("5401.T", "日本製鉄", "Nippon Steel", "JP", "EQUITY", ["日本製鉄", "日鉄", "鉄鋼", "5401"]),
    ("2802.T", "味の素", "Ajinomoto", "JP", "EQUITY", ["味の素", "ajinomoto", "2802"]),
    ("2502.T", "アサヒグループHD", "Asahi Group", "JP", "EQUITY", ["アサヒ", "ビール", "asahi", "2502"]),
    ("4911.T", "資生堂", "Shiseido", "JP", "EQUITY", ["資生堂", "shiseido", "4911"]),
    ("7532.T", "パン・パシフィック (ドンキ)", "Pan Pacific Intl", "JP", "EQUITY", ["ドンキ", "ドンキホーテ", "PPIH", "7532"]),
    ("9843.T", "ニトリHD", "Nitori Holdings", "JP", "EQUITY", ["ニトリ", "nitori", "9843"]),
    ("5803.T", "フジクラ", "Fujikura", "JP", "EQUITY", ["フジクラ", "電線", "fujikura", "5803"]),
    ("3697.T", "SHIFT", "SHIFT Inc", "JP", "EQUITY", ["SHIFT", "シフト", "3697"]),

    # --- US Major Stocks ---
    ("AAPL", "アップル", "Apple Inc.", "US", "EQUITY", ["アップル", "あっぷる", "apple", "iphone", "aapl"]),
    ("NVDA", "エヌビディア", "NVIDIA Corp.", "US", "EQUITY", ["エヌビディア", "えぬびでぃあ", "nvidia", "AI", "半導体", "nvda"]),
    ("MSFT", "マイクロソフト", "Microsoft Corp.", "US", "EQUITY", ["マイクロソフト", "microsoft", "msft"]),
    ("AMZN", "アマゾン", "Amazon.com Inc.", "US", "EQUITY", ["アマゾン", "あまぞん", "amazon", "amzn"]),
    ("GOOGL", "アルファベット (Google)", "Alphabet Inc.", "US", "EQUITY", ["グーグル", "アルファベット", "google", "alphabet", "googl", "goog"]),
    ("META", "メタ・プラットフォームズ", "Meta Platforms", "US", "EQUITY", ["メタ", "フェイスブック", "facebook", "meta"]),
    ("TSLA", "テスラ", "Tesla Inc.", "US", "EQUITY", ["テスラ", "てすら", "tesla", "tsla", "EV"]),
    ("AVGO", "ブロードコム", "Broadcom Inc.", "US", "EQUITY", ["ブロードコム", "broadcom", "半導体", "avgo"]),
    ("TSM", "TSMC (台湾積体電路)", "Taiwan Semiconductor", "US", "EQUITY", ["TSMC", "tsmc", "台湾セミコン", "半導体"]),
    ("AMD", "AMD", "Advanced Micro Devices", "US", "EQUITY", ["AMD", "amd", "エーエムディー", "半導体"]),
    ("INTC", "インテル", "Intel Corp.", "US", "EQUITY", ["インテル", "intel", "intc"]),
    ("PLTR", "パランティア", "Palantir Technologies", "US", "EQUITY", ["パランティア", "palantir", "pltr", "AI"]),
    ("NFLX", "ネットフリックス", "Netflix Inc.", "US", "EQUITY", ["ネトフリ", "ネットフリックス", "netflix", "nflx"]),
    ("ORCL", "オラクル", "Oracle Corp.", "US", "EQUITY", ["オラクル", "oracle", "orcl"]),
    ("CRM", "セールスフォース", "Salesforce Inc.", "US", "EQUITY", ["セールスフォース", "salesforce", "crm"]),
    ("BRK-B", "バークシャー・ハサウェイ", "Berkshire Hathaway B", "US", "EQUITY", ["バークシャー", "バフェット", "berkshire", "brk"]),
    ("LLY", "イーライリリー", "Eli Lilly and Co.", "US", "EQUITY", ["イーライリリー", "リリー", "lilly", "lly"]),
    ("JNJ", "ジョンソン・エンド・ジョンソン", "Johnson & Johnson", "US", "EQUITY", ["JNJ", "ジョンソン", "jnj"]),
    ("JPM", "JPモルガン・チェース", "JPMorgan Chase", "US", "EQUITY", ["JPモルガン", "jpmorgan", "jpm"]),
    ("V", "ビザ", "Visa Inc.", "US", "EQUITY", ["ビザ", "visa"]),
    ("MA", "マスターカード", "Mastercard Inc.", "US", "EQUITY", ["マスターカード", "mastercard"]),
    ("KO", "コカ・コーラ", "Coca-Cola Co.", "US", "EQUITY", ["コカコーラ", "コカ・コーラ", "coca", "ko", "高配当"]),
    ("PG", "プロクター・アンド・ギャンブル", "Procter & Gamble", "US", "EQUITY", ["P&G", "pg"]),
    ("MCD", "マクドナルド", "McDonald's Corp.", "US", "EQUITY", ["マクドナルド", "マック", "mcd"]),
    ("WMT", "ウォルマート", "Walmart Inc.", "US", "EQUITY", ["ウォルマート", "walmart", "wmt"]),
    ("COST", "コストコ", "Costco Wholesale", "US", "EQUITY", ["コストコ", "costco", "cost"]),
    ("DIS", "ウォルト・ディズニー", "Walt Disney Co.", "US", "EQUITY", ["ディズニー", "disney", "dis"]),
    ("XOM", "エクソンモービル", "Exxon Mobil", "US", "EQUITY", ["エクソン", "石油", "xom"]),
    ("COIN", "コインベース", "Coinbase Global", "US", "EQUITY", ["コインベース", "coinbase", "coin"]),
    ("ARM", "アーム・ホールディングス", "Arm Holdings", "US", "EQUITY", ["アーム", "arm"]),
    ("SMCI", "スーパーマイクロ", "Super Micro Computer", "US", "EQUITY", ["スーパーマイクロ", "smci"]),

    # --- ETFs (JP & US) ---
    ("VOO", "バンガード S&P500 ETF", "Vanguard S&P 500 ETF", "US", "ETF", ["VOO", "S&P500", "sp500", "エスアンドピー", "ETF"]),
    ("SPY", "SPDR S&P500 ETF", "SPDR S&P 500 ETF", "US", "ETF", ["SPY", "S&P500", "ETF"]),
    ("QQQ", "インベスコ QQQ (NASDAQ100)", "Invesco QQQ Trust", "US", "ETF", ["QQQ", "ナスダック", "NASDAQ", "nasdaq100", "ETF"]),
    ("VTI", "バンガード 全米株式 ETF", "Vanguard Total Stock Market", "US", "ETF", ["VTI", "全米", "ETF"]),
    ("VT", "バンガード 全世界株式 ETF", "Vanguard Total World Stock", "US", "ETF", ["VT", "全世界", "オルカン", "ETF"]),
    ("VYM", "バンガード 米国高配当株式 ETF", "Vanguard High Dividend Yield", "US", "ETF", ["VYM", "高配当ETF", "ETF"]),
    ("SCHD", "シュワブ 米国配当株式 ETF", "Schwab US Dividend Equity", "US", "ETF", ["SCHD", "高配当ETF", "ETF"]),
    ("HDV", "iシェアーズ 米国高配当株 ETF", "iShares Core High Dividend", "US", "ETF", ["HDV", "高配当ETF"]),
    ("SPYD", "SPDR S&P500 高配当株式 ETF", "SPDR Portfolio S&P 500 High Div", "US", "ETF", ["SPYD", "高配当ETF"]),
    ("TLT", "iシェアーズ 米国債20年超 ETF", "iShares 20+ Year Treasury Bond", "US", "ETF", ["TLT", "米国債", "債券"]),
    ("GLD", "SPDR ゴールド・シェア (金ETF)", "SPDR Gold Shares", "US", "ETF", ["GLD", "ゴールド", "金", "gold"]),
    ("SOXX", "iシェアーズ 半導体 ETF", "iShares Semiconductor ETF", "US", "ETF", ["SOXX", "半導体ETF"]),
    ("1306.T", "NEXT FUNDS TOPIX連動型ETF", "NF TOPIX ETF", "JP", "ETF", ["TOPIX", "トピックス", "1306", "ETF"]),
    ("1321.T", "NEXT FUNDS 日経225連動型ETF", "NF Nikkei 225 ETF", "JP", "ETF", ["日経225", "日経平均", "1321", "ETF"]),
    ("1489.T", "NEXT FUNDS 日経高配当株50 ETF", "NF Nikkei High Div 50 ETF", "JP", "ETF", ["日経高配当", "高配当ETF", "1489"]),
    ("2558.T", "MAXIS 米国株式(S&P500) ETF", "MAXIS US Equity S&P500", "JP", "ETF", ["2558", "S&P500", "東証S&P500"]),
    ("2559.T", "MAXIS 全世界株式(オール・カントリー)", "MAXIS All Country World", "JP", "ETF", ["2559", "オルカン", "オールカントリー", "全世界"]),
    ("1540.T", "純金上場信託 (現物国内保管型)", "Japan Physical Gold ETF", "JP", "ETF", ["1540", "純金", "金", "ゴールド"]),

    # --- Crypto ---
    ("BTC-USD", "ビットコイン (BTC)", "Bitcoin USD", "CRYPTO", "CRYPTOCURRENCY", ["BTC", "btc", "ビットコイン", "びっとこいん", "bitcoin", "暗号資産", "仮想通貨"]),
    ("ETH-USD", "イーサリアム (ETH)", "Ethereum USD", "CRYPTO", "CRYPTOCURRENCY", ["ETH", "eth", "イーサリアム", "ethereum", "仮想通貨"]),
    ("SOL-USD", "ソラナ (SOL)", "Solana USD", "CRYPTO", "CRYPTOCURRENCY", ["SOL", "sol", "ソラナ", "solana"]),
    ("XRP-USD", "リップル (XRP)", "XRP USD", "CRYPTO", "CRYPTOCURRENCY", ["XRP", "xrp", "リップル", "ripple"]),

    # --- Indices ---
    ("^N225", "日経平均株価", "Nikkei 225", "INDEX", "INDEX", ["日経平均", "日経", "nikkei", "N225"]),
    ("^GSPC", "S&P 500 指数", "S&P 500 Index", "INDEX", "INDEX", ["S&P500", "GSPC"]),
    ("^IXIC", "NASDAQ 総合指数", "NASDAQ Composite", "INDEX", "INDEX", ["NASDAQ", "ナスダック"]),
    ("^DJI", "NYダウ工業株30種", "Dow Jones Industrial Average", "INDEX", "INDEX", ["ダウ", "NYダウ", "DJI"]),
]

SYMBOL_META_MAP: dict[str, dict[str, Any]] = {
    row[0]: {
        "symbol": row[0],
        "jp_name": row[1],
        "en_name": row[2],
        "market": row[3],
        "asset_type": row[4],
        "aliases": row[5],
    }
    for row in STOCK_DIRECTORY
}

CRYPTO_SHORTHANDS = {
    "BTC": "BTC-USD",
    "ETH": "ETH-USD",
    "SOL": "SOL-USD",
    "XRP": "XRP-USD",
    "DOGE": "DOGE-USD",
    "ADA": "ADA-USD",
}


class SafeCache:
    """3-tier cache designed to work safely on Vercel's read-only filesystem:
    1. In-memory TTL cache
    2. Persistent file cache (local `.cache` if writable, else `/tmp/alphapulse_cache`)
    3. Bundled read-only seed cache (`data/seed_cache.json`)
    """

    def __init__(self, seed_path: Path = SEED_CACHE_PATH):
        self._mem: dict[str, tuple[float, Any]] = {}
        self._lock = threading.RLock()
        self.cache_dir: Path | None = self._resolve_writable_dir()
        self.seed_data: dict[str, Any] = self._load_seed(seed_path)

    def _resolve_writable_dir(self) -> Path | None:
        candidates: list[Path] = []
        env_dir = os.environ.get("ALPHAPULSE_CACHE_DIR")
        if env_dir:
            candidates.append(Path(env_dir))
        # On Vercel, VERCEL env var is set and /var/task is read-only; prefer /tmp first
        if os.environ.get("VERCEL"):
            candidates.append(Path("/tmp/alphapulse_cache"))
            candidates.append(Path(tempfile.gettempdir()) / "alphapulse_cache")
        else:
            candidates.append(BASE_DIR / ".cache" / "alphapulse")
            candidates.append(Path("/tmp/alphapulse_cache"))
            candidates.append(Path(tempfile.gettempdir()) / "alphapulse_cache")

        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                probe = path / ".write_probe"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                return path
            except OSError:
                continue
        return None

    def _load_seed(self, seed_path: Path) -> dict[str, Any]:
        if not seed_path.exists():
            return {}
        try:
            with seed_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _disk_path(self, key: str) -> Path | None:
        if self.cache_dir is None:
            return None
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / f"{digest}.json"

    def get(self, key: str, ttl_sec: int, allow_stale: bool = False) -> Any | None:
        now = time.time()
        with self._lock:
            item = self._mem.get(key)
            if item is not None:
                ts, val = item
                if allow_stale or (now - ts) <= ttl_sec:
                    return val

        p = self._disk_path(key)
        if p is not None and p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                ts = float(raw.get("ts", 0))
                val = raw.get("val")
                if allow_stale or (now - ts) <= ttl_sec:
                    with self._lock:
                        self._mem[key] = (ts, val)
                    return val
            except Exception:
                pass
        return None

    def set(self, key: str, val: Any) -> None:
        now = time.time()
        with self._lock:
            # Cap memory cache size to avoid unbounded growth
            if len(self._mem) > 600:
                oldest = sorted(self._mem.items(), key=lambda kv: kv[1][0])[:150]
                for k, _ in oldest:
                    self._mem.pop(k, None)
            self._mem[key] = (now, val)

        p = self._disk_path(key)
        if p is not None:
            try:
                tmp = p.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps({"ts": now, "val": val}, ensure_ascii=False),
                    encoding="utf-8",
                )
                tmp.replace(p)
            except OSError:
                pass

    def get_seed(self, section: str, key: str) -> Any | None:
        sec = self.seed_data.get(section)
        if isinstance(sec, dict):
            return sec.get(key)
        return None

    def info(self) -> dict[str, Any]:
        return {
            "cache_dir": str(self.cache_dir) if self.cache_dir else "memory-only",
            "is_tmp_fallback": bool(self.cache_dir and str(self.cache_dir).startswith("/tmp")),
            "memory_entries": len(self._mem),
            "seed_charts": len(self.seed_data.get("charts", {})),
            "seed_summaries": len(self.seed_data.get("summaries", {})),
            "seed_generated_at": self.seed_data.get("generated_at"),
        }


def _enable_ipv4_fallback() -> None:
    """Prefer IPv4 addresses when resolving Yahoo Finance hosts so IPv6-less
    containers don't hit Errno 101 Network is unreachable."""
    orig_getaddrinfo = socket.getaddrinfo

    def _getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        res = orig_getaddrinfo(host, port, family, type, proto, flags)
        if family == 0 and isinstance(host, str) and "yahoo.com" in host:
            v4 = [r for r in res if r[0] == socket.AF_INET]
            if v4:
                return v4
        return res

    socket.getaddrinfo = _getaddrinfo  # type: ignore[assignment]


_enable_ipv4_fallback()


class YahooFinanceClient:
    """API-key-free Yahoo Finance client (v8 chart, v10 quoteSummary, v1 search)."""

    def __init__(self, cache: SafeCache | None = None):
        self.cache = cache or SafeCache()
        self._cj = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._cj)
        )
        self._opener.addheaders = [
            ("User-Agent", USER_AGENT),
            ("Accept", "application/json,text/plain,*/*"),
            ("Accept-Language", "en-US,en;q=0.9,ja;q=0.8"),
        ]
        self._crumb: str = ""
        self._crumb_ts: float = 0.0
        self._crumb_lock = threading.Lock()

    def _ensure_crumb(self, force: bool = False) -> str:
        with self._crumb_lock:
            if not force and self._crumb and (time.time() - self._crumb_ts) < 1500:
                return self._crumb
            try:
                self._cj.clear()
                try:
                    self._opener.open("https://fc.yahoo.com", timeout=4)
                except Exception:
                    # fc.yahoo.com intentionally responds 404 while setting A3 cookie
                    pass
                for host in YAHOO_HOSTS:
                    try:
                        resp = self._opener.open(f"{host}/v1/test/getcrumb", timeout=5)
                        crumb = resp.read().decode("utf-8", errors="ignore").strip()
                        if crumb and "Too Many Requests" not in crumb and "<" not in crumb:
                            self._crumb = crumb
                            self._crumb_ts = time.time()
                            return self._crumb
                    except Exception:
                        continue
            except Exception:
                pass
            return self._crumb

    def _get_json(self, path_and_query: str, timeout: float = 7.0, use_crumb: bool = False) -> dict[str, Any]:
        last_err: Exception | None = None
        for attempt in range(2):
            crumb_suffix = ""
            if use_crumb:
                crumb = self._ensure_crumb(force=(attempt > 0))
                if crumb:
                    sep = "&" if "?" in path_and_query else "?"
                    crumb_suffix = f"{sep}crumb={urllib.parse.quote(crumb)}"

            for host in YAHOO_HOSTS:
                url = f"{host}{path_and_query}{crumb_suffix}"
                try:
                    resp = self._opener.open(url, timeout=timeout)
                    raw = resp.read().decode("utf-8", errors="ignore")
                    return json.loads(raw)
                except urllib.error.HTTPError as e:
                    last_err = e
                    if e.code in (401, 403) and use_crumb and attempt == 0:
                        break  # retry with fresh crumb
                    if e.code == 404:
                        raise
                except Exception as e:
                    last_err = e
                    continue
        if last_err:
            raise last_err
        raise RuntimeError("Yahoo Finance request failed")

    # ------------------------------------------------------------------
    # Symbol Normalization & Real-Time Search
    # ------------------------------------------------------------------
    def normalize_symbol(self, raw: str) -> str:
        text = unicodedata.normalize("NFKC", (raw or "").strip())
        if not text:
            return "7203.T"

        upper = text.upper()
        # Direct match in known symbols
        if upper in SYMBOL_META_MAP:
            return upper

        # Crypto shorthands
        if upper in CRYPTO_SHORTHANDS:
            return CRYPTO_SHORTHANDS[upper]

        # TSE 4-digit code or 2024+ alphanumeric TSE code (e.g. 7203, 130A, 215A)
        if re.fullmatch(r"\d{4}", upper) or re.fullmatch(r"\d{3}[A-Z]", upper):
            return f"{upper}.T"

        # Check Japanese / alias directory match
        q_lower = text.lower()
        for sym, jp_name, en_name, _, _, aliases in STOCK_DIRECTORY:
            if q_lower == jp_name.lower() or q_lower == en_name.lower():
                return sym
            for a in aliases:
                if q_lower == a.lower():
                    return sym

        # Substring match if non-ASCII (Japanese company name typed directly)
        if any(ord(ch) > 127 for ch in text):
            for sym, jp_name, en_name, _, _, aliases in STOCK_DIRECTORY:
                if q_lower in jp_name.lower() or any(q_lower in a.lower() for a in aliases):
                    return sym

        return upper

    def get_symbol_meta(self, symbol: str) -> dict[str, Any]:
        sym = self.normalize_symbol(symbol)
        if sym in SYMBOL_META_MAP:
            return dict(SYMBOL_META_MAP[sym])
        market = "JP" if sym.endswith(".T") else ("CRYPTO" if sym.endswith("-USD") else ("INDEX" if sym.startswith("^") else "US"))
        return {
            "symbol": sym,
            "jp_name": None,
            "en_name": sym,
            "market": market,
            "asset_type": "CRYPTOCURRENCY" if market == "CRYPTO" else "EQUITY",
            "aliases": [],
        }

    def search_symbols(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        text = unicodedata.normalize("NFKC", (query or "").strip())
        if not text:
            # Return popular quick-picks when query is empty
            picks = ["7203.T", "6758.T", "8306.T", "8035.T", "AAPL", "NVDA", "VOO", "BTC-USD"]
            return [
                {
                    "symbol": s,
                    "name": SYMBOL_META_MAP[s]["jp_name"],
                    "en_name": SYMBOL_META_MAP[s]["en_name"],
                    "market": SYMBOL_META_MAP[s]["market"],
                    "asset_type": SYMBOL_META_MAP[s]["asset_type"],
                    "source": "popular",
                }
                for s in picks
                if s in SYMBOL_META_MAP
            ]

        q_lower = text.lower()
        q_upper = text.upper()
        results: list[tuple[int, dict[str, Any]]] = []
        seen: set[str] = set()

        # 1. Local directory matching (instant, supports Japanese Kanji/Katakana/Hiragana/brand names)
        for sym, jp_name, en_name, market, asset_type, aliases in STOCK_DIRECTORY:
            score = 0
            sym_l = sym.lower()
            sym_base = sym_l.replace(".t", "")
            if q_lower == sym_l or q_lower == sym_base:
                score = 120
            elif any(q_lower == a.lower() for a in aliases):
                score = 110
            elif q_lower == jp_name.lower() or q_lower == en_name.lower():
                score = 105
            elif sym_l.startswith(q_lower) or sym_base.startswith(q_lower):
                score = 90
            elif jp_name.lower().startswith(q_lower) or en_name.lower().startswith(q_lower):
                score = 85
            elif any(a.lower().startswith(q_lower) for a in aliases):
                score = 80
            elif q_lower in jp_name.lower() or q_lower in en_name.lower() or any(q_lower in a.lower() for a in aliases):
                score = 65

            if score > 0 and sym not in seen:
                seen.add(sym)
                results.append(
                    (
                        score,
                        {
                            "symbol": sym,
                            "name": jp_name,
                            "en_name": en_name,
                            "market": market,
                            "asset_type": asset_type,
                            "source": "directory",
                        },
                    )
                )

        # 2. Direct TSE 4-digit / alphanumeric code candidate (even if not in directory!)
        tse_match = re.fullmatch(r"\d{4}", q_upper) or re.fullmatch(r"\d{3}[A-Z]", q_upper)
        if tse_match:
            tse_sym = f"{q_upper}.T"
            if tse_sym not in seen:
                seen.add(tse_sym)
                results.append(
                    (
                        115,
                        {
                            "symbol": tse_sym,
                            "name": f"東証 {q_upper}",
                            "en_name": tse_sym,
                            "market": "JP",
                            "asset_type": "EQUITY",
                            "source": "tse_auto",
                        },
                    )
                )

        # 3. Live Yahoo Finance v1 search (for ASCII queries — supports ANY ticker worldwide)
        is_ascii = all(ord(c) < 128 for c in text)
        yahoo_query = text if is_ascii else (results[0][1]["en_name"] if results else "")
        if yahoo_query:
            cache_key = f"search:{yahoo_query.lower()}"
            quotes = self.cache.get(cache_key, ttl_sec=300)
            if quotes is None:
                try:
                    data = self._get_json(
                        f"/v1/finance/search?q={urllib.parse.quote(yahoo_query)}&quotesCount=10&newsCount=0",
                        timeout=4.5,
                        use_crumb=False,
                    )
                    quotes = data.get("quotes", [])
                    self.cache.set(cache_key, quotes)
                except Exception:
                    quotes = []

            for q in quotes or []:
                sym = q.get("symbol")
                if not sym:
                    continue
                qtype = q.get("quoteType", "EQUITY")
                if qtype not in ("EQUITY", "ETF", "CRYPTOCURRENCY", "INDEX", "MUTUALFUND", "CURRENCY"):
                    continue
                if sym in seen:
                    # Enrich auto TSE entry with real name from Yahoo
                    for idx, (sc, item) in enumerate(results):
                        if item["symbol"] == sym and item["source"] == "tse_auto":
                            en = q.get("shortname") or q.get("longname") or sym
                            item["name"] = en
                            item["en_name"] = en
                            item["source"] = "yahoo"
                            results[idx] = (sc, item)
                    continue
                seen.add(sym)
                exch = q.get("exchDisp") or q.get("exchange") or ""
                market = "JP" if sym.endswith(".T") else ("CRYPTO" if qtype == "CRYPTOCURRENCY" else ("INDEX" if qtype == "INDEX" else "US"))
                en = q.get("shortname") or q.get("longname") or sym
                jp = SYMBOL_META_MAP.get(sym, {}).get("jp_name")
                sc = 95 if sym.upper() == q_upper or (tse_match and sym == f"{q_upper}.T") else 55
                results.append(
                    (
                        sc,
                        {
                            "symbol": sym,
                            "name": jp or en,
                            "en_name": en,
                            "market": market,
                            "exchange": exch,
                            "asset_type": qtype,
                            "source": "yahoo",
                        },
                    )
                )

        results.sort(key=lambda x: (-x[0], x[1]["symbol"]))
        return [item for _, item in results[:limit]]

    # ------------------------------------------------------------------
    # Yahoo Finance v8 Chart
    # ------------------------------------------------------------------
    def fetch_chart(
        self,
        symbol: str,
        range_str: str = "1y",
        interval: str | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        sym = self.normalize_symbol(symbol)
        valid_ranges = {"5d", "1mo", "3mo", "6mo", "1y", "2y", "3y", "5y", "max"}
        if range_str not in valid_ranges:
            range_str = "1y"
        if interval is None:
            interval = "1d" if range_str in {"5d", "1mo", "3mo", "6mo", "1y", "2y", "3y", "5y"} else "1wk"

        cache_key = f"chart:{sym}:{range_str}:{interval}"
        ttl = 90 if range_str in {"5d", "1mo"} else 240

        if not force_refresh:
            cached = self.cache.get(cache_key, ttl_sec=ttl)
            if cached is not None:
                return {**cached, "_source": "cache"}

        try:
            data = self._get_json(
                f"/v8/finance/chart/{urllib.parse.quote(sym)}?range={range_str}&interval={interval}&includePrePost=false",
                timeout=6.5,
                use_crumb=False,
            )
            chart_res = (data.get("chart") or {}).get("result")
            if not chart_res:
                raise ValueError(f"No chart data for {sym}")
            parsed = self._parse_chart_result(sym, chart_res[0])
            self.cache.set(cache_key, parsed)
            return {**parsed, "_source": "live"}
        except Exception:
            # Try stale cache first
            stale = self.cache.get(cache_key, ttl_sec=ttl, allow_stale=True)
            if stale is not None:
                return {**stale, "_source": "stale_cache"}
            # Fallback to bundled seed cache
            seed = self.cache.get_seed("charts", sym)
            if seed is not None:
                sliced = self._slice_seed_chart(seed, range_str)
                return {**sliced, "_source": "seed"}
            raise

    def _parse_chart_result(self, symbol: str, res: dict[str, Any]) -> dict[str, Any]:
        meta = res.get("meta") or {}
        timestamps = res.get("timestamp") or []
        quote = ((res.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        candles: list[dict[str, Any]] = []
        for i, ts in enumerate(timestamps):
            c = closes[i] if i < len(closes) else None
            if c is None:
                continue
            o = opens[i] if i < len(opens) and opens[i] is not None else c
            h = highs[i] if i < len(highs) and highs[i] is not None else max(o, c)
            l = lows[i] if i < len(lows) and lows[i] is not None else min(o, c)
            v = volumes[i] if i < len(volumes) and volumes[i] is not None else 0
            # Format YYYY-MM-DD in UTC (good for daily candles)
            date_str = time.strftime("%Y-%m-%d", time.gmtime(ts))
            candles.append(
                {
                    "t": int(ts),
                    "date": date_str,
                    "o": round(float(o), 4),
                    "h": round(float(h), 4),
                    "l": round(float(l), 4),
                    "c": round(float(c), 4),
                    "v": int(v),
                }
            )

        last_price = meta.get("regularMarketPrice")
        if last_price is None and candles:
            last_price = candles[-1]["c"]
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
        if len(candles) >= 2 and (prev_close is None or abs(float(last_price or 0) - float(prev_close)) > float(last_price or 1) * 0.5):
            # chartPreviousClose on 1y chart is the price 1 year ago; use penultimate candle for daily change
            prev_close = candles[-2]["c"]
        elif len(candles) >= 2:
            # Yahoo v8 chartPreviousClose on range>5d is start of range, NOT yesterday!
            # Always prefer meta.previousClose if present, else candles[-2]["c"]
            prev_close = meta.get("previousClose") or candles[-2]["c"]

        change = (float(last_price) - float(prev_close)) if (last_price is not None and prev_close) else 0.0
        change_pct = (change / float(prev_close) * 100.0) if prev_close else 0.0

        return {
            "symbol": symbol,
            "currency": meta.get("currency") or ("JPY" if symbol.endswith(".T") else "USD"),
            "exchange": meta.get("exchangeName") or meta.get("fullExchangeName") or "",
            "instrument_type": meta.get("instrumentType") or "",
            "short_name": meta.get("shortName") or meta.get("longName") or symbol,
            "long_name": meta.get("longName") or meta.get("shortName") or symbol,
            "price": round(float(last_price), 4) if last_price is not None else None,
            "prev_close": round(float(prev_close), 4) if prev_close is not None else None,
            "change": round(change, 4),
            "change_pct": round(change_pct, 2),
            "fifty_two_week_high": meta.get("fiftyTwoWeekHigh"),
            "fifty_two_week_low": meta.get("fiftyTwoWeekLow"),
            "regular_market_time": meta.get("regularMarketTime"),
            "candles": candles,
        }

    def _slice_seed_chart(self, seed: dict[str, Any], range_str: str) -> dict[str, Any]:
        days_map = {
            "5d": 5,
            "1mo": 22,
            "3mo": 66,
            "6mo": 130,
            "1y": 252,
            "2y": 504,
            "3y": 756,
            "5y": 1260,
            "max": 3000,
        }
        n = days_map.get(range_str, 252)
        candles = seed.get("candles") or []
        return {**seed, "candles": candles[-n:] if len(candles) > n else candles}

    # ------------------------------------------------------------------
    # Yahoo Finance v10 quoteSummary
    # ------------------------------------------------------------------
    def fetch_quote_summary(self, symbol: str, force_refresh: bool = False) -> dict[str, Any]:
        sym = self.normalize_symbol(symbol)
        cache_key = f"summary:{sym}"
        ttl = 600  # 10 min

        if not force_refresh:
            cached = self.cache.get(cache_key, ttl_sec=ttl)
            if cached is not None:
                return {**cached, "_source": "cache"}

        try:
            data = self._get_json(
                f"/v10/finance/quoteSummary/{urllib.parse.quote(sym)}?modules={QUOTE_SUMMARY_MODULES}",
                timeout=7.5,
                use_crumb=True,
            )
            res_list = (data.get("quoteSummary") or {}).get("result")
            if not res_list:
                raise ValueError(f"No quoteSummary for {sym}")
            parsed = self._parse_quote_summary(sym, res_list[0])
            self.cache.set(cache_key, parsed)
            return {**parsed, "_source": "live"}
        except Exception:
            stale = self.cache.get(cache_key, ttl_sec=ttl, allow_stale=True)
            if stale is not None:
                return {**stale, "_source": "stale_cache"}
            seed = self.cache.get_seed("summaries", sym)
            if seed is not None:
                return {**seed, "_source": "seed"}
            return {"symbol": sym, "_source": "empty"}

    @staticmethod
    def _raw(obj: Any, key: str, default: Any = None) -> Any:
        if not isinstance(obj, dict):
            return default
        val = obj.get(key)
        if isinstance(val, dict):
            return val.get("raw", default)
        return val if val is not None else default

    def _parse_quote_summary(self, symbol: str, res: dict[str, Any]) -> dict[str, Any]:
        price_m = res.get("price") or {}
        sd = res.get("summaryDetail") or {}
        ks = res.get("defaultKeyStatistics") or {}
        fd = res.get("financialData") or {}
        prof = res.get("assetProfile") or {}
        cal = res.get("calendarEvents") or {}
        eh = (res.get("earningsHistory") or {}).get("history") or []
        rec_trend = (res.get("recommendationTrend") or {}).get("trend") or []
        earnings_mod = res.get("earnings") or {}
        ish = (res.get("incomeStatementHistory") or {}).get("incomeStatementHistory") or []

        # Financials yearly (revenue & net income)
        yearly_financials: list[dict[str, Any]] = []
        raw_yearly = (earnings_mod.get("financialsChart") or {}).get("yearly") or []
        if raw_yearly:
            for item in raw_yearly:
                rev = self._raw(item, "revenue")
                earn = self._raw(item, "earnings")
                pm = (earn / rev * 100.0) if (rev and earn is not None and rev != 0) else None
                yearly_financials.append(
                    {
                        "year": str(item.get("date", "")),
                        "revenue": rev,
                        "earnings": earn,
                        "profit_margin": round(pm, 2) if pm is not None else None,
                    }
                )
        elif ish:
            for stmt in reversed(ish):
                end_date = (stmt.get("endDate") or {}).get("fmt", "")[:4]
                rev = self._raw(stmt, "totalRevenue")
                earn = self._raw(stmt, "netIncome")
                pm = (earn / rev * 100.0) if (rev and earn is not None and rev != 0) else None
                yearly_financials.append(
                    {
                        "year": end_date,
                        "revenue": rev,
                        "earnings": earn,
                        "profit_margin": round(pm, 2) if pm is not None else None,
                    }
                )

        # 4-Quarter Earnings Surprise
        quarters: list[dict[str, Any]] = []
        for q in eh[-4:]:
            actual = self._raw(q, "epsActual")
            est = self._raw(q, "epsEstimate")
            surp = self._raw(q, "surprisePercent")
            q_label = (q.get("quarter") or {}).get("fmt") or q.get("period") or ""
            quarters.append(
                {
                    "quarter": q_label,
                    "actual": round(float(actual), 3) if actual is not None else None,
                    "estimate": round(float(est), 3) if est is not None else None,
                    "surprise_pct": round(float(surp) * 100.0, 2) if surp is not None else None,
                    "beat": (actual >= est) if (actual is not None and est is not None) else None,
                }
            )

        # Next earnings date
        next_earnings_date = None
        e_dates = ((cal.get("earnings") or {}).get("earningsDate") or [])
        if e_dates and isinstance(e_dates[0], dict):
            next_earnings_date = e_dates[0].get("fmt")

        # Analyst recommendation breakdown (current month)
        analyst_counts = None
        if rec_trend:
            cur = rec_trend[0]
            analyst_counts = {
                "strong_buy": int(cur.get("strongBuy", 0) or 0),
                "buy": int(cur.get("buy", 0) or 0),
                "hold": int(cur.get("hold", 0) or 0),
                "sell": int(cur.get("sell", 0) or 0),
                "strong_sell": int(cur.get("strongSell", 0) or 0),
            }

        # Normalize dividend yield (Yahoo sometimes returns 0.025 -> 2.5%, sometimes trailingAnnualDividendYield)
        div_yield = self._raw(sd, "dividendYield")
        if div_yield is None:
            div_yield = self._raw(sd, "trailingAnnualDividendYield")
        if div_yield is None:
            div_yield = self._raw(sd, "yield")
        # Yahoo v10 summaryDetail.dividendYield is usually a ratio (0.025 = 2.5%), but occasionally > 1 for some endpoints
        if div_yield is not None and div_yield <= 0.5:
            div_yield_pct = round(float(div_yield) * 100.0, 2)
        elif div_yield is not None:
            div_yield_pct = round(float(div_yield), 2)
        else:
            div_yield_pct = None

        def _pct(val: Any) -> float | None:
            if val is None:
                return None
            return round(float(val) * 100.0, 2)

        return {
            "symbol": symbol,
            "short_name": price_m.get("shortName") or price_m.get("longName") or symbol,
            "long_name": price_m.get("longName") or price_m.get("shortName") or symbol,
            "quote_type": price_m.get("quoteType") or "",
            "currency": price_m.get("currency") or sd.get("currency") or ("JPY" if symbol.endswith(".T") else "USD"),
            "sector": prof.get("sector") or "",
            "industry": prof.get("industry") or "",
            "market_cap": self._raw(price_m, "marketCap") or self._raw(sd, "marketCap"),
            "trailing_pe": self._raw(sd, "trailingPE"),
            "forward_pe": self._raw(sd, "forwardPE") or self._raw(ks, "forwardPE"),
            "price_to_book": self._raw(ks, "priceToBook"),
            "peg_ratio": self._raw(ks, "pegRatio"),
            "trailing_eps": self._raw(ks, "trailingEps"),
            "forward_eps": self._raw(ks, "forwardEps"),
            "roe_pct": _pct(self._raw(fd, "returnOnEquity")),
            "roa_pct": _pct(self._raw(fd, "returnOnAssets")),
            "operating_margin_pct": _pct(self._raw(fd, "operatingMargins")),
            "profit_margin_pct": _pct(self._raw(fd, "profitMargins")),
            "revenue_growth_pct": _pct(self._raw(fd, "revenueGrowth")),
            "earnings_growth_pct": _pct(self._raw(fd, "earningsGrowth")),
            "debt_to_equity": self._raw(fd, "debtToEquity"),
            "current_ratio": self._raw(fd, "currentRatio"),
            "free_cashflow": self._raw(fd, "freeCashflow"),
            "dividend_yield_pct": div_yield_pct,
            "payout_ratio_pct": _pct(self._raw(sd, "payoutRatio")),
            "beta": self._raw(sd, "beta") or self._raw(ks, "beta"),
            "target_mean_price": self._raw(fd, "targetMeanPrice"),
            "target_high_price": self._raw(fd, "targetHighPrice"),
            "target_low_price": self._raw(fd, "targetLowPrice"),
            "num_analysts": self._raw(fd, "numberOfAnalystOpinions"),
            "recommendation_key": fd.get("recommendationKey") or "",
            "analyst_counts": analyst_counts,
            "next_earnings_date": next_earnings_date,
            "yearly_financials": yearly_financials,
            "quarterly_surprises": quarters,
        }

    # ------------------------------------------------------------------
    # Yahoo Finance v1 News
    # ------------------------------------------------------------------
    def fetch_news(self, symbol: str, force_refresh: bool = False) -> list[dict[str, Any]]:
        sym = self.normalize_symbol(symbol)
        cache_key = f"news:{sym}"
        ttl = 300
        if not force_refresh:
            cached = self.cache.get(cache_key, ttl_sec=ttl)
            if cached is not None:
                return cached

        # Use clean query for Yahoo news
        meta = self.get_symbol_meta(sym)
        q = sym if not sym.endswith(".T") else (meta.get("en_name") or sym)
        try:
            data = self._get_json(
                f"/v1/finance/search?q={urllib.parse.quote(q)}&quotesCount=0&newsCount=8",
                timeout=4.5,
                use_crumb=False,
            )
            items = []
            for n in data.get("news") or []:
                items.append(
                    {
                        "title": n.get("title") or "",
                        "publisher": n.get("publisher") or "Yahoo Finance",
                        "link": n.get("link") or "",
                        "published_at": n.get("providerPublishTime"),
                    }
                )
            self.cache.set(cache_key, items)
            return items
        except Exception:
            seed = self.cache.get_seed("news", sym)
            return seed if isinstance(seed, list) else []

    # ------------------------------------------------------------------
    # Market Header Bar & USD/JPY
    # ------------------------------------------------------------------
    def fetch_market_bar(self, force_refresh: bool = False) -> dict[str, Any]:
        cache_key = "market_bar:v1"
        ttl = 60
        if not force_refresh:
            cached = self.cache.get(cache_key, ttl_sec=ttl)
            if cached is not None:
                return cached

        def _fetch_one(cfg: dict[str, Any]) -> dict[str, Any]:
            sym = cfg["symbol"]
            try:
                ch = self.fetch_chart(sym, range_str="5d", interval="1d", force_refresh=force_refresh)
                return {
                    **cfg,
                    "price": ch.get("price"),
                    "change": ch.get("change", 0.0),
                    "change_pct": ch.get("change_pct", 0.0),
                    "source": ch.get("_source", "live"),
                }
            except Exception:
                seed_bar = self.cache.get_seed("market_bar", sym) or {}
                return {
                    **cfg,
                    "price": seed_bar.get("price"),
                    "change": seed_bar.get("change", 0.0),
                    "change_pct": seed_bar.get("change_pct", 0.0),
                    "source": "seed",
                }

        results: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            fut_map = {pool.submit(_fetch_one, cfg): cfg["symbol"] for cfg in MARKET_INDICES}
            for fut in as_completed(fut_map):
                sym = fut_map[fut]
                results[sym] = fut.result()

        ordered = [results[cfg["symbol"]] for cfg in MARKET_INDICES]
        payload = {"indices": ordered, "updated_at": int(time.time())}
        self.cache.set(cache_key, payload)
        return payload

    def get_usdjpy_rate(self) -> float:
        bar = self.fetch_market_bar()
        for item in bar.get("indices", []):
            if item["symbol"] == "JPY=X" and item.get("price"):
                return float(item["price"])
        return 152.0


# Shared singleton client
client = YahooFinanceClient()
