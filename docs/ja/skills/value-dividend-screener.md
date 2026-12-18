---
layout: default
title: "Value Dividend Screener"
grand_parent: 日本語
parent: スキルガイド
nav_order: 44
lang_peer: /en/skills/value-dividend-screener/
permalink: /ja/skills/value-dividend-screener/
---

# Value Dividend Screener
{: .no_toc }

バリュー特性（PER 20倍以下、PBR 2倍以下）、魅力的な利回り（3%以上）、安定した成長（配当/売上/EPSが3年間上昇トレンド）を組み合わせて、高品質な配当銘柄をスクリーニングするスキルです。FINVIZ Elite APIによる効率的なプレフィルタリングとFMP APIによる詳細分析の2段階スクリーニングに対応。配当株スクリーニング、インカムポートフォリオのアイデア、ファンダメンタルズの優れたバリュー銘柄の検索時に使用します。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">FINVIZ任意</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/value-dividend-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/value-dividend-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

**価格履歴の品質:** RSIによる選別には、取得した終値が20件以上必要です。
全終値が有限の正の数値であることを確認し、欠損・不正値がある候補は
`RSI unavailable` と標準エラーに表示して除外します。正常な候補の処理は続行し、
履歴の観測数・時系列順・終値ベースを維持します。除外された候補は評価不能であり、
売られ過ぎ判定の結果とは区別してください。


## 1. 概要

**2段階スクリーニングアプローチ** で、バリュー特性、魅力的なインカム、安定した成長を兼ね備えた高品質配当銘柄を特定するスキルです：

1. **FINVIZ Elite API（任意だが推奨）**: 基本条件でのプレスクリーニング（高速・低コスト）
2. **Financial Modeling Prep (FMP) API**: 候補銘柄の詳細ファンダメンタル分析

バリュエーション比率、配当指標、財務健全性、収益性などの定量基準に基づいて米国株をスクリーニングし、複合品質スコアによるランキングと詳細なファンダメンタル分析を含む包括的なレポートを生成します。

