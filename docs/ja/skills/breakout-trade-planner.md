---
layout: default
title: "Breakout Trade Planner"
grand_parent: 日本語
parent: スキルガイド
nav_order: 11
lang_peer: /en/skills/breakout-trade-planner/
permalink: /ja/skills/breakout-trade-planner/
generated: false
---

# Breakout Trade Planner
{: .no_toc }

VCP スクリーナーの候補を、実際に検討できるブレイクアウト売買計画へ変換するスキルです。エントリー、損切り、目標値、最悪約定価格でのリスク、ポートフォリオ全体のヒートをまとめて確認できます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/breakout-trade-planner.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/breakout-trade-planner){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

Breakout Trade Planner は、`vcp-screener` が見つけた VCP 候補を「何株を、どの価格で、どこにストップを置いて検討するか」という実務的な計画に落とし込むためのスキルです。

主な役割:

- VCP 候補の pivot、現在値、contraction low から entry/stop/target を算出
- 楽観的な signal price ではなく、stop-limit の limit price を使って最悪ケースのリスクを計算
- 1トレードのリスク、最大ポジション比率、セクター集中、総 portfolio heat を確認
- Alpaca 互換の bracket order テンプレートを生成
- 候補を `actionable`、`revalidation`、`watchlist`、`rejected` などに分類

このスキルは注文実行エンジンではありません。出力は人間が確認するための売買計画です。

### 使う場面

- VCP Screener の JSON 出力をもとに具体的な売買計画を作りたい
- pivot 上抜けの entry、stop、target、R 倍率を整理したい
- 最悪約定価格で見たときのリスクが許容範囲か確認したい
- 既存ポジションを含めた portfolio heat を見たい
- Alpaca に転記しやすい注文テンプレートを作りたい

**使わない場面:**

- VCP 候補そのものを探す段階。先に `vcp-screener` を使います。
- 市場環境の可否判定。先に `market-regime-daily` や `exposure-coach` を確認します。
- 自動発注。注文は必ず人間が確認して行います。

---

## 2. 前提条件

- Python 3.9+
- `vcp-screener` の JSON 出力
- 口座サイズ、1トレードあたりのリスク許容率
- API キーは不要

任意で、既存保有ポジションを `--current-exposure-json` として渡すと、セクター集中や総ヒートの判定がより現実に近くなります。

---

## 3. クイックスタート

```bash
# ステップ 1: 先に VCP screener を実行する（未実行の場合）
python3 skills/vcp-screener/scripts/screen_vcp.py --output-dir reports/

# ステップ 2: スクリーナー出力から取引計画を生成する
python3 skills/breakout-trade-planner/scripts/plan_breakout_trades.py \
  --input reports/vcp_screener_2026-04-12_200418.json \
  --account-size 100000 \
  --risk-pct 0.5 \
  --output-dir reports/
```

Claude に依頼する場合:

```text
最新の VCP screener 結果から、口座10万ドル・1トレード0.5%リスクでブレイクアウト計画を作って
```

---

## 4. 判定ロジック

Minervini 型のブレイクアウト計画として、次の条件を重視します。

| 項目 | 意味 |
|---|---|
| `valid_vcp` | VCP として成立しているか |
| `rating_band` | setup quality が good/strong/textbook か |
| `risk_pct_worst` | worst entry から stop までのリスクが原則 8% 以下か |
| `breakout_volume` | breakout 済み候補では出来高確認があるか |
| `distance_from_pivot` | pivot から追いかけすぎていないか |
| portfolio heat | 複数候補を同時に取った場合の総リスク |

出力は「買うべき銘柄リスト」ではなく、どの候補が検討可能で、どの候補が保留または却下かを明確にするものです。

---

## 5. 使用例

### 例 1: 基本的な売買計画の生成

**プロンプト:**
```
Generate breakout trade plans from the latest VCP screener results.
Account size: $100,000. Risk 0.5% per trade.
```

**実行される処理:**
1. 直近の VCP スクリーナー JSON を読み込みます
2. Minervini Gate で候補を絞り込みます
3. 最悪約定価格を使ってポジションサイズを計算します
4. 自動化向けの JSON と、確認用の Markdown を出力します

---

### 例 2: 既存ポートフォリオのエクスポージャーを考慮する

エクスポージャーファイルを作成します。
```json
{
  "sector_exposure": {"Technology": 22.0, "Industrials": 8.5},
  "open_risk_pct": 3.2
}
```

```bash
python3 skills/breakout-trade-planner/scripts/plan_breakout_trades.py \
  --input reports/vcp_screener_2026-04-12.json \
  --account-size 100000 --risk-pct 0.5 \
  --current-exposure-json exposure.json \
  --output-dir reports/
```

**有用な理由:** 集中しすぎを防ぎます。Technology がすでに 22% なら、別のテック銘柄を加えると 30% のセクター上限で制約されます。

---

### 例 3: 保守的な設定

```bash
python3 skills/breakout-trade-planner/scripts/plan_breakout_trades.py \
  --input reports/vcp_screener_2026-04-12.json \
  --account-size 50000 \
  --risk-pct 0.25 \
  --max-portfolio-heat-pct 3.0 \
  --max-chase-pct 1.0 \
  --output-dir reports/
```

**効果:** ポジションが小さくなり（リスク 0.25%）、ヒート上限も厳しくなり（3%）、pivot を超えて追いかけてよい幅は 1% だけになります。変動の大きい相場や小さめの口座に向いています。

---

### 例 4: actionable 注文の読み方

JSON 出力に含まれる典型的な actionable 注文です（pivot=$100、last_low=$95）。

```json
{
  "symbol": "EXAMPLE",
  "rating_band": "strong",
  "plan_type": "pending_breakout",
  "decision_code": "ACTIONABLE_PREBREAKOUT",
  "trade_plan": {
    "signal_entry": 100.10,
    "worst_entry": 102.00,
    "stop_loss_price": 94.05,
    "risk_pct_worst": 7.79,
    "target_price": 117.90,
    "shares": 62,
    "risk_dollars": 492.90
  },
  "order_templates": {
    "pre_place": {
      "type": "stop_limit",
      "stop_price": 100.10,
      "limit_price": 102.00,
      "order_class": "bracket"
    },
    "post_confirm": {
      "type": "limit",
      "limit_price": 102.00,
      "order_class": "bracket",
      "entry_condition": { "bar_interval": "5min", "..." : "..." }
    }
  }
}
```

**読み方**（pivot=$100、last_low=$95）:
- **signal_entry**（$100.10）: pivot + 0.1% で buy-stop が発動します
- **worst_entry**（$102.00）: pivot + 2% の最大約定価格です。サイズ計算はすべてこの価格を使います
- **stop_loss_price**（$94.05）: 直近の contraction low $95 から 1% のバッファを引いた価格です
- **risk_pct_worst**（7.79%）: (102.00 - 94.05) / 102.00 で、8% の Gate を通過します
- **target_price**（$117.90）: worst_entry + 2R = 102.00 + 2 * (102.00 - 94.05) です
- **2種類の注文テンプレート**: pre_place（置いたら放置）か post_confirm（5分足の確認を待つ）を選びます

---

## 6. 出力の読み方

Markdown レポートでは、次のグループを確認します。

- **Actionable Orders:** 事前に stop-limit を置ける可能性がある候補
- **Revalidation:** すでに動いたため、5分足などで再確認が必要な候補
- **Watchlist:** まだ発火前で監視に残す候補
- **Rejected / Deferred / Constrained:** リスク、流動性、heat、追いかけすぎなどで見送る候補

各候補について、entry、worst entry、stop、target、position size、想定損失額、R 倍率を必ず確認してください。

---

## 7. ヒントとベストプラクティス

- pivot から大きく上に離れた候補を無理に追いかけないでください。
- worst entry で計算したリスクが許容範囲を超える場合は見送ります。
- 市場環境が risk-off のときは、このスキルの出力だけで新規リスクを取らないでください。
- Alpaca テンプレートは転記用です。実際の注文前に価格、株数、口座状況を確認してください。

---

## 8. 他のスキルとの組み合わせ

### ブレイクアウト売買の流れ

1. **VCP Screener** で候補を抽出します。
2. **Breakout Trade Planner** で entry、stop、position size を計画します。
3. **Technical Analyst** でチャートを確認します。
4. 必要に応じて **Trader Memory Core** に投資仮説を記録し、**Portfolio Manager** で保有状況を確認します。

5分足の実行監視を行うツールが利用できる場合も、計画内容と注文を人が確認してから進めてください。

### 決算後モメンタムの例

決算後の候補を調べる場合は、**Earnings Trade Analyzer** や **PEAD Screener** で候補を絞り、必要に応じて VCP Screener でパターンを確認した後、このスキルで価格とリスクを計画できます。各ツールの出力が同じ銘柄・評価日を対象にしていることを確認してください。

---

## 9. トラブルシューティング

### 「Input JSON missing schema_version」

古い VCP レポートには `schema_version` がないことがあります。VCP Screener を再実行して新しい JSON を作成してください。

```bash
python3 skills/vcp-screener/scripts/screen_vcp.py --output-dir reports/
```

### すべての候補が却下された

JSON の `rejected` 配列で候補ごとの理由を確認します。よくある理由は、worst-case リスクが 8% を超える、スコアが 70 未満、VCP パターンが無効、または価格が pivot から離れすぎていることです。

### actionable 候補がない

このスキルの判定は意図的に厳格です。条件を満たす候補がない場合は、無理に注文計画を作らず、レポートの却下・保留理由を確認してください。

---

## 10. リファレンス

### 主な CLI オプション

| オプション | 既定値 | 説明 |
|---|---:|---|
| `--input` | 必須 | VCP Screener の JSON |
| `--account-size` | 必須 | 口座資産額 |
| `--risk-pct` | 0.5 | 1トレードあたりの基準リスク率 (%) |
| `--max-position-pct` | 10.0 | 1ポジションの最大比率 (%) |
| `--max-sector-pct` | 30.0 | セクターの最大比率 (%) |
| `--max-portfolio-heat-pct` | 6.0 | portfolio heat の上限 (%) |
| `--target-r-multiple` | 2.0 | 利益目標の R 倍率 |
| `--stop-buffer-pct` | 1.0 | contraction low より下に置く余裕 (%) |
| `--max-chase-pct` | 2.0 | pivot から許容する最大乖離 (%) |
| `--pivot-buffer-pct` | 0.1 | buy-stop のトリガーを pivot より上に置く幅 (%) |
| `--current-exposure-json` | なし | 既存エクスポージャーの JSON |
| `--output-dir` | `reports/` | レポートの出力先 |

### 出力ファイル

`breakout_trade_plan_*.json` は機械処理向けの計画と注文テンプレートを含み、`breakout_trade_plan_*.md` は確認用の人間向けレポートです。どちらも注文を実行するものではありません。

### 主な判定コード

| コード | 意味 |
|---|---|
| `ACTIONABLE_PREBREAKOUT` | ブレイクアウト前で、すべての判定条件を満たす |
| `REVALIDATION_BREAKOUT` | ブレイクアウト状態のため、価格の再確認が必要 |
