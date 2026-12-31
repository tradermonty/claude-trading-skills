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

**このバージョン（1.0.0）の制約。** 実際の実行の多くは `INSUFFICIENT_EVIDENCE` か `HOLD` で終わります。`SHADOW_REVIEW_CANDIDATE` に到達できるのは証拠がそろった場合だけです。検証済みの戦略系列と比較対象、完全な試行台帳、摂動と感度の証拠、上回った同一エクスポージャーの対照、十分に狭いペア区間が必要です。ストレス期間が必要なのは、目的がヘッジ、リバウンド、リスク抑制の場合か、`required_checks` に A9 を含める場合だけです。意味するのは、将来向けのペーパー観察に限って人が見直してよい、ということだけです。取引の承認ではなく、レポートには引き続き `NOT_AUTHORIZED` と出ます。

供給された系列から計算するもの: 指標、ブロック長感度つきの定常ブートストラップによるペア区間、損益分岐コスト、集中度、エクスポージャー一致の対照との比較、ストレス期間、ポートフォリオの数値、試行数が分かる場合の Deflated Sharpe。`max_drawdown` の区間は歪みありと表示し、改善の否定や ARCHIVE の根拠にはしません。

取り込むだけで再計算しないもの: 試行台帳、摂動・再実行・感度の証拠、および `backtest-expert`、`manifoldbt-backtester`、`data-quality-checker` の研究パネル、`residual-edge-analyzer`、`edge-strategy-reviewer`（JSON のみ）、定量リサーチ計画のレポート。取り込んだ値は `imported` と表示し、そのファイルが示す入力にだけ当てはまります。ハッシュはどのファイルを読んだかを示すだけで、中身の正しさは保証しません。形式が不正、不一致、または古いファイルは隔離され、クラッシュしません。

取り込みスキーマがないため `NOT_TESTED` のままのもの: タイムスタンプの追跡、価格の入手可否、キャパシティ、借株、資金調達。`full_audit` に到達するのは、凍結ルール、環境、コード、データ、シード、再計算した再実行、摂動がすべて列挙され結び付いている場合だけです。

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

`assets/examples/` に 5 つの例があります。いずれも合成データの入力と、CLI が出力した期待結果を含みます。

- `quick-review`: 要約とスクリーンショットのみ。`quick_review_only` により `INSUFFICIENT_EVIDENCE` で終わります。
- `standard-hold`: 合成系列による標準監査の全工程。試行履歴、摂動、感度、対照が未提出のため `HOLD` で終わります。
- `stopping-rule-archive`: 検証済みの証拠で、事前宣言したドローダウン上限を超過します。`ARCHIVE` で終わります。
- `illustrative-timing-hold`: フルエクスポージャーのベンチマークと 70% の対照に対するタイミング戦略。ベンチマークには明確に勝ちますが対照と区別できず、`HOLD` で終わります。
- `standard-positive`: 証拠がそろった合成例。`SHADOW_REVIEW_CANDIDATE` で終わります。ペーパー観察のための人による見直しを意味するだけです。

Python を使わないクイックレビューは `references/quick-review.md` に従います。

## 6. 出力の読み方

`audit.json` が正本です。`disposition`、`blocking_reasons` の全項目、`missing_evidence`、`next_actions` の順に読みます。`checks` にはチェックごとにプローブ単位の詳細があります。A2 `declared_clock` と A3 `dividend_treatment` の PASS は「宣言どおりで内部的に整合しているが、独立には検証していない」という意味です。`trade_authorization` は常に `NOT_AUTHORIZED` です。

### 特定の年や危機、少数の反発局面に成績が偏っていないか

ある危機でだけヘッジが効いたために、最大ドローダウンが上限内に収まっているかもしれません。影響を調べるには、マニフェストの最上位で必要な分析を指定します。次の例では `stress_windows` とエピソードの CSV を登録済みとします。

```json
{
  "leave_one_out": ["calendar_year", "stress_window", "top_episodes"],
  "top_episode_k": 2
}
```

- `calendar_year` は暦年を 1 年ずつ除外します。特定の年だけで利益を稼いだ場合、その年の中で利益が多くの日に分散していても影響が分かります。
- `stress_window` は宣言した危機の期間を、初日と最終日を含めて 1 件ずつ除外します。各期間に両系列共通のリターンが 5 日分以上必要です。結果を見てから選んだ期間の分析は探索的なものとして扱います。
- `top_episodes` は超過リターンへの寄与が最大の局面を除外し、次に上位 2 件をまとめて除外します。除外する件数の上限 `top_episode_k`（1～50）は結果を見る前に決め、この分析を使わない場合は省きます。`rebound-episode-analyzer` の `auditor_episodes.csv` または列名が `entry_date,exit_date` の CSV を登録します。各局面は開始日の終値を起点に、翌営業日から終了日までのリターンを対象とします。対象リターンの重複は認めません。実績で順位を決めるため、常に探索的な分析です。

