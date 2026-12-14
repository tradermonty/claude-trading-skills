---
layout: default
title: "Trade Hypothesis Ideator"
grand_parent: 日本語
parent: スキルガイド
nav_order: 11
lang_peer: /en/skills/trade-hypothesis-ideator/
permalink: /ja/skills/trade-hypothesis-ideator/
---

# Trade Hypothesis Ideator
{: .no_toc }

取引記録や市場観測をもとに、検証可能な仮説に優先順位を付けます。取引履歴がなくても、目的から戦略を設計し、実装担当に渡す研究仕様を検査できます。

{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trade-hypothesis-ideator.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trade-hypothesis-ideator){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 準備

以下のコマンドは リポジトリのルートで実行します。仮説カードの作成・出力にはPython 3.9以降とPyYAMLが必要です（`skills/trade-hypothesis-ideator/requirements.txt` 参照）。レシピ検索と仕様検査は標準ライブラリだけで動作します。APIキーは不要です。

## 2. 記録から仮説に優先順位を付ける

1. `skills/trade-hypothesis-ideator/scripts/run_hypothesis_ideator.py` の `--input` に記録をまとめたJSON、`--output-dir` に出力先を指定します。Pass 1では根拠を `evidence_summary.json` にまとめます。
2. `skills/trade-hypothesis-ideator/prompts/` のプロンプトを使って仮説を1～5件作り、実験方法と棄却基準を検討します。
3. 同じコマンドに `--hypotheses` を加え、カードの草案を指定します。Pass 2は `output_bundle.json` と `hypothesis_report.md` を出力します。判定（`pursue`・`park`・`reject`）は研究の優先度を表します。

## 3. 目的から戦略を設計する

たとえば「ETFの日足だけを使い、月次のトレンド判定に週次の保有数量調整を加えると損失が減るか調べたい」と依頼します。元の目的と制約を保ち、本命1案と最大2つの代案について、売買ルールと比較実験を具体化します。適したレシピがなければ独自に設計します。

ETFの日足を使うレシピと、数量調整に使える部品を調べる例です。

```bash
python3 skills/trade-hypothesis-ideator/scripts/ideas.py list --lang en --etf-daily
python3 skills/trade-hypothesis-ideator/scripts/toolkit.py search volatility
```

必要なデータ項目、取引できる商品、レバレッジの条件は別途確認してください。英語の索引はIDで日本語の原本116案に対応します。部品66件の役割や単位は別の英語カタログで確認できます。

## 4. 実装前に仕様を検査する

採用したルール・出典・変更点を独立した `strategy-blueprint/v1` のJSONファイルに保存します。未実測の `results` は `null` のままにします。架空のデータを使う同梱例を試してから、自分のファイルに置き換えてください。

```bash
python3 skills/trade-hypothesis-ideator/scripts/toolkit.py validate skills/trade-hypothesis-ideator/examples/blueprint.json --profile composer --require-ready
```

この指定では `ready_for_research` の場合だけ正常終了します。`requires_resolution` なら不足情報を確認し、`invalid` なら誤りを修正してください。検査に通っても、市場データの正確さ、実行エンジンの対応や収益性は未検証です。

仮説カードも必要なら `blueprint_ref` で仕様を参照します。Pass 2では `--blueprint-dir`（既定はカードの草案を置いたフォルダ）を基準に相対パスとSHA-256を再検査し、結果を研究の順位と分けて表示します。

**YAMLに変換できるのは条件を満たす `pursue` のカードだけです。** 仕様を参照するカードが1件でもあれば、検査結果にかかわらず `--export-strategies` はその回のYAML出力をすべて止めます。実装担当にはJSON仕様と検査結果を渡してください。

## 5. 株式の仮説を研究記録と照合する

株式の仮説が新しいものか、既存の派生か、すでに止めたものかを確かめるには、次を実行します。入力はどちらも架空の例なので、自分の記録に置き換えてください。

```bash
python3 skills/trade-hypothesis-ideator/scripts/equity_search.py \
  --catalog skills/trade-hypothesis-ideator/examples/equity_catalog.json \
  --ledger skills/trade-hypothesis-ideator/examples/equity_ledger.json --horizon 5 --available prices sector volume
```

絞り込みを省くと全カードを表示します。`--available` には手元のデータ項目、`--horizon` には正確なセッション数、`--mechanism` には `PEAD` などのファミリー名か別名を指定します。止めた、または却下したファミリーは除外されます。カタログと台帳の形式はスキルの SKILL.md を参照してください。
