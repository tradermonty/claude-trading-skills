---
layout: default
title: "Breakout Breadth Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 81
lang_peer: /en/skills/breakout-breadth-analyzer/
permalink: /ja/skills/breakout-breadth-analyzer/
generated: false
---

# Breakout Breadth Analyzer
{: .no_toc }

米国株で直近に63営業日の高値を抜けた銘柄のうち、5営業日後にもコスト控除後の利益が残った割合を測ります。値は、指定した取引日の寄り付き前に分かる情報だけで計算します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">計算はAPI不要</span>
<span class="badge badge-optional">FMP任意</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/breakout-breadth-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/breakout-breadth-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

このスキルは「いまの相場は、高値を抜けた株が報われやすい地合いか」という問いに答えます。計算するのはブレイクアウト成功率で、系列名は `s5_20` です。

- **イベント**は、終値が直前63営業日の日中高値の最大値を厳密に上回った米国株です。
- 仮想の購入は翌営業日の始値で、結果はイベントから5営業日後の終値で判定します。売買それぞれに片道10bpsのコストを差し引きます。
- 取引日 D については、結果が D−20〜D−1 に確定したイベントをすべて集めます。成功数を有効件数で割り、その前の20営業日、つまり D−40〜D−21 の率と比べます。

この規則は、Alpha Discovery Lab 第8回の研究の基準系列を再現するものです。成功率は過去のイベントの割合です。次の銘柄が上がる確率ではなく、売買のシグナルでもありません。利益と損失の大きさを測っていないので、50%は損益分岐点でもありません。

スキル台帳では、状態を `experimental` として登録しています。注文を出したり、戦略を自動で変えたりはしません。

---

## 2. 前提条件

| 項目 | 要件 |
|---|---|
| Python | 3.9 以上と、リポジトリ共通の取引所カレンダーである `pandas-market-calendars`。Parquet を読むときだけ、`pandas` と `pyarrow` などの Parquet エンジンが必要です |
| APIキー | オフラインの経路では不要です。FMP での日次更新にだけ `FMP_API_KEY` が必要です |
| データ | 次のどれか1つ。研究用のイベント CSV と取引カレンダー。日足と時点別の銘柄リストと取引カレンダー。FMP で使う銘柄リストの指定 |

```bash
pip install -r skills/breakout-breadth-analyzer/requirements.txt
```

---

## 3. クイックスタート

同梱の合成サンプルで実行します。通信もAPIキーも要りません。

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --output-dir reports/
```

`--as-of` を省くと、データの最終日の翌営業日を使います。サンプルでは 2025-07-21 です。サンプルは上昇傾向を持たせて作った架空のデータなので、数字は相場について何も示しません。

---

## 4. 仕組み

### 入力の経路

| 経路 | 指定するオプション | 補足 |
|---|---|---|
| 研究の再現 | `--events` と `--calendar` | 列が `security,symbol,signal,close,pivot,open,c5` のイベント CSV を読みます。オフラインで動きます |
| ローカルの日足 | `--daily-bars`、`--universe`、`--calendar` | 日足は `date,security_id,symbol,open,high,close`、銘柄リストは `snapshot_date,security_id,symbol` です。オフラインで動きます |
| FMP での日次更新 | `--fmp` に加えて `--universe`、`--current-constituents`、`--current-symbols-file` のどれか | `FMP_API_KEY` が必要です。日足はキャッシュし、新しい日の分だけを取り足します |

### 規則

| 項目 | 規則 |
|---|---|
| イベント日 t | 終値が、直前63営業日の日中高値の最大値を厳密に上回ること。63本すべてが有効である必要があります |
| 再検出 | 同じ銘柄は、前回採用した日から20営業日以上たってから再び採用します。採用しなかった日では数え直しません |
| 銘柄リスト | t の日付のリストは、t より後から次のリストの日付までのシグナルに使います |
| 成功 | `close[t+5] * 0.999 > open[t+1] * 1.001`。同値は失敗です |
| D の集計窓 | 結果の確定日が D−20〜D−1 のイベントを、1件ずつ同じ重みで数えます。日ごとの率の平均は使いません |

### 時点管理と品質の確認

- D 以降の日付のデータが、D の値を変えることはありません。データ最終日の翌営業日の値も、集計窓からそのまま読み、余分にずらしません。
- 取引カレンダーは取引所の営業日と照合します。週末や休場日を `--as-of` に指定するとエラーになり、近くの営業日を案内します。
- 価格が欠けたイベントは除外し、件数を報告します。前後の日の価格で埋めることはしません。
- 市場全体のデータ欠損を「イベント0件」と見せないようにしています。日足の経路では、D に影響しうるすべての営業日について価格の取得率を調べます。基準を下回る日があれば、状態は `DATA_INCOMPLETE` になります。
- FMP の系列は、固定した起点日 `--anchor` から計算します。そのため、20営業日の再検出の数え方が、実行した日やキャッシュの古さで変わりません。

---

## 5. 使用例

### 例1：研究データで1日分を再現する

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --events "$ADL08/p8/breakouts.csv" --calendar "$ADL08/p8/spy.csv" \
  --as-of 2022-06-15 --output-dir reports/bsr
```

研究パッケージを使うと、有効件数201件中84件が成功で、成功率は41.79%、状態は `BELOW_50` になります。

### 例2：ローカルの日足から日次の履歴を作る

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --from 2025-06-12 --to 2025-06-17 --output-dir reports/
```

### 例3：自分の銘柄リストで FMP の日次更新をする

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --fmp --universe universe_snapshots.csv --universe-name my_universe \
  --output-dir reports/
```