A7 の表で、除外前後の超過リターンと両系列のシャープレシオを比較します。主指標の改善幅が最低基準を満たすか、戦略の最大ドローダウンが上限内に収まるかも確認します。算出できない比率は未定義です。除外後に残るリターンが 126 日分未満なら未検証となります。

戦略と比較対象から同じ日付を除外し、残りのリターンを時系列順につないで複利計算します。ポジションは再構築しません。この感度分析を追加しても、元の監査のブロッカーや最終判定は変わりません。`leave_one_out` と `top_episode_k` を省くと従来どおりの出力になります。[マニフェストの設定例](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trading-strategy-auditor/references/manifest-schema.md#optional-a7-sensitivity)も参照してください。

### 1つのシナリオが宣言した目標をすべて満たすか

リターンの下限を超える配分と、ドローダウンの上限内に収まる配分は別々かもしれません。1つの固定したシナリオが両方を満たすか、それぞれあとどれだけ余裕があるかを見るには、マニフェストに `objective_comparison` を追加します。各目標の識別子、方向、しきい値、単位は結果を見る前に宣言します。各行には同じ期間、資本、カレンダー、コストモデルを使い、実行 ID は行ごとに別のものにします。ストレス検証も、それぞれ独自の実行 ID を持つ別の行にします。

しきい値は数値で入力し、ドローダウンはゼロ以上の損失率で表します。シナリオ ID や実行 ID の欠落・重複、目標の形式エラー、件数上限による省略がある場合は合格になりません。各行の基準日は監査基準日以前に設定します。

各行は `met`、`unmet`、`indeterminate` のいずれかです。分かっている未達は `unmet` です。指標の欠落、単位の不一致、日付の不一致、必要なストレス検証の未実施は、合格を妨げます。ほかの条件がすでに失敗していても、欠落した項目は表示します。符号付きの余裕は、その目標自身の単位での余地です。正の値はしきい値を超えていることを意味します。ドローダウンは正の損失のままで、小さいドローダウンほど余裕が大きくなります。結果を見てから追加した目標は探索的と表示され、合格にはなりません。

この表は比較だけを行います。A1 から A10、ブロッカー、最終判定、`trade_authorization` は変わりません。`trade_authorization` は引き続き `NOT_AUTHORIZED` です。このキーを省くと、レポートは従来どおりです。[判定ルール](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trading-strategy-auditor/references/audit-checklist.md#optional-objective-comparison)も参照してください。

## 7. ヒントとベストプラクティス

- 主指標、比較対象、最小の意味ある改善幅、停止ルールを、テスト前に確定して `claim.provenance` に記録します。後付けの基準では結果は HOLD が上限になります。
- フローを調整済みの `net_return` 系列か、フローのない NAV 系列を渡します。グロスのリターンは拒否されます。
- 区間がゼロをまたぐことを、効果なしの証明として扱わないでください。
- ハッシュ化した後で CSV を編集しないでください。ハッシュ不一致の成果物は隔離されます。

## 8. 他のスキルとの組み合わせ

`strategy-research-pipeline` ワークフローのステップ 4 の後に、任意で実行します。ワークフロー定義は変更していないため、単独で呼び出します。入力は `backtest-expert`、`manifoldbt-backtester`、`residual-edge-analyzer`、または日次系列を出力する任意のツールから得られます。各ツールのレポートはアダプタで取り込めます。詳細は `references/upstream-adapters.md` を参照してください。再設計が必要な理由がある HOLD または ARCHIVE では、次のアクションに `strategy-pivot-designer` を挙げます。

## 9. トラブルシューティング

| 症状 | 原因と対処 |
|---|---|
| 終了コード 2 | マニフェストが読めない、キーが重複している、有限でない数値がある、または `schema_version` が誤っています。JSON を修正してください。 |
| `artifact_quarantined:sha256_mismatch` | ハッシュ化後にファイルが変わっています。ハッシュを再計算し、変更内容を確認してください。 |
| `artifact_quarantined:scope_mismatch` | 成果物の適用範囲が主張（実行 ID、期間、単位）と一致していません。そろえてください。 |
| `series_probe_failed:<probe>` | CSV が日次系列スキーマに違反しています。`references/daily-series-schema.md` を参照してください。 |
| `reproduction_unresolved` | 報告値に規約がないか、再計算値と異なります。規約キーを宣言してください。 |
| 多数の `*_not_tested` ブロッカー | 証拠が提出されていません。ブロッカーに、そのチェックを可能にするファイルの種類が示されます。 |
| `artifact_quarantined:binding_mismatch` または `stale_panel_hash` | 上流ファイルが実行や固定したハッシュと一致しません。この実行から再生成してください。 |

## 10. リファレンス

- `skills/trading-strategy-auditor/SKILL.md`
- `references/manifest-schema.md`、`references/daily-series-schema.md`、`references/audit-checklist.md`、`references/report-schema.md`
- `references/upstream-adapters.md`、`references/evidence-import-schemas.md`、`references/quick-review.md`
- `assets/manifest-template.json`
