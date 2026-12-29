---
layout: default
title: "Intraday Market State Builder"
grand_parent: 日本語
parent: スキルガイド
nav_order: 114
lang_peer: /en/skills/intraday-market-state-builder/
permalink: /ja/skills/intraday-market-state-builder/
generated: false
---

# Intraday Market State Builder
{: .no_toc }

同じ監視リストを2つの時点で再現し、遅れて届いた約定と訂正された足がいつ反映されるかを確認します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/intraday-market-state-builder.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/intraday-market-state-builder){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

14時35分15秒（UTC）に見た直近1分足の終値は101でした。同じ足を後で取得すると、終値は100.50です。当時の判断に使えたのはどちらでしょうか。この実験版スキルは、市場で取引が起きた時刻とデータを受信した時刻を分けて扱います。更新が止まった銘柄も含め、監視リストの登録順に結果を返します。

## 2. 前提条件

リポジトリのルートから Python 3.9 以上で実行します。サンプルは標準ライブラリだけで動き、外部通信はありません。自分のデータを使う場合は、銘柄の登録順、取引カレンダー、価格の調整基準、時刻付きの観測データを用意します。訂正データには訂正を受信した時刻を記録してください。約定と気配値は任意です。

## 3. 実行例

架空の取引日のデータを使い、サンプルに保存された時点と、その20秒後の状態を再現します。

```bash
python3 skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py \
  --input skills/intraday-market-state-builder/assets/replay.json
```

```bash
python3 skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py \
  --input skills/intraday-market-state-builder/assets/replay.json \
  --as-of 2025-01-10T14:35:35Z
```

どちらも標準出力に JSON を返します。保存するには `--output` で新しいファイルのパスを指定してください。

## 4. 仕組み

1. 指定時刻までに受信したデータを抽出します。訂正は受信した時点から反映します。
2. 確定足と形成中の足を分けます。直近の確定1分足の出来高を、過去の通常取引日の同じ1分間の出来高の中央値で割ります。比較する日数は `rvol_sessions` で指定します。
3. 足と気配値の鮮度を別々に確認します。気配値から約定の売買方向を推定できる場合も、方向が分からない出来高を別に示します。

## 5. サンプルで確認すること

`rows` の `BREAK` を見てください。事前に決めたピボットは100です。6本目の1分足は101.50を付けていますが、まだ形成中なので、直近の確定終値には5本目を使います。

| BREAK の観測項目 | 14:35:15 UTC | 14:35:35 UTC |
|---|---:|---:|
| 確定終値 | 101.00 | 100.50 |
| ピボットからの乖離率 | +1.00% | +0.50% |
| 確定した1分足の出来高 | 300株 | 400株 |
| 過去の中央値150株に対する出来高倍率 | 2.00倍 | 2.67倍 |
| 推定買い出来高 − 推定売り出来高 | +20株 | +13株 |
| 方向不明の出来高 | 10株 | 10株 |
| 最新の気配値の状態 | `ok` | `stale` |

14時35分11秒に成立した7株の約定は22秒に届き、足の訂正は30秒に届きます。指定時刻を25秒にすると、約定が反映されても確定終値はまだ101のままです。約定時点では新しかった気配値も、25秒時点ではサンプルで定めた有効期間の10秒を過ぎています。

一方、`BOUNCE` の直近5本の終値は49、47、45、47、49です。45から反発しても、始値50と比べると2%安で、ベンチマークの騰落率を3ポイント下回っています。反発の強さを市場全体と比較できます。

## 6. 出力の読み方

まず `coverage` で、指定した4銘柄中2銘柄に新しいデータがあることを確かめ、次に各行の `status` を確認します。残りの2銘柄も登録時の位置に残ります。`STALE` は最終更新が古いため `stale`、`EMPTY` はデータがないため `missing` と表示されます。最新のデータがある銘柄で `features.last`、`features.pivot_distance_pct`、`features.rvol` を確認します。計算できない値は `null` です。売買方向を推定した `flow.signed_volume` を読む前に、方向不明の出来高 `flow.unknown_volume` も確認してください。

## 7. 検証上の注意

時点を変えて比較するときは実行 ID と監視リストを固定します。実際の受信時刻が不明ならシミュレーションであることを明記します。次のコマンドで、架空の100、200、500銘柄を使ったローカル処理の所要時間を測れます。データ配信の遅延、モデル推論、注文送信の時間は含みません。

<!-- exec: offline ci -->
```bash
python3 skills/intraday-market-state-builder/scripts/benchmark.py
```

各回の結果で、対象銘柄の内訳（`coverage`）、追加データを取り込んで再計算した時間（`incremental_ms`）、一括計算の時間（`batch_ms`）を比較します。`batch_matches` は両方の出力が一致したかを示します。

## 8. 他のスキルとの連携

[VCP Screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) で候補を選びます。前営業日の通常取引終了後から当日の寄り付き前までに、[Breakout Trade Planner]({{ '/ja/skills/breakout-trade-planner/' | relative_url }}) のバッファを加える前のピボット、損切り価格、エントリー上限を固定します。監視画面には元の登録順を残し、順位付けは結果のコピーを使って別途行います。

[VCP Intraday Entry]({{ '/ja/skills/vcp-intraday-entry/' | relative_url }}) は事前に固定した計画と通常取引時間の確定5分足を独自に検証します。サンプルは過去2日分の1分足で出来高倍率を計算しています。ブレイクアウトの確認には、別途、通常取引日20日分の5分足が必要です。このスキルはエントリーの成功確率の推定や発注を行いません。

## 9. 問題が起きたら

終了コードが0でも、個別の行には `invalid`、`stale`、`missing` が含まれます。時刻、取引カレンダーの範囲、価格の調整基準を確認してください。終了コードが2なら標準エラー出力で入力やファイルの問題を確認します。指定時刻には UTC オフセットまたは `Z` が必要です。

## 10. 仕様と入力例

[入力仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/contract.md) · [売買方向の推定](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/flow.md) · [出力スキーマ](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/snapshot.schema.json) · [出力例](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/assets/snapshot.json) · [架空の入力例](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/assets/replay.json)