`--current-constituents sp500` のような現在の構成銘柄リストは、明示して選んだときだけ使えます。今の構成銘柄を過去すべてに当てはめるので、上場廃止になった銘柄が抜け落ちます。出力には生存者バイアスの警告が付きます。

### 例4：自然文での依頼

- 「最近のブレイクアウト成功率を見て。今朝は何件中何件が成功？」
- "How often have US stock breakouts followed through lately?"

---

## 6. 出力の読み方

実行するたびに、`breakout_breadth_<series>_<date>.json`、`.md`、`breakout_breadth_history_<series>_<from>_<to>.csv` を書き出します。

| 状態 | 条件 | 研究用の倍率 |
|---|---|---|
| `AT_OR_ABOVE_50` | n が30以上で、成功率が50%以上 | 1.0 |
| `BELOW_50` | n が30以上で、成功率が50%未満 | 0.5 |
| `INSUFFICIENT_DATA` | n が30未満、営業日が25日に満たない（集計窓20日と結果確定までの5日）、または履歴が検出の準備期間より短い | null |
| `DATA_INCOMPLETE` | 価格の取得率の不足、取得失敗が上限を超えた、または基準の ETF に欠けた営業日がある | null |

- `rate` は0から1の値で、`change_pp` の単位はパーセントポイントです。null は、n が0の場合など、計算できないことを表します。前の期間には40営業日と結果確定までの5営業日が必要なので、45営業日がそろうまで `previous_rate` と `change_pp` は null です。
- 入力ファイルの列名は、前後の空白を取り除いた後で重複してはいけません。同じ列名が2つあると、片方がもう片方を黙って上書きしてしまうため、終了コード2で止めます。
- `excluded` は価格の不備で除外したイベントの数です。`unconfirmed` は、シグナルは出たものの D の寄り前にはまだ結果が確定していないイベントの数です。
- 研究用の倍率は、新規に買う金額の調整にだけ使う研究上の出力です。保有中の銘柄には使いません。`--simulation-reproduction` を付けると、n が30未満のときに1.0を返す研究の規則を再現します。この場合も、観測した成功率は書き換えません。
- イベント CSV だけを入力した場合、`--events-through` でファイルがどこまで揃っているかを示さない限り、`data_through` は null になります。

---

## 7. Tips & ベストプラクティス

- 数字より先に、状態と警告を読みます。有効件数が1〜29件のときの成功率は参考値として扱います。
- 銘柄リストは、時点ごとに作ったものを使うのが基本です。銘柄リストが違えば別の系列（`s5_20__<name>`）になるので、研究の系列とは比べません。
- キャッシュは消さずに残します。FMP での2回目以降は、新しい日の分だけを取得します。
- 別の設定のほうがバックテストの成績が良かったという理由で、既定の規則を変えないでください。

---

## 8. 他スキルとの連携

| スキル | 組み合わせ方 |
|---|---|
| [Market Breadth Analyzer]({{ '/ja/skills/market-breadth-analyzer/' | relative_url }}) | 移動平均線を使って相場への参加の広がりを測ります。このスキルは、ブレイクアウトが実際に続いているかを測ります |
| [VCP Screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) と [Breakout Trade Planner]({{ '/ja/skills/breakout-trade-planner/' | relative_url }}) | 個別銘柄のブレイクアウトを探し、計画を立てます。このスキルの値は、そうした新規エントリーの金額を考えるときの地合いの目安になります |
| [CANSLIM Screener]({{ '/ja/skills/canslim-screener/' | relative_url }}) と [Relative Strength Ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }}) | 候補の一覧を、いまのブレイクアウトの地合いと合わせて見ることができます |

どれも手作業での組み合わせです。このスキルはワークフローには組み込まれていません。

---

## 9. トラブルシューティング

| 症状 | 対応 |
|---|---|
| `as_of ... not a trading session` | メッセージに示された営業日のどちらかを指定します |
| `as_of ... beyond the data` | データを更新するか、データ最終日の翌営業日を指定します |
| `does not match the exchange calendar` | カレンダーに休場日が入っているか、営業日が抜けています。取引所の営業日から作り直します |
| `DATA_INCOMPLETE` | もう一度取得し、`fetch.failures` を確認してから再実行します。倍率は報告しません |
| `series_anchor_mismatch` | キャッシュが別の起点日で作られています。新しい `--universe-name` を使うか、そのキャッシュのフォルダを削除します |
| FMP から HTTP 429 | クライアントが再試行し、記録を残します。`--workers` を下げる、`--min-interval` を上げる、`--max-requests` を設定する、のいずれかで対応します |
| `pandas-market-calendars` がない | `requirements.txt` をインストールします。終了コード2で終わり、必要なファイルを案内します |

---

## 10. リファレンス

| ファイル | 内容 |
|---|---|
| `SKILL.md` | 経路、手順、結果の読み方、失敗時の対応 |
| `references/methodology.md` | 正確な規則、品質の規則、研究の背景と限界 |
| `references/input-schema.md` | 入力と出力のスキーマ |
| `scripts/analyze_breakout_breadth.py` | CLI |
| `scripts/reconcile_research.py` | 研究パッケージから系列を計算し直し、`rates.csv` と照合します |
| `assets/sample/` | 合成した日足、銘柄リスト、取引カレンダー |

公開時の検証として、2,955銘柄、56,720件のイベントから研究の系列を計算し直しました。2020-01-02〜2026-12-04 の1,741営業日すべてで `rates.csv` と一致し、件数のずれはなく、成功率の最大誤差は0でした。研究パッケージには日足も時点別の銘柄リストも入っていないため、日足からの検出は合成データでだけ確かめています。FMP の経路は HTTP を模擬したテストで確かめ、さらに数回の実際の API 呼び出しで、分割調整済みの日足が返ることを確認しました。
