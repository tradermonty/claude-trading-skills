---
layout: default
title: "Lookahead Bias Tester"
grand_parent: 日本語
parent: スキルガイド
nav_order: 109
lang_peer: /en/skills/lookahead-bias-tester/
permalink: /ja/skills/lookahead-bias-tester/
generated: false
---

# Lookahead Bias Tester
{: .no_toc }

未来のデータを削除・変更し、過去の判断、注文、純資産に影響が出るかを検査します。未検査の入力を示し、監査項目 A2 の証拠を出力します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/lookahead-bias-tester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/lookahead-bias-tester){: .btn .fs-5 .mb-4 .mb-md-0 }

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

<!-- exec: offline -->
```bash
python3 skills/lookahead-bias-tester/scripts/lookahead.py \
  --manifest skills/lookahead-bias-tester/assets/example.json \
  --output-dir reports/lookahead-demo
```

## 4. 処理の流れ

まず元の条件で同じ計算結果になるかを確かめます。その後、基準時刻より後の観測値を削除する検査と、値を変更する検査を別々に実施します。基準時刻までの銘柄選択、判断、注文、配分、純資産を比較します。

## 5. 追加の確認

例では基準時刻が2つ、価格入力が1つです。`report.json` の4通りの比較がすべて合格します。未来の値を含む中央移動平均などを使うと、過去のシグナルが変わる場合があります。

## 6. 結果の読み方

判定、最初の変化、検査できなかった入力を併せて確認します。再実行の結果が欠けると検査は未完了です。同じ条件で結果が変わる場合は、まずその原因を切り分けます。

## 7. 運用上の注意

別の戦略では `--prepare` で再計算用の入力を作り、信頼できる手元の実装で各期間の変換を学習し直します。結果は `--responses` で渡します。乱数種、公表時刻、入力の版をあらかじめ固定します。

## 8. 監査スキルとの連携

`artifacts.json` を使って同一実行の監査用資料に A2 の証拠を追加します。日次形式で表現できない基準時刻付近の変化は詳細報告に残します。合格は検査した入力と期間に限られます。

## 9. 問題が起きたら

照合できない場合は時刻、時差、応答ハッシュ、乱数種を確認します。公表時刻が不明なら未確認とし、入力の不足は合格に数えません。

## 10. 仕様と入力例

[入力形式とコマンド](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/lookahead-bias-tester/SKILL.md) · [サンプルデータ](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/lookahead-bias-tester/assets) · [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }})
