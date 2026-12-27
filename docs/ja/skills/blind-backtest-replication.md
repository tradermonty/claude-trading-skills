---
layout: default
title: "Blind Backtest Replication"
grand_parent: 日本語
parent: スキルガイド
nav_order: 108
lang_peer: /en/skills/blind-backtest-replication/
permalink: /ja/skills/blind-backtest-replication/
generated: false
---

# Blind Backtest Replication
{: .no_toc }

独立実装の初回提出を全員分固定してから作者の結果と照合します。最初の不一致を特定し、監査項目 A1 の再現証拠を出力します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/blind-backtest-replication.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/blind-backtest-replication){: .btn .fs-5 .mb-4 .mb-md-0 }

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
python3 skills/blind-backtest-replication/scripts/replicate.py demo \
  --output-dir reports/blind-demo
```

## 4. 処理の流れ

管理者が検証用と作者照合用の資料を分けます。独立実装担当には `reviewer/` 内の指示書・仕様・入力だけを渡します。各担当がハッシュを確認して独立に計算し、管理者が全員分の初回提出を固定した後に照合担当が作者の結果を開きます。

## 5. 追加の確認

`comparison/report.json` で2人の結果を確認します。Ada は作者と一致します。Ben は1月6日の注文数を2株から1株に変えてあります。どちらの最終純資産も1,008ドルですが、約定前の注文に違いがあります。

## 6. 結果の読み方

日次純資産が一致しても、売買記録の比較を示す `trace_status` は不一致になり得ます。担当者の兼任や作者資料の事前閲覧など、独立性の制約も確認してください。

## 7. 運用上の注意

検証担当には検証用の資料だけを渡し、資料のハッシュと初回提出の受領記録は作業場所の外にも保管してください。ファイルの閲覧権限と会話履歴は別途分離します。ハッシュだけでは閲覧者を特定できません。

## 8. 監査スキルとの連携

例の `comparison/ada/manifest.json` を監査スキルに渡し、A1 の再現系列の差と売買記録の差を併せて確認します。日次収益率が4件しかないので、収益性の判断は保留になります。

## 9. 問題が起きたら

照合できない場合は未提出者、変更されたファイル、受領した資料のハッシュを確認します。初回提出を残したまま、修正版を別に記録します。

## 10. 仕様と入力例

[入力形式とコマンド](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/blind-backtest-replication/SKILL.md) · [サンプルデータ](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/blind-backtest-replication/assets) · [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }})
