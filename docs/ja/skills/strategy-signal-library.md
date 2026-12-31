---
layout: default
title: "Strategy Signal Library"
grand_parent: 日本語
parent: スキルガイド
nav_order: 119
lang_peer: /en/skills/strategy-signal-library/
permalink: /ja/skills/strategy-signal-library/
generated: false
---

# Strategy Signal Library
{: .no_toc }

終値は直前3営業日の高値を上回ったか。その時点で出来高は届いていたか。判断時刻までに使えたデータをたどり、当時の判定を再現します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-signal-library.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-signal-library){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. ある日の判断を再現する

2025年3月11日、架空の銘柄 `DEMO` は高値15を付け、13で引けました。米国東部時間16時05分に、直前3営業日の高値10、12、11と終値を比較します。当日を含めると基準が12から15に変わり、判定が逆転してしまいます。

| 条件 | 16時05分の計算 | 判定 |
|---|---|---|
| `breakout` | 13 > 12 | `TRUE` |
| `volume_gt` | 240 ÷ 120 > 2 | `FALSE` |
| `volume_gte` | 240 ÷ 120 ≥ 2 | `TRUE` |

直前3営業日の出来高は100、120、140で、平均は120です。当日は**ちょうど2倍**でした。「2倍を超える」と「2倍以上」では、同じデータでも判定が変わります。

## 2. 実行環境を準備する

Python 3.9以上と、`America/New_York` を含むIANAタイムゾーンデータベースが必要です。サンプル期間中に米国の夏時間が始まるため、現地の判断時刻は16時05分のまま、UTCとの時差が変わります。リポジトリのルートから実行してください。ローカルファイルだけを使い、APIキーは不要です。

## 3. 4つのコマンドを試す

実行ごとに未使用の出力先を指定します。`list` で利用できる指標と演算子を確認し、`validate` で設定とデータを検査します。`evaluate` は全件の結果を書き出し、`explain` は指定した1件の判定を入力から再現します。

<!-- exec: offline -->
```bash
python3 skills/strategy-signal-library/scripts/signals.py list
python3 skills/strategy-signal-library/scripts/signals.py validate --study skills/strategy-signal-library/assets/example/study.json
python3 skills/strategy-signal-library/scripts/signals.py evaluate --study skills/strategy-signal-library/assets/example/study.json --output-dir reports/signal-library
python3 skills/strategy-signal-library/scripts/signals.py explain --study skills/strategy-signal-library/assets/example/study.json --instrument DEMO --session 2025-03-11 --signal breakout
```

## 4. 判定の根拠をたどる

`explain` の出力にある `decision.current_inputs` を見ます。左辺を見ると、16時の終値13が16時01分に入手できたと分かります。右辺には基準値の計算に使った日足が並びます。判断時刻ちょうどに届いたデータは使用できます。当日分が16時05分01秒に届いた場合、直前3営業日の最高値は12と分かりますが、表の3条件はすべて `UNKNOWN` です。遅れて届いた値は判定の説明にも表示されません。

最も早く約定できる時点を翌営業日の寄り付きと定めています。このスキルの用途は過去の条件の検証です。約定のシミュレーション、利益の推計、売買の推奨は行いません。

## 5. 計算期間を選ぶ

`lag_bars` は取引日カレンダーに沿って数えます。1なら計算の基準日は1営業日前です。その日のデータが欠けていても、さらに前の日にずらすことはありません。

| 指標 | 期間をn営業日としたときの計算 |
|---|---|
| `I-RETURN` | n期間の単純リターン。終値がn＋1個必要です。 |
| `I-SMA` | 基準日の確定した終値を含むn営業日の単純移動平均 |
| `I-DONCHIAN` | 基準日を除く直前n営業日の最高値または最安値 |
| `I-RSI` | n期間の値動きで初期化し、指定回数だけ平滑化してから使うWilder方式のRSI。横ばいが続く場合は50です。 |
| `I-RV` | n個の単純リターンの標本標準偏差。年率換算する場合は、年間観測回数の平方根を掛けます。 |
| `I-VOLUME-RATIO` | 基準日の出来高を、直前n営業日の平均出来高で割った値 |

上抜けを表す `cross_above` では、前回と今回の両方で比較できる必要があります。前回はその日の基準値以下、今回は今回の基準値を超えたときに成立します。遅れて届いたデータで過去の判定をさかのぼって変更することはありません。

## 6. 出力を読む

まず `reports/signal-library/coverage.json` を開き、`by_signal` で条件ごとの成立・不成立・判定不能の件数を、`unknown_reasons` で判定不能の理由を確認します。架空例では4営業日×8条件で32件です。うち20件は過去のデータが足りず、判定できた12件の内訳は成立9件、不成立3件です。成立率を示すときは判定できた件数も添えてください。

- `signals.jsonl` には、対象銘柄・判断時刻・条件ごとに1行ずつ記録されます。値、基準値、単位、参照期間、最後の入力が届いた時刻を一緒に確認します。
- `signal-catalog.json` には指標のパラメータ、演算子のバージョン、再利用できるルールIDが入ります。ルールの変更とデータの改訂を区別できるよう、ルールIDと `coverage.json` の `data_sha256` の両方を残します。

## 7. 手元のデータに置き換える

サンプルの設定をコピーし、[Trade Hypothesis Ideator]({{ '/ja/skills/trade-hypothesis-ideator/' | relative_url }}) で設計した日足の指標を指定します。指標ごとに用途、計算期間、遅延、単位、数値の尺度を明示します。小数で表すリターンなら2%は `0.02` です。比較には[入力仕様v1](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/contract.md)で定義された演算子を使い、すべての日時にUTCとの時差を含めます。

[日足データの書式](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/panel-input.md)に沿って、取引日一覧、銘柄を一意に識別する固定ID、四本値と出来高、価格の調整方法、データの改訂版、各ファイルに一致するハッシュ値を用意します。必要な記録が欠けている場合は、検証前に提供元に確認してください。私有データを使った研究はローカルに保管します。

## 8. 対象銘柄の範囲を確認する

1銘柄なら `single`、複数銘柄をそれぞれ独立に調べるなら `independent` を使います。どちらも当時の銘柄群を網羅していたかどうかは未確認です。`historical_universe` には時点ごとの構成銘柄と、それらのデータに対応した [Data Quality Checker]({{ '/ja/skills/data-quality-checker/' | relative_url }}) の検査結果が必要です。警告も確認してください。構造の検査だけでは、提供元の過去データが完全かどうかまでは分かりません。

## 9. 判定不能の理由を調べる

| 理由 | 確認すること |
|---|---|
| `WARM_UP` | 計算期間、遅延、初期化後の平滑化に必要な過去データがあるか。 |
| `MISSING_SESSION` | 取引日一覧から日付を削らず、欠けた日のデータを提供元に確認する。 |
| `LATE_INPUT` | データを入手できた時刻が当初の判断時刻に間に合ったか。 |
| `ZERO_DENOMINATOR` | 過去の平均出来高がゼロか。平均が正で当日の出来高だけがゼロなら、比率はゼロと計算できる。 |
| `NO_PREVIOUS` | 交差の判定に必要な前回の比較があるか。 |

`UNKNOWN` は `FALSE` と区別して記録します。入力検査で価格の調整方法や改訂版、ハッシュ値が一致しない場合は、元データと設定の対応を確認してからやり直してください。

## 10. 先読みがないか検証する

[Lookahead Bias Tester]({{ '/ja/skills/lookahead-bias-tester/' | relative_url }}) を使い、判断日より後の日足を削除したり別の値に置き換えたりしても、判断日までの数値と判定が変わらないことを確かめます。[指標の定義と再現テスト](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/indicators.md) に移動平均を使った例があります。
