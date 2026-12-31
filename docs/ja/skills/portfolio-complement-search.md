---
layout: default
title: "Portfolio Complement Search"
grand_parent: 日本語
parent: スキルガイド
nav_order: 117
lang_peer: /en/skills/portfolio-complement-search/
permalink: /ja/skills/portfolio-complement-search/
generated: false
---

# Portfolio Complement Search
{: .no_toc }

戦略を1本追加すると、費用を差し引いても運用成績が改善するでしょうか。元の配分を維持する場合や、同じ金額を現金や指数運用に回す場合と比べます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/portfolio-complement-search.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-complement-search){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

戦略を追加して急落時の損失が小さくなっても、その資金を現金で持つだけで同じ効果が得られた可能性があります。追加する戦略、資金の出どころ、配分比率の組み合わせごとに、ほかの選択肢と比較します。候補が1件も残らないこともあります。

## 2. 前提条件

Python 3.9 以降の標準ライブラリとローカルファイルを使います。リポジトリ一式か Trading Backtesting プラグインを利用してください。個別に導入するときは、[Strategy Portfolio Analyzer]({{ '/ja/skills/strategy-portfolio-analyzer/' | relative_url }}) とこのスキルを同じ親フォルダの下に並べます。

元の配分、日付付きの費用控除後リターンまたは純資産額（NAV）、取引日、手数料、現金利回り、比較用の指数などを用意します。追加候補の初期配分はすべてゼロにします。最終検証用の期間は別に確保し、探索に使うデータから除いてください。計画の出力先には入力のコピーが保存されます。非公開の場所を指定してください。

## 3. クイックスタート

「この3戦略を1本ずつ加えて、配分比率2通り、資金の振り替え方2通りで比べて。費用控除後も効果が残った候補と、ほかの候補を除外した理由を教えて」と依頼できます。

架空のデータで試すには、リポジトリのルートから次のコマンドを実行します。各コマンドに新しい出力先を指定し、最初のコマンドが出力した探索計画を確認してから評価に進みます。

<!-- exec: offline -->
```bash
python3 skills/portfolio-complement-search/scripts/search.py plan \
  --config skills/portfolio-complement-search/assets/example/search.json \
  --output-dir reports/plan
python3 skills/portfolio-complement-search/scripts/search.py evaluate \
  --plan reports/plan/search-plan.json \
  --output-dir reports/search
```

## 4. 仕組み

1. 結果を見る前に振替元、比率、試行数の上限、必要なデータ、許容するリスク、同点時の扱いを指定します。3候補 × 2比率 × 2通りの資金調達で12試行です。比較用の条件は別に計算します。
2. 同じ期間、同じ元本で評価します。戦略ごとの運用費用は入力リターンに含め、配分変更に伴う追加コストを別途計上します。
3. 条件を満たした候補のシャープレシオと最大ドローダウンを比較します。ほかの候補が両指標で同等以上、かつ一方でも上回れば、劣る候補を外します。残った候補の集合を「パレートフロンティア」と呼びます。事前に決めた順序と件数の上限を適用し、次の検証に回す候補を絞ります。

## 5. 配分変更を手計算で確かめる

60対40のポートフォリオに新しい戦略を10%加えるとします。元の配分に比例して資金を振り替える場合、戦略Aから6ポイント、戦略Bから4ポイントを減らします。

| 条件 | 戦略A | 戦略B | 追加候補 | 現金 | 指数運用 |
|---|---:|---:|---:|---:|---:|
| 元の配分を維持 | 60% | 40% | 0% | 0% | 0% |
| 新戦略を追加 | 54% | 36% | 10% | 0% | 0% |
| 現金で保有 | 54% | 36% | 0% | 10% | 0% |
| 指数運用に配分 | 54% | 36% | 0% | 0% | 10% |

例の元本は1万ドルです。Aを600ドル、Bを400ドル売り、追加候補を1,000ドル買います。片道5bp（0.05%）なら売却費用と購入費用はそれぞれ0.50ドルです。例では費用の影響を確かめるため、`costly` だけは極端に高い950bp（9.5%）としています。購入に95ドルかかり、さらに売却費用0.50ドルやその後のリバランス費用がかかります。

## 6. 出力の読み方

| ファイル | 確認すること |
|---|---|
| `search-plan.json`、`manifest.json` | 入力ファイル、試行数の上限、資金の振り替え方と配分 |
| `summary.md`、`search.json` | 評価できた範囲、残った候補、除外理由 |
| `comparison.csv` | 各比較対象との差。最大ドローダウンは正の値で示し、小さいほど下落が浅い |
| `journal-events.jsonl` | 選外の候補も含む試行記録。取り込み前に内容を確認する |
| `frozen-scenario.json` | 独立した検証に回すために固定した条件 |

`SHORTLISTED` は検証候補あり、`NO_SURVIVOR` は全件を評価して該当なし、`INCOMPLETE` は1件以上の判定ができなかった状態です。未評価の試行がある間は、次の検証に回す候補を確定しません。

架空の例では、12試行のうち8件が基準を満たさず、3件はほかの候補に劣りました。残る1件（`pc-6570023ee9ebe7ed`）は、株式から10ポイントを `buffer` に移し、50対40対10にする条件です。元の配分より最大ドローダウンが0.701ポイント浅くなった一方、累積純リターンも1.848ポイント下がりました。リスク調整後の成績を重視する基準を使ったため、この候補が残りました。

## 7. 結果を確認するコツ

- 現金で保有した場合にも勝っていますか。リスクを減らしただけで最大ドローダウンが改善することがあります。
- 両戦略が同時にリスクを取ったのは何日ですか。全期間と同時稼働日の相関係数を、それぞれの観測数と一緒に確認します。
- 評価できなかった項目はありますか。データ不足で候補が残らない場合は、すべてが基準を下回ったとは判断できません。

## 8. 他スキルとの連携

[Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }}) の対応する研究計画の版を照合してから、試行記録を取り込みます。事後に取り込んだ記録は、事前登録の証明には使えません。

候補に残った条件のIDを1つ指定して `freeze` を実行すると、資金の振り替え方を固定し、[Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }}) のA10で比較する2系列を出力できます。選定に使った期間の結果なので、固定した条件を別途確保した期間で検証してください。注文時の買付余力や約定条件は [Execution Feasibility Analyzer]({{ '/ja/skills/execution-feasibility-analyzer/' | relative_url }}) で確認します。このスキルは研究専用で発注しません。

## 9. トラブルシューティング

- **試行数が上限を超える場合**は、評価前に候補、配分比率、資金調達方法のいずれかを減らします。
- **日付やハッシュが一致しない場合**は、データの出所と対象期間を確認します。入力を修正したら計画も作り直します。欠損日のリターンをゼロで補わないでください。
- **シャープレシオが空欄の場合**は、リターンが一定になっていないか確認します。標準偏差がゼロの場合は計算できません。

## 10. リファレンス

`plan` には `--config`、`evaluate` と `freeze` には `--plan` を指定します。`freeze` では `--scenario` で対象のIDを渡します。各コマンドで別々の `--output-dir` を使用します。

[入出力の仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-complement-search/references/contract.md) · [架空のデータと設定例](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-complement-search/assets/example)
