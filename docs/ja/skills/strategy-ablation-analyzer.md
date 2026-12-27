---
layout: default
title: "Strategy Ablation Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 111
lang_peer: /en/skills/strategy-ablation-analyzer/
permalink: /ja/skills/strategy-ablation-analyzer/
generated: false
---

# Strategy Ablation Analyzer
{: .no_toc }

現金の比率を増やすだけでも同じ成績になったでしょうか。各ルールの有無で同じ期間の成績を比べ、投資比率をそろえても効果が残るか確かめます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-ablation-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-ablation-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

架空の下落相場で、フィルターを入れると投資比率が半分になり、ベンチマークに全額投資した場合より損失が小さくなります。ところが、ベンチマーク50%・現金50%の固定配分でも同じ成績になります。この比較で、成績の改善を投資比率の差だけで説明できるか調べます。

## 2. 準備

リポジトリのルートから Python で実行し、新しい出力先を指定します。同梱の例は標準ライブラリだけで動きます。自分の戦略を調べる場合は、共通の検証計画と、各ルールの組み合わせ・比較対象・現金の運用結果を用意します。初期資金、対象銘柄、コスト、執行時点をそろえてください。

## 3. 実行例

<!-- exec: offline -->
```bash
python3 skills/strategy-ablation-analyzer/scripts/ablate.py \
  --manifest skills/strategy-ablation-analyzer/assets/plan.json \
  --results skills/strategy-ablation-analyzer/assets/results.json \
  --output-dir reports/ablation-demo
```

バックテストの前に `--results` を省いて実行すると、試行一覧の `grid.json` を作成できます。試行IDと計画のハッシュ値を結果に引き継ぎます。

## 4. 処理の流れ

基本戦略に各ルールを単独で加える場合、指定順に積み上げる場合、全ルールを使う戦略から1つずつ外す場合を比べます。同じ組み合わせには同じ試行IDを使います。前提となるルールが欠ける組み合わせは理由を示し、集計から除きます。

## 5. サンプルで確認すること

まず `summary.md` を開きます。同梱の架空の例では、11通りの試行がそろっているため `COMPLETE` と表示されます。8営業日の累積リターンは全試行でマイナスです。

`contributions.csv` で `add:confirm`（単独で加えた戦略と基本戦略の差）と `remove:confirm`（全ルールを使う戦略と、このルールだけを外した戦略の差）を見比べます。どちらも、そのルールを含める効果を示します。

| ルール | 期待される結果 |
|---|---|
| `filter` | 単独で加えると累積リターンが1.789ポイント改善します。比較対象に50%、現金に50%を振り分けるとリターンの差はゼロになりますが、売買回転率は異なります。 |
| `confirm` | `filter` と組み合わせた場合にだけ効果があります。 |
| `duplicate` | 成績への寄与はゼロです。 |
| `churn` | 売買コストが増え、コスト控除後のリターンが下がります。 |

`add:filter` の `positive` 列にある試行IDを探すと、同じIDの `vs_matched` 行で寄与がゼロと確認できます。別の出力先を指定して `--explore filter churn` を加えてみてください。この2つだけを使う試行がないため、追加の相互作用は `unavailable` と表示されます。当初の試行一覧はすべてそろったままです。

## 6. 結果の読み方

**推定値（`estimate`）がプラス**なら、主指標が `total_return` の場合はコスト控除後の累積リターンが向上し、`max_drawdown` の場合は最大下落率が縮小しています。差をそのまま示す `delta_max_drawdown` は、最大下落率が縮小するとマイナスになります。`report.json` で平均投資比率、累積売買回転率、シャープレシオも確認します。期間全体の実績から平均投資比率をそろえた比較は、事後の診断に限って使います。

## 7. 検証上の注意

主指標、ルールの順序、検証する組み合わせは結果を見る前に決めます。95%区間の計算では乱数シードを固定し、各戦略から同じ連続期間を繰り返し抽出します。末尾を超えた場合は先頭に戻ります。区間のつなぎ方で最大下落率が変わることがあります。複数のルールを検定する際の多重性補正は行いません。

## 8. 研究記録と監査スキルとの連携

`journal.json` に全試行の一覧が残ります。集計済みの試行は `journal-events.jsonl` から研究記録の該当リビジョンへ事後登録できます。監査用の出力がある場合は `sensitivity.json` を監査マニフェストと同じ場所に置き、`artifact.json` の内容を資料一覧に追加します。監査項目 A7 では全ルールを使う戦略と各ルールを外した戦略を、共通の比較対象と照合します。このスキルは研究専用で、資金配分や発注は行いません。

## 9. 問題が起きたら

日付が一致しない場合は、すべての系列が基準日の翌営業日から始まり、計画した営業日と過不足なく一致するか確認します。日次データの並びは `[日付, コスト控除後のリターン, 投資比率, 売買回転率]` です。ロングのみを対象とし、投資比率は0〜1で指定します。結果が欠けた試行は未完了として残ります。全ルールを使う戦略、または比較可能なルールを1つ外した戦略の結果が欠けると、A7 の資料は出力されません。

## 10. 仕様と入力例

[入力形式とコマンド](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-ablation-analyzer/SKILL.md) · [サンプルデータ](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-ablation-analyzer/assets) · [Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }}) · [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }})
