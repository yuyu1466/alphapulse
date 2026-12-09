# AlphaPulse — 日米株価リアルタイム分析 Webアプリ

APIキー不要の無料 Yahoo Finance API（`v8 chart` / `v10 quoteSummary` / `v1 search`）を使い、スマホブラウザから完全リアルタイム検索・診断・検証ができる日米株価分析Webアプリです。

## 主な特徴

- **APIキー不要・無料デプロイ対応**: FastAPI + Vercel Serverless 構成（`vercel.json` / `api/index.py`）でそのまま無料デプロイ可能
- **Vercel 読み取り専用環境セーフキャッシュ**: メモリキャッシュ → 書き込み可能ディレクトリ（`/tmp/alphapulse_cache` 自動フォールバック） → 同梱初期キャッシュ（`data/seed_cache.json`）の3層設計
- **PWA対応 & ダーク/ライトテーマ切替**: ヘッダーに日経平均・S&P500・USD/JPY・VIX の相場バーを常時表示
- **誰でも迷わない3タブ・スマホ最適化UI**:
  1. **銘柄診断**: 東証4桁コード・日本語企業名・米国株・ETF・BTCのリアルタイム検索、3秒でわかるひとこと総合判定、ローソク足＋移動平均チャート（一目均衡表・ボリンジャー・フィボナッチ・RSI/MACDは折りたたみ収納）、4つの基本チェック、業績推移、4四半期決算サプライズ、関連ニュース＆自動保存メモ
  2. **さがす・比較**: 目的別ワンタップランキング（総合おすすめ・割安高配当・稼ぐ力・売られすぎ反発・日本株・米国株・お気に入り）＋折りたたみの複数銘柄比較＆相関係数マップ
  3. **シミュレーション（1画面1機能切替式）**:
     - **いくら買う？**: ATRベースの資金管理・適正株数計算機（単元株・単元未満株・ドル円換算対応）
     - **売買ルール検証**: ワンタップ戦略＋折りたたみのカスタム複合条件（AND/OR）＆空売りドテン・両建てヘッジ対応バックテスト
     - **マイ資産最適化**: 円換算バランス＆マルコビッツ効率的フロンティア最適化・リバランス提案

## ディレクトリ構成

```text
.
├── api/index.py             # Vercel Serverless エントリーポイント
├── data/seed_cache.json     # 初期表示用キャッシュ（同梱）
├── scripts/build_seed_cache.py
├── static/
│   ├── index.html           # 3タブ SPA UI
│   ├── styles.css           # ダーク/ライト両対応デザインシステム
│   ├── charts.js            # HiDPI Canvas チャート描画
│   ├── app.js               # フロントエンドロジック
│   ├── manifest.json        # PWA マニフェスト
│   └── icon.svg             # アプリアイコン
├── analytics.py             # テクニカル指標・判定・バックテスト・フロンティア計算
├── yahoo_client.py          # Yahoo Finance API クライアント & 3層キャッシュ
├── server.py                # FastAPI アプリケーション
├── requirements.txt
└── vercel.json
```

## ローカル起動

```bash
pip install -r requirements.txt
uvicorn server:app --reload --port 8000
```

ブラウザで `http://localhost:8000` を開きます。

## Vercel へのデプロイ

1. このリポジトリを Vercel にインポート
2. Framework Preset は自動検出された `FastAPI` のまま Deploy（環境変数・APIキー不要）
3. `server.py` が FastAPI エントリーポイントとして自動配信されます

## 初期キャッシュの更新（任意）

```bash
python3 scripts/build_seed_cache.py
```

---
*※ 本アプリの分析結果・バックテスト・シミュレーションは情報提供を目的としたものであり、特定の金融商品の売買を推奨するものではありません。*
