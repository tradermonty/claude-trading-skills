---
layout: default
title: "Execution Feasibility Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 110
lang_peer: /en/skills/execution-feasibility-analyzer/
permalink: /ja/skills/execution-feasibility-analyzer/
generated: false
---

# Execution Feasibility Analyzer
{: .no_toc }

注文時点の価格と余力、受渡日を使って約定を再現します。理論値との差を示し、資金台帳と監査項目 A4 向けの約定明細を出力します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/execution-feasibility-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/execution-feasibility-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

架空の5営業日を使う `demo-1330` で結果を手計算できます。初期資金は1,000ドル。ニューヨーク時間16時の終値が初めて99ドルを超えたら、翌営業日の寄り付きで DEMO を2株、100ドルで買います。手数料はゼロ、終値が100、101、102、103、104ドルなら、日々の純資産は **1,000 → 1,002 → 1,004 → 1,006 → 1,008ドル** です。

## 2. 準備

リポジトリのルートから Python で実行し、新しい出力先を指定します。必要なのは標準ライブラリと同梱の架空データだけです。

## 3. 実行例

<!-- exec: offline ci -->
```bash
python3 skills/execution-feasibility-analyzer/scripts/replay_execution.py \
  --demo single \
  --output-dir reports/execution-demo
```

## 4. 処理の流れ

基本戦略のみの口座と追加戦略を含む口座を、理論条件と執行条件のそれぞれで独立に計算します。注文時に資金を確保し、指定した優先順位に従って最初の有効な気配を確認します。売却代金は受渡暦に従って利用可能になります。

## 5. 追加の確認

1月7日に200ドルを使い、現金は800ドル残ります。終値101ドルの2株を足すと純資産は1,002ドルです。入力例のコピーで受渡済み現金を150ドルに減らし、別の場所に出力すると、購入に50ドル不足します。

## 6. 結果の読み方

`events.json` で注文と資金拘束を追い、`feasible.csv` と `base.csv` を理論条件の系列と比較します。理論上の上乗せが正で比較可能な場合に限り、何割を維持できたかを計算します。

### 発注遅延と定額費用の比較

注文と気配値は同じものを使います。遅延秒数、開始時の現金、送信しなかった注文ID、固定費の請求日を条件ごとに指定します。

<!-- exec: offline ci -->
```bash
python3 skills/execution-feasibility-analyzer/scripts/replay_execution.py \
  --demo comparison \
  --output-dir reports/execution-pairs
```

手元のデータで比較するときは `--demo comparison` を `--manifest orders.json --comparison cases.json` に置き換えます。単独実行では `--manifest orders.json` のみを指定します。

架空の注文は寄り付きの60秒前に送信します。30秒遅れても同じ価格で約定し、両者の最終資産は1,008ドルです。Bが口座外で2ドルずつ2回支払うと、費用控除後の資産は1,004ドルです。Aが注文を送信できなかった条件ではAが1,000ドルとなり、順位が逆転します。90秒遅れたBは到着後の気配値がないため比較できません。

`report.md` で全条件を確認し、`report.json` で当初の注文数、両者の約定数量、遅延・資金・未送信・固定費を個別に変えた場合の差を追えます。口座内の費用は請求日の取引終了後に現金を減らし、翌日以降の余力に影響します。口座外で払うと取引余力は変わりません。費用の二重計上を避け、観測した条件の間に損益分岐点を推定しないでください。

[比較用の入力と出力の仕様（英語）](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/execution-feasibility-analyzer/references/comparison.md)

## 7. 運用上の注意

整数株の買い持ちを対象に、最初の有効な気配で判定し、未約定分は取り消します。気配数量がなければ約定可能数量を確認できません。取引日と受渡日のカレンダーを分け、休日を含めて指定します。

## 8. 監査スキルとの連携

`audit-manifest.json` と参照先ファイルをまとめて監査スキルに渡します。A4 で `fills.csv` を照合できます。日中の詳細はイベント台帳に残し、監査側が未対応の検査は未検証扱いです。発注は行いません。

### 3スキルを組み合わせる例（#1330）

3スキルが揃っている場合は、`blind-backtest-replication`、`lookahead-bias-tester`、本スキルの各手順を、共通の `demo-1330` の入力を変更せず実行します。

1. `reports/blind-demo/comparison/ada/` を新しい `reports/joint/` にディレクトリごとコピーします。元のマニフェストには4件の資料が含まれます。
2. `reports/lookahead-demo/` から `artifacts.json` に記載された4ファイルをコピーし、コピー先のマニフェストの `artifacts` 配列に4件の定義を追加します。
3. `reports/execution-demo/fills.csv` をコピーします。同じ出力先の `audit-manifest.json` から `fills_csv` の定義を配列に追加し、最上位の `fills` オブジェクトもマニフェストの最上位にコピーします。パス、対象範囲、ハッシュ値は変更しません。
4. `python3 skills/trading-strategy-auditor/scripts/audit.py --manifest reports/joint/manifest.json --output-dir reports/joint-audit` を実行すると、9件すべての整合性を確認できます。日次リターンが4日分のため判定は `INSUFFICIENT_EVIDENCE` です。別のコピーで約定明細のハッシュ値だけを変え、別の出力先で再監査すると、約定明細のみが隔離されます。

条件変更は別の実行として扱います。先読みテストで全期間のデータを使って正規化すると、同じ入力では再現できても将来のデータを変えたときに過去の判断が変わります。執行テストでは別の `run_id` を使い、`account.settled_cash` を210、`quotes[0].ask` を110にします。2株分の200ドルを確保できても寄り付きには220ドル必要となり、10ドル不足して理論上の上乗せは残りません。

## 9. 問題が起きたら

注文が拒否されたら最初の違反、利用可能な現金、拘束額を確認します。売却代金が余力に戻らないときは受渡日を調べます。暦が受渡日の前で終わる場合は期間を延ばします。

## 10. 仕様と入力例

[入力形式とコマンド](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/execution-feasibility-analyzer/SKILL.md) · [サンプルデータ](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/execution-feasibility-analyzer/assets) · [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }})
