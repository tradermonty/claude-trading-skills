---
layout: default
title: "Earnings Trade Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 16
lang_peer: /en/skills/earnings-trade-analyzer/
permalink: /ja/skills/earnings-trade-analyzer/
---

# Earnings Trade Analyzer
{: .no_toc }

5ファクタースコアリングシステム（ギャップサイズ、決算前トレンド、出来高トレンド、MA200ポジション、MA50ポジション）を使用して、直近の決算後銘柄を分析します。各銘柄を0〜100でスコアリングし、A/B/C/Dグレードを付与します。ユーザーが決算トレード分析、決算後モメンタムスクリーニング、決算ギャップスコアリング、または最良の直近決算リアクションの検索を求めた場合に使用します。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/earnings-trade-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/earnings-trade-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

決算後の5ファクタースコアリングによるトレード分析スキルです。直近の決算発表後の株価リアクションを、ギャップサイズ、決算前のトレンド、出来高トレンド、200日移動平均線との位置関係、50日移動平均線との位置関係の5つの要素で総合的に評価します。

---

## 2. 使用タイミング

- ユーザーが決算後のトレード分析や決算ギャップスクリーニングを求めた場合
- ユーザーが最良の直近決算リアクションを見つけたい場合
- ユーザーが決算モメンタムのスコアリングやグレーディングを要求した場合
- ユーザーが決算後アキュムレーションデー（PEAD）の候補について質問した場合

---

## 3. 前提条件

- FMP APIキー（`FMP_API_KEY` 環境変数を設定するか `--api-key` を渡す）
- `--max-api-calls` は1回の実行で送信できるリクエスト数の上限（既定200回）。FMPの契約上の利用枠とは別に適用されます。
- より大きなルックバック期間やフルスクリーニングには有料枠を推奨

---

## 4. クイックスタート

```bash
# デフォルト: 2日間のルックバック、トップ20の結果
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py \
  --output-dir reports/

# カスタムパラメータ（エントリー品質フィルター付き）
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py \
  --lookback-days 3 --top 10 --max-api-calls 200 \
  --apply-entry-filter --output-dir reports/
```

### 決算カレンダーの対象期間を指定する

`--as-of YYYY-MM-DD` で検索期間の終了日を指定します。省略時はニューヨーク時間（`America/New_York`）の当日です。既定の `--lookback-days 2` では基準日とその前の2暦日、合計3日分を検索します。9月15日だけを調べる場合は次のように指定します。

この例はFMPに接続します。時刻付きの値、月日がゼロ埋めされていない日付、存在しない日付を指定すると、APIを呼ぶ前に終了コード2を返します。

<!-- exec: api -->
```bash
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py \
  --as-of 2026-09-15 --lookback-days 0 --output-dir reports/
```

日付で固定できるのは決算カレンダーの検索期間だけです。企業情報や株価には後から判明した情報が含まれることがあります。過去の検証には当時取得できたデータを別途用意してください。

---

## 5. ワークフロー

### ステップ1: Earnings Trade Analyzerの実行

分析スクリプトを実行します：

```bash
# デフォルト: 当日とその前の2暦日の決算、上位20件
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py --output-dir reports/

# カスタムのルックバックと時価総額フィルター
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py \
  --lookback-days 5 \
  --min-market-cap 1000000000 \
  --top 30 \
  --output-dir reports/

# エントリー品質フィルター付き
python3 skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py \
  --apply-entry-filter \
  --output-dir reports/
```

候補が残っていても、リクエスト上限に達して1銘柄も株価で判定できない場合は、
標準エラーに `ZERO_RESULT_REASON=history_budget_exhausted` を出力し、
レポートを作成せず終了コード1を返します。最初の株価取得で再試行できない場合も同様です。
最後の1回で株価を取得でき、ギャップ条件で全銘柄が除外された場合は正常終了します。

### ステップ2: 結果のレビュー

JSONの `evaluation_coverage` またはMarkdownの「評価済み銘柄数 / 全銘柄数」を確認します。
分母は、絞り込みやAPI予算による件数制限を適用する前の決算カレンダーにある銘柄の重複を除いた数です。
実測値に基づいて条件から外れた銘柄は評価済みに含めます。株価履歴や判定に必要な指標が
不足した銘柄は含めません。`partial` または `not_evaluable` で候補が0件の場合は
**判定不能** です。ランキングに入った銘柄も、代替スコアを使った指標がないか
`evaluation_unavailable` で確認してください。

1. 生成されたJSONおよびマークダウンレポートを読む
2. スコアリングの解釈コンテキストとして `references/scoring_methodology.md` を読み込む
3. アクション可能なセットアップとしてグレードAおよびBの銘柄に注目

### ステップ3: 分析の提示

各トップ候補について以下を提示：
- 総合スコアとレターグレード（A/B/C/D）
- 決算ギャップのサイズと方向
- 決算前20日間のトレンド
- 出来高比率（20日平均 vs 60日平均）
- 200日および50日移動平均線との相対位置
- 最弱および最強のスコアリングコンポーネント

### ステップ4: アクション可能なガイダンスの提供

グレードに基づく判断：
- **グレードA (85+):** 機関投資家のアキュムレーションを伴う強い決算リアクション - エントリーを検討
- **グレードB (70-84):** 監視に値する良好な決算リアクション - 押し目または確認を待つ
- **グレードC (55-69):** 混在するシグナル - 注意を払い、追加分析が必要
- **グレードD (<55):** 弱いセットアップ - 回避するか、より良い条件を待つ

---

## 6. リソース

**リファレンス:**

- `skills/earnings-trade-analyzer/references/scoring_methodology.md`

**スクリプト:**

- `skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py`
- `skills/earnings-trade-analyzer/scripts/evaluation_coverage.py`
- `skills/earnings-trade-analyzer/scripts/fmp_client.py`
- `skills/earnings-trade-analyzer/scripts/report_generator.py`
- `skills/earnings-trade-analyzer/scripts/scorer.py`
