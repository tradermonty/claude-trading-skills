---
layout: default
title: "Trading Strategy Auditor"
grand_parent: 日本語
parent: スキルガイド
nav_order: 105
lang_peer: /en/skills/trading-strategy-auditor/
permalink: /ja/skills/trading-strategy-auditor/
generated: false
---

# Trading Strategy Auditor
{: .no_toc }

完了したバックテストを、フォワードテストの前に独立して監査します。各証拠ファイルを SHA-256 と適用範囲で実行に結び付け、日次の NAV またはリターン系列から指標を再計算し、1 つの研究上の処分（INVALID_BACKTEST、INSUFFICIENT_EVIDENCE、ARCHIVE、HOLD、SHADOW_REVIEW_CANDIDATE）と、結論を変えうる最小のテストを出力します。実取引の承認は一切行いません。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trading-strategy-auditor.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trading-strategy-auditor){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

バックテストの後に「このテストは実際に何を立証したか、次に何をすべきか」を判定します。再現性、データと約定の健全性、追加的な効果、ポートフォリオへの寄与を別々に答え、他ツールの品質スコアや `DEPLOY` 判定がブロッカーを上書きすることはありません。

**このバージョン（1.0.0-pr1）の制約。** 実際の実行の多くは `INSUFFICIENT_EVIDENCE` か `HOLD` で終わります。全ファイルをそろえた標準監査でも、未実装のチェックが残るため `HOLD` になります。`SHADOW_REVIEW_CANDIDATE` には到達できず、達成モードは `standard_audit` が上限です。

実装済み: マニフェストと成果物の結び付け、日次系列の検証、累積リターン・CAGR・最大ドローダウン・シャープレシオの再計算、報告値と再計算値の比較、約定の妥当性と取引件数の突合、宣言された売買時刻、トータルリターンの扱い、ストレス期間とポートフォリオ対の数値、`risk_limit_breached` の停止ルール、目的別の入力チェック。

後続バージョンで追加し、現在は `NOT_TESTED` として報告するもの: ペア・ブートストラップ区間、Deflated Sharpe と試行台帳の取り込み、摂動・再実行・感度証拠の取り込み、5 つの上流アダプタ、エクスポージャー一致の対照、集中度とコストのストレス。これらのファイルはハッシュ検証のみ行い、`hash_checked_unprocessed` として一覧に出します。

## 2. 前提条件

- Python 3.9 以降。CLI は標準ライブラリのみを使用します。
- API キーもネットワークも不要です。
- JSON マニフェストと、そこで宣言したファイル。戦略の日次 NAV またはネットリターン CSV を用意し、比較を主張する場合は比較対象の系列も用意します。

## 3. クイックスタート

```bash
python3 skills/trading-strategy-auditor/scripts/audit.py \
  --manifest skills/trading-strategy-auditor/assets/examples/standard-hold/manifest.json \
  --output-dir reports/
```

`reports/trading_strategy_audit_<manifest sha12>/` に `audit.json`、`audit.md`、`audit.html` を書き出します。終了コード 0 は、処分にかかわらずレポートを書いたことを示します。1 は出力または内部エラー、2 は使い方の誤りまたは使用不能なマニフェストです。

## 4. 仕組み

1. マニフェストを検証します。スキーマの問題は `manifest_invalid` ブロッカーになり、全チェックは `NOT_TESTED` のままです。
2. 宣言された成果物を安全に読み込みます（相対パス、シンボリックリンク禁止、通常ファイルのみ、サイズ上限）。SHA-256 を検証し、適用範囲を主張に結び付けます。
3. 各日次系列を検証し、`math.fsum` とインデックス順の積で指標を再計算するため、出力は決定的です。
4. 報告された指標を、宣言された規約・許容誤差・重要性しきい値のもとで再計算値と比較します。
5. チェック A1 から A10 を評価します。各プローブには要件クラスと証拠の出所が付きます。
6. 処分ルールを順に適用し、最初に一致したものを採用します。INVALID_BACKTEST、INSUFFICIENT_EVIDENCE、ARCHIVE、HOLD、SHADOW_REVIEW_CANDIDATE の順で、どれにも当たらなければ HOLD にフォールバックします。
7. 伏せ字処理を行い、パース済みの JSON のみから Markdown と HTML を生成します。

## 5. 使用例

`assets/examples/` に 3 つの例があります。いずれも合成データの入力と、CLI が出力した期待結果を含みます。

- `quick-review`: 要約とスクリーンショットのみ。`quick_review_only` により `INSUFFICIENT_EVIDENCE` で終わります。
- `standard-hold`: 合成系列による標準監査の全工程。後続チェックが未実装のため `HOLD` で終わります。
- `stopping-rule-archive`: 検証済みの証拠で、事前宣言したドローダウン上限を超過します。`ARCHIVE` で終わります。

Python を使わないクイックレビューは `references/quick-review.md` に従います。

## 6. 出力の読み方

`audit.json` が正本です。`disposition`、`blocking_reasons` の全項目、`missing_evidence`、`next_actions` の順に読みます。`checks` にはチェックごとにプローブ単位の詳細があります。A2 `declared_clock` と A3 `dividend_treatment` の PASS は「宣言どおりで内部的に整合しているが、独立には検証していない」という意味です。`trade_authorization` は常に `NOT_AUTHORIZED` です。

## 7. ヒントとベストプラクティス

- 主指標、比較対象、最小の意味ある改善幅、停止ルールを、テスト前に確定して `claim.provenance` に記録します。後付けの基準では結果は HOLD が上限になります。
- フローを調整済みの `net_return` 系列か、フローのない NAV 系列を渡します。グロスのリターンは拒否されます。
- 区間がゼロをまたぐことを、効果なしの証明として扱わないでください。
- ハッシュ化した後で CSV を編集しないでください。ハッシュ不一致の成果物は隔離されます。

## 8. 他のスキルとの組み合わせ

`strategy-research-pipeline` ワークフローのステップ 4 の後に、任意で実行します。ワークフロー定義は変更していないため、単独で呼び出します。入力は `backtest-expert`、`manifoldbt-backtester`、`residual-edge-analyzer`、または日次系列を出力する任意のツールから得られます。これらのレポート用アダプタは次のリリースで追加します。再設計が必要な理由がある HOLD または ARCHIVE では、次のアクションに `strategy-pivot-designer` を挙げます。

## 9. トラブルシューティング

| 症状 | 原因と対処 |
|---|---|
| 終了コード 2 | マニフェストが読めない、キーが重複している、有限でない数値がある、または `schema_version` が誤っています。JSON を修正してください。 |
| `artifact_quarantined:sha256_mismatch` | ハッシュ化後にファイルが変わっています。ハッシュを再計算し、変更内容を確認してください。 |
| `artifact_quarantined:scope_mismatch` | 成果物の適用範囲が主張（実行 ID、期間、単位）と一致していません。そろえてください。 |
| `series_probe_failed:<probe>` | CSV が日次系列スキーマに違反しています。`references/daily-series-schema.md` を参照してください。 |
| `reproduction_unresolved` | 報告値に規約がないか、再計算値と異なります。規約キーを宣言してください。 |
| 多数の `*_not_tested` ブロッカー | このバージョンでは想定どおりです。後続リリースで取り込む証拠の一覧を示しています。 |

## 10. リファレンス

- `skills/trading-strategy-auditor/SKILL.md`
- `references/manifest-schema.md`、`references/daily-series-schema.md`、`references/audit-checklist.md`、`references/report-schema.md`
- `references/upstream-adapters.md`、`references/evidence-import-schemas.md`、`references/quick-review.md`
- `assets/manifest-template.json`
