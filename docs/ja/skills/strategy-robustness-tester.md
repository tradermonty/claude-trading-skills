---
layout: default
title: "Strategy Robustness Tester"
grand_parent: 日本語
parent: スキルガイド
nav_order: 118
lang_peer: /en/skills/strategy-robustness-tester/
permalink: /ja/skills/strategy-robustness-tester/
generated: false
---

# Strategy Robustness Tester
{: .no_toc }

注文が1営業日遅れても、比較対象を上回れるでしょうか。検証条件を先に固定し、どの変更が成績に響いたかを調べます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-robustness-tester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-robustness-tester){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. サンプルで分かること

架空の戦略は、終値が20営業日の移動平均線を上抜けたら買い、平均線以下になったら売ります。通常はどちらも翌営業日の寄り付きで約定します。180営業日の比較対象の累積リターンは約2.00%でした。下の差は手数料とスリッページを引き、丸める前の値で計算しています。

| 変更した条件 | 費用控除後の累積リターン | 比較対象との差 |
|---|---:|---:|
| 元の20日ルール | 4.58% | ＋2.58ポイント |
| 19日に変更 | 4.58% | ＋2.58ポイント |
| 21日に変更 | 4.78% | ＋2.79ポイント |
| 買いをさらに1営業日遅らせる | 1.38% | −0.61ポイント |
| 売りをさらに1営業日遅らせる | 2.16% | ＋0.17ポイント |

移動平均の期間を前後に1日変えても優位性は残りました。一方、買いが1営業日遅れると比較対象を下回り、往復取引も8回から7回に減りました。日々の損益を1日ずらすだけでは分からない違いです。

## 2. オフラインで試す

Python 3.9以上を使います。リポジトリのルートで、出力先に未使用のディレクトリを指定してください。最初のコマンドで計画と試行数を確認し、次に架空の戦略を実行して、最後に結果を照合します。

<!-- exec: offline -->
```bash
python3 skills/strategy-robustness-tester/scripts/robustness.py prepare --study skills/strategy-robustness-tester/assets/example/study.json --output-dir reports/robust-plan
python3 skills/strategy-robustness-tester/scripts/robustness.py demo --plan reports/robust-plan/plan.json --output-dir reports/robust-runs
python3 skills/strategy-robustness-tester/scripts/robustness.py evaluate --plan reports/robust-plan/plan.json --results reports/robust-runs/results.json --output-dir reports/robust-evaluation
```

## 3. 結果を読み取る

まず `reports/robust-evaluation/robustness.json` で `status`、`counts`、`baseline_match`、`zero_noise_match` を確認します。この例では、表の5通りに、価格ノイズ3通り、ノイズなしの再現確認1通り、エントリーのランダム化5通りを加えた計14通りが完了します。次に `variants.csv` で優位性が逆転した行を探し、費用、売買回転率、投資比率、未約定件数を比較します。

ランダム化した5通りはどれも、平均投資比率と往復取引回数が元の戦略と異なりました。そのため、条件が一致する試行に絞った順位は空欄です。全試行での順位は参考値にとどめます。5回という少数の架空例から、偶然で勝てる確率を断定することはできません。

## 4. 自分の戦略で検証する

[入力仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-robustness-tester/references/contract.md) に沿って、元の戦略と比較対象の日付付きリターン、取引日の四本値、売買費用、実行プログラムのバージョンを用意します。変更幅、乱数シード、最小サンプル数、試行数の上限を結果を見る前に決めます。

`prepare` が作成した依頼一覧と検証計画を、信頼できるローカルのバックテスターに渡します。`demo` の工程をそのバックテスターの実行に置き換え、結果をJSON配列で受け取ります。未提出の結果がある場合や元の戦略を再現できない場合は、監査用の出力を保留します。失敗も含めて `journal.json` に記録されます。結果を見てから決めた条件は事後検証として扱います。

## 5. 監査に渡す

監査項目A7にはパラメータ変更と約定遅延だけを使います。監査用のファイルが出力されたら、実行ID、比較対象、評価指標、最低改善幅、期間、事前に決めた証拠を確認し、[戦略監査]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }}) に渡します。最終評価用のデータは分けておきます。ルール自体を取り除く検証には [Strategy Ablation Analyzer]({{ '/ja/skills/strategy-ablation-analyzer/' | relative_url }}) を使います。