FMP のみのモードでは `company-screener` の利用権限が必要です。`--use-finviz` で FINVIZ Elite を使うとこの取得は省けますが、FMP の気配値、企業情報、指標、財務諸表、配当、日足へのアクセスは必要です。[FMP プラン]({{ '/ja/getting-started/' | relative_url }}#fmp-plans)を確認してください。

---

## 2. 使用タイミング

以下のリクエストがあった場合にこのスキルを使用してください：
- 「高品質な配当銘柄を探して」
- 「バリュー配当銘柄のスクリーニングを実行」
- 「配当成長率の高い銘柄を見せて」
- 「適正なバリュエーションのインカム銘柄を探して」
- 「持続可能な高利回り銘柄をスクリーニング」
- 配当利回り、バリュエーション指標、ファンダメンタル分析を組み合わせたリクエスト全般

---

## 3. 前提条件

- **FMP APIキー** 必須（`FMP_API_KEY` 環境変数）
- **FINVIZ Elite** は `--use-finviz` を指定する場合に必要
- FMP の呼び出し回数は一次選考を通過した銘柄数によって変動
- Python 3.9+ 推奨

---

## 4. クイックスタート

```bash
# 2段階スクリーニング（FINVIZ Elite で一次選考）
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz

# FMPのみスクリーニング（FINVIZ不要）
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py

# カスタムパラメータ
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py \
  --use-finviz \
  --top 50 \
  --output custom_results.json
```

---

## 5. ワークフロー

### ステップ1: APIキーの確認

**2段階スクリーニング（推奨）の場合：**

両方のAPIキーが利用可能か確認：

```python
import os
fmp_api_key = os.environ.get('FMP_API_KEY')
finviz_api_key = os.environ.get('FINVIZ_API_KEY')
```

利用できない場合は、APIキーの提供または環境変数の設定を案内：
```bash
export FMP_API_KEY=your_fmp_key_here
export FINVIZ_API_KEY=your_finviz_key_here
```

**FMPのみスクリーニングの場合：**

FMP APIキーが利用可能か確認：

```python
import os
api_key = os.environ.get('FMP_API_KEY')
```

利用できない場合は、APIキーの提供または環境変数の設定を案内：
```bash
export FMP_API_KEY=your_key_here
```

**FINVIZ Elite APIキー：**
- FINVIZ Eliteサブスクリプションが必要
- プレスクリーニング結果のCSVエクスポートへのアクセスを提供
- 候補数を絞ると FMP の呼び出し回数を削減可能

必要に応じて `references/fmp_api_guide.md` の手順を案内。

### ステップ2: スクリーニングスクリプトの実行

適切なパラメータでスクリーニングスクリプトを実行：

結果はデフォルトで現在の作業ディレクトリの `reports/dividend_screener_results.json` に保存されます。別の保存先は `--output` で指定できます。

#### **2段階スクリーニング（推奨）**

FINVIZでプレスクリーニング、FMPで詳細分析：

**デフォルト実行（上位20銘柄）：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz
```

**明示的なAPIキー指定：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz \
  --fmp-api-key $FMP_API_KEY \
  --finviz-api-key $FINVIZ_API_KEY
```

**カスタム上位N件：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz --top 50
```

**カスタム出力先：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz --output /path/to/results.json
```

**スクリプトの動作（2段階）：**
1. FINVIZ Eliteプレスクリーニング：
   - 時価総額: ミッドキャップ以上
   - 配当利回り: 3%以上
   - 配当成長率（3年）: 5%以上
   - EPS成長率（3年）: プラス
   - PBR: 2倍以下
   - PER: 20倍以下
   - 売上成長率（3年）: プラス
   - 地域: 米国
2. FINVIZ結果のFMP詳細分析（通常20-50銘柄）：
   - 配当成長率の計算（3年CAGR）
   - 売上・EPSトレンド分析
   - 配当持続可能性評価（配当性向、FCFカバレッジ）
   - 財務健全性指標（負債比率、流動比率）
   - 品質スコアリング（ROE、利益率）
3. 複合スコアリングとランキング
4. 上位N銘柄をJSONファイルに出力

**想定実行時間（2段階）：** 30-50のFINVIZ候補に対して2-3分（FMPのみより大幅に高速）

#### **FMPのみスクリーニング（従来方式）**

FMP で一次選考と詳細分析を実行します。

**デフォルト実行：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py
```

**明示的なAPIキー指定：**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --fmp-api-key $FMP_API_KEY
```

**スクリプトの動作（FMPのみ）：**
1. `company-screener` の結果から配当利回り 3.0% 以上の銘柄を絞り込み、`ratios` で PER 20 倍以下、PBR 2 倍以下を確認
2. 候補の詳細分析（通常100-300銘柄）：
   - 2段階アプローチと同じ詳細分析
3. 複合スコアリングとランキング
4. 上位N銘柄をJSONファイルに出力

**想定実行時間（FMPのみ）：** 100-300候補に対して5-15分（レート制限あり）

**API使用量比較：**
- 2段階では、FINVIZ の候補ごとに FMP の気配値、企業情報、指標を各1回取得します。
- FMP のみでは、`company-screener` を1回、`--max-candidates` を上限に各候補の `ratios` を1回取得します。
- どちらも詳細分析で1銘柄あたり6回（財務三表、主要指標、配当、日足）取得し、必要に応じて企業情報の取得や再試行が加わります。

### ステップ3: 結果のパースと分析

生成されたJSONファイルを読み込み：

```python
import json

with open('reports/dividend_screener_results.json', 'r') as f:
    data = json.load(f)

metadata = data['metadata']
stocks = data['stocks']
```

**銘柄ごとの主要データ：**
- 基本情報: `symbol`, `company_name`, `sector`, `market_cap`, `price`
- バリュエーション: `dividend_yield`, `pe_ratio`, `pb_ratio`
- 成長指標: `dividend_cagr_3y`, `revenue_cagr_3y`, `eps_cagr_3y`
- 持続可能性: `payout_ratio`, `fcf_payout_ratio`, `fcf_amount`, `fcf_status`, `fcf_coverage_status`, `sustainability_basis`, `dividend_sustainable`, `sustainability_bonus`, `sustainability_note`
- 財務健全性: `debt_to_equity`, `current_ratio`, `financially_healthy`
- 品質: `roe`, `profit_margin`, `quality_score`
- 総合ランキング: `composite_score`

非REITの持続可能性10点は、利益に対する配当性向が80%未満で、観測されたFCFが配当額を厳密に上回る場合だけ付与します。`fcf_status` はFCFの正・ゼロ・負・欠損を区別し、`fcf_coverage_status` は正のFCFの不足、余裕のない同額カバー（`AT_LIMIT`）、配当データ欠損、配当ゼロも区別します。FCFの赤字やゼロは観測された不足を示しますが、将来の減配を断定するものではありません。確認できたREITでは `sustainability_basis: FFO` を判定基準とし、FCFの状態は参考情報として残します。人向けレポートにも両状態と `sustainability_note` を記載してください。

### ステップ4: Markdownレポートの生成

以下のセクションを含む構造化されたMarkdownレポートを作成：

#### レポート構成

```markdown
# Value Dividend Stock Screening Report

**Generated:** [タイムスタンプ]
**Screening Criteria:**
- Dividend Yield: >= 3.5%
- P/E Ratio: <= 20
- P/B Ratio: <= 2
- Dividend Growth (3Y CAGR): >= 5%
- Revenue Trend: Positive over 3 years
- EPS Trend: Positive over 3 years

**Total Results:** [N] stocks
```

---

## 6. リソース

**リファレンス：**

- `skills/value-dividend-screener/references/fmp_api_guide.md`
- `skills/value-dividend-screener/references/screening_methodology.md`

**スクリプト：**

- `skills/value-dividend-screener/scripts/screen_dividend_stocks.py`

## 通常配当の集計対象と年額の基準

label/frequency に特別配当・補足配当・一時配当・追加配当と明記された支払いを除外します。通常の増配を金額の大きさだけで特別配当と推定しません。将来の権利落ち日は金額を読む前に除外し、対象となる通常配当の欠損・非数値・非有限・非正値は「計算不能」とします。データの網羅性、分割・為替調整、ラベルのない特別配当は保証しません。

成長率と利回りの分子には、一定の支払頻度で直近N回の通常配当を合計した年相当額を使います（月次12回・四半期4回・半期2回・年次1回）。必要な回数が揃い、周期は権利落ち日の間隔だけから推定し、中央値の間隔が対応周期の±20%に入ること、個々の間隔が周期の0.5〜1.5倍、N回離れた支払いが365.25日±31日であることを確認します。半期配当に限り、この年間隔を外れても、対象期間が必要な連続暦年をちょうど覆い、提供された履歴の各対象年に通常配当が2回ずつあり、対象行すべての頻度情報が半期配当を示す場合は例外として扱います。個々の間隔と最終支払いの鮮度条件は維持し、頻度情報の欠落・不一致がある場合は例外を適用しません。行ごとの frequency ラベルは一貫しないため、間隔が裏づける周期を否定しません。未対応の周期、重複日、支払欠落、古い最終支払日は計算不能です。この確認に失敗し、直近の行に Irregular ラベルの支払いがある場合は、それらを補足配当として除いて1回だけ再判定し、dividend_supplementals_excluded に件数を記録します。再判定でも失敗すれば計算不能のままです。最終支払いの許容経過は1周期＋min(31日, 半周期)です。通常の最新増配を反映しながら365日境界の件数ずれを避けます。安定性スコアは完了した暦年の通常配当を使い、年の欠落で連続年数を区切ります。

行データとJSON metadataの `annual_dividend_basis` は `regular_payment_year` です。CLIにも基準を表示します。固定日数のTTMや予想配当ではありません。


### データ欠損と結果が0件の場合

対象となる通常配当の金額が欠損・null・不正値の場合は、CAGR基準の不合格ではなく評価未完了とします。有効な空の配当履歴は不合格として扱います。年額配当の欠損・不正値、売上成長の判定に必要な4期の売上の欠損・不正値も評価未完了です。数値の0は実測値として扱います。未評価の候補を含む0件の結果では、標準エラーに `ZERO_RESULT_REASON=incomplete_evaluation` を出力し、終了コード1を返します。全候補が実測値に基づく不合格なら終了コード0です。候補が残る場合の順位付けは維持します。
