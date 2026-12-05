---
layout: default
title: "Downtrend Duration Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 11
lang_peer: /en/skills/downtrend-duration-analyzer/
permalink: /ja/skills/downtrend-duration-analyzer/
generated: false
---

# Downtrend Duration Analyzer
{: .no_toc }

過去の下落局面を peak-to-trough で抽出し、セクター別・時価総額別に「典型的な調整期間」を可視化するスキルです。押し目戦略や平均回帰戦略の保有期間設計に使います。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/downtrend-duration-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/downtrend-duration-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

Downtrend Duration Analyzer は、銘柄の過去データから下落期間を抽出し、調整が何営業日続きやすいかを統計的に確認するための分析スキルです。

確認できること:

- 過去の下落期間の中央値、平均、パーセンタイル
- セクター別の調整期間の違い
- 大型株、中型株、小型株など時価総額別の違い
- 短期 pullback と長期 downtrend の分布
- HTML ヒストグラムによる視覚的な確認

---

## 2. 使う場面

- 「このセクターの調整は通常どれくらい続くか」を知りたい
- 押し目買い・平均回帰戦略の timeout を決めたい
- 下落中の銘柄を何日待つべきか、過去分布から確認したい
- セクターや時価総額ごとの correction behavior を比較したい
- 保有期間や損切りまでの猶予を現実的に設計したい

---

## 3. 前提条件

- Python 3.9+
- 過去 OHLC データ
- FMP API キーが必須です。環境変数 `FMP_API_KEY` か `--api-key` で指定します。銘柄ユニバースは company screener から取得しますが、無料の FMP プランには含まれません（HTTP 402/403）。含むプランが必要です（[FMP プラン]({{ '/ja/getting-started/' | relative_url }}#fmp-plans) を参照）
- 必要なパッケージ: `requests`、`pandas`、`numpy`

このスキルは将来の反発を予測するものではありません。過去の調整期間の分布を使って、期待値と時間軸を現実的にするための補助ツールです。

---

FMP の取得は生成クライアントに統一し、`/stable/company-screener` と
`/stable/historical-price-eod/full` を使います。旧 v3 へのフォールバックは廃止したため、
stable を利用できる契約が必要です。銘柄フィルターと指定した履歴期間は維持し、価格配列を
日付の昇順に並べます。行数による切り詰めや欠損価格の補完は行いません。不正な履歴は診断を
表示してスキップし、空の履歴は空のまま扱います。1回の実行で同じ HTTP セッションを使い、
終了時に閉じます。共有 transport は0.3秒間隔で呼び出し、HTTP 429 では60秒後に1回、
不正な JSON では1回だけ再試行します。エラー内の API キーはマスクします。

レポートには共通の `evaluation_coverage` ブロック（#711）を出力します。ピーク/トラフの
ウィンドウに足りる本数の履歴があれば評価済みです。空または短い履歴は
`insufficient_history`、失敗は `rate_limited`・`plan_gated`・`provider_error`・
`invalid_data` として数えます。履歴取得で2回目の HTTP 429（日次上限）または
HTTP 401/402/403 を受けるとその銘柄で実行を止め、以降の銘柄は `not_requested` に
なります。その時点で評価済みが0件ならレポートを書かずに終了コード1、それ以外は verdict
`partial` のレポートを書きます。その他の失敗は数えたうえで続行します。統計より先に verdict を
確認してください。終了コード0はレポートを書いたことを示し、全銘柄を評価できたことは示しません。

`--peak-window` と `--trough-window` はそれぞれ候補日の両側の営業日数を独立に指定し、
正の整数である必要があります。評価には `2 * max(peak_window, trough_window) + 1` 本以上の
履歴が必要です。#956 の修正前に両ウィンドウを異なる値で実行した場合は、トラフにもピークの
値が使われていたため、HTML の再生成だけでなく分析自体を再実行してください。

## 4. クイックスタート

```bash
python3 skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py \
  --sector "Technology" \
  --lookback-years 5 \
  --output-dir reports/
```

HTML 可視化を作る場合:

```bash
python3 skills/downtrend-duration-analyzer/scripts/generate_histogram_html.py \
  --input reports/downtrend_analysis_*.json \
  --output-dir reports/
```

---

## 5. ワークフロー

1. 対象ユニバースと期間を決める
2. 過去 OHLC データから局所的な peak と trough を抽出する
3. 各 downtrend の期間と下落率を計算する
4. セクター、時価総額、深さなどで集計する
5. JSON、Markdown、HTML ヒストグラムを確認する

ワークフローでFMPから再取得する場合も、次のコマンドを使います。実行には `FMP_API_KEY` が必要です。

```bash
python3 skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py \
  --sector "Technology" \
  --lookback-years 5 \
  --output-dir reports/
```

短い調整、標準的なセクターローテーション、長期のトレンド転換を混同しないよう、期間と下落率をセットで見ます。

---

## 6. 出力の読み方

| 指標 | 見るポイント |
|---|---|
| median duration | 一般的な調整期間の目安 |
| 75th / 90th percentile | 長引いた場合の上限感 |
| depth pct | 期間だけでなく下落幅も確認 |
| sector split | セクターごとの違い |
| market cap split | 小型株と大型株の調整速度の差 |

HTML のヒストグラムでは、分布の山が短期に偏っているのか、長期に裾が伸びているのかを確認します。

---

## 7. 注意点

- 過去の分布は将来の反発日を保証しません。
- bear market と通常の pullback は同じ分布で扱わないよう注意します。
- サンプル数が少ないセクターや時価総額帯の結論は弱く扱います。
- 売買判断には `market-regime-daily`、`technical-analyst`、`position-sizer` と組み合わせて使います。
