---
layout: default
title: レジーム観測値を再現する
parent: 日本語
nav_order: 13
lang_peer: /en/regime-observations/
permalink: /ja/regime-observations/
---

# レジーム観測値を再現する

レポートのセッション日付だけでは、判断の前にそのレポートを見られたかどうかはわかりません。`scripts/market_regime_observations.py` は、保存済みの `market-breadth-analyzer` と `uptrend-analyzer` の JSON レポートについて、各値をいつ手元で利用できたかを記録します。照会では、指定した時刻までに利用できた値だけを返します。

このスクリプトは、指定したローカルのレポートファイルだけを読みます。データの取得、公開、発注は行いません。[市場レジーム日次確認]({{ '/ja/workflows/' | relative_url }}#market-regime-daily)のワークフロー、判断の差分、騰落スコアの履歴はこれまでどおり動きます。

## 書き出しと照会

```bash
python3 scripts/market_regime_observations.py export --store reports/regime_observations.jsonl \
  --breadth reports/market_breadth_2026-12-18_063000.json \
  --uptrend reports/uptrend_analysis_2026-12-18_063100.json
python3 scripts/market_regime_observations.py query --store reports/regime_observations.jsonl \
  --as-of 2026-12-18T14:00:00Z
```

`export` はレポートを書き出した直後に実行します。値を利用できた時刻は、`retrieved_at` と書き出し時刻のうち遅いほうになります。実際にレポートを見た時刻より後で書き出した場合は、`--report-available-at` に UTC の時刻を渡します。この時刻は `retrieved_at` より前や未来にはできず、記録には `operator_asserted` と残ります。`retrieved_at` を読めないレポートには、このオプションを使えません。

`--as-of` にはタイムゾーン付きの時刻が必要です。日付だけでは受け付けません。`--session YYYY-MM-DD` で1つのセッションに絞れます。後から `--report-available-at` で書き足すと、過去の時刻の照会結果に値が増えることがあります。以前の照会をそのまま再現するには、その照会の時刻を `--known-at` に渡します。それより後に書き出した記録は無視されます。

ファイルはオプションと一致している必要があります。騰落のレポートを `--uptrend` に渡すなど、逆に渡したものは受け付けません。存在しない保存先を照会すると、空の結果ではなくエラーになります。終了コードは、成功が0、レポートやオプションの値が不正なときが1、保存先を読めない、書けない、解析できないときが2です。

macOS と Linux では、書き出し中に `<store>.lock` をロックします。同時に2回書き出しても記録は失われません。

## 記録の形式

保存先は JSONL で、指標ごとに1行です。スキーマは `market-regime-observations/v1` です。

| 項目 | 意味 |
|---|---|
| `metric_id`, `definition`, `unit` | 測った内容。単位は `fraction_0_1`、8MA から 200MA を引いた符号付きの差の `fraction_difference`、`score_0_100`、`sectors` のいずれか |
| `metric_kind` | `raw_ratio`、`count`、`composite_score` のいずれか。生の比率と合成スコアは別の ID |
| `value`, `missing_reason` | 値。値がないときは `null` と理由 `absent_in_report`、`component_unavailable`、`not_numeric`、`no_components_available` のいずれか。欠けた値を0にはしない |
| `source_skill`, `source_session`, `source_timezone` | 元のレポート、`data_provenance.as_of` のデータセッション、セッションの日数を数えるタイムゾーン |
| `provider_published_at` | 提供元の公開時刻はわからないため、常に `null` |
| `retrieved_at`, `report_available_at`, `available_at`, `recorded_at` | UTC の時刻。照会の基準は `available_at` |
| `run_id`, `source_report_sha256`, `revision_id` | 実行の ID と、レポートファイルの SHA-256 |
| `coverage` | `evaluation_coverage` の判定と件数。ブロックがなければ `missing`、不正なら `invalid` |
| `flags` | `unverified_input`、`stale_session`、`mixed_run`、`incomplete_coverage`、`composite_partial`。照会で `stale_at_cutoff` が加わることがある |

指標の一覧です。

- 騰落: `breadth.index_8ma`、`breadth.index_200ma`、`breadth.ma_gap`、`breadth.composite_score`
- 上昇トレンド: `uptrend.ratio`、`uptrend.ratio_ma10`、`uptrend.sector_spread`、`uptrend.sectors_in_uptrend`、`uptrend.composite_score`

## 改訂とフラグ

同じレポートファイルをもう一度書き出しても何も追加されず、出力の `duplicate_reports_skipped` に表示されます。残るのは最初に書き出した記録です。別の `--report-available-at` で書き出し直しても変わりません。同じセッションの別のレポートは、新しい改訂として残ります。改訂を利用できる前の時刻で照会すると、前の値が返ります。

照会の時刻までに見える改訂からは、次の順で1つを選びます。まず `unverified_input` のない改訂を優先し、次に `retrieved_at` が新しいもの、次に `available_at` が遅いもの、最後に保存先で後の行を選びます。古いレポートを後から書き出しても、新しいレポートの値は置き換わりません。結果には `revisions_visible`、`superseded_revision_ids`、`conflicting_values` が付きます。セッションを読めない記録は、ほかのレポートとまとめません。

各フラグの意味です。

- `unverified_input`: `data_provenance` がない、不正である、`retrieved_at` が書き出し時刻より後である、またはセッションが取得日より後です。`source_session` が `null` になるのは、`as_of` を読めないときだけです。
- `stale_session`: セッションが、値を利用できた日より `--max-age-days` を超えて古いことを示します。既定は暦日で3日で、`source_timezone` で数えます。
- `stale_at_cutoff`: 照会の時刻の日付より、照会の `--max-age-days` を超えて古いセッションに、照会が付けます。
- `mixed_run`: 実行 ID のないレポートがあるか、同じセッションの騰落と上昇トレンドの値が別の実行から来ています。書き出しでは1回の書き出しの中で、照会では書き出しをまたいで判定します。2つのレポートの片方しかないセッションには付きません。
- `incomplete_coverage`: カバレッジのブロックがない、不正である、または `partial` か `not_evaluable` です。
- `composite_partial`: 合成スコアにだけ付きます。すべての構成要素がそろわずに計算されたか、構成要素の数がレポートに書かれていないことを示します。uptrend-analyzer は使えない構成要素を中立の50として数え、market-breadth-analyzer は残りの構成要素で重みを配分し直します。構成要素が1つもないときは、スコアを `no_components_available` として欠損にします。

フラグが付いても記録は消えません。その値を使うかどうかは、再現する側で判断します。
