---
layout: default
title: "VCP Intraday Entry"
grand_parent: 日本語
parent: スキルガイド
nav_order: 75
lang_peer: /en/skills/vcp-intraday-entry/
permalink: /ja/skills/vcp-intraday-entry/
generated: false
---

# VCP Intraday Entry
{: .no_toc }

凍結した日足の VCP トレードプランを、確定済みの米国レギュラーセッション 5 分足と、同じ時間枠の相対出来高で確認するスキルです。プランが確認済み、待機中、無効化、判定不能のどれかを返します。アラートとペーパー検証のためのツールで、注文の送信、変更、取消はしません。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/vcp-intraday-entry.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/vcp-intraday-entry){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

日足の VCP プランは、寄り付き前にピボット、構造的なストップ、価格上限を決めます。このスキルは、1 銘柄 1 セッションについて、次の 1 点だけを確認します。ピボットを上回る 5 分足が、その足の高値付近で、その時間帯として十分な出来高を伴って「引けた」かどうかです。

> **投資助言ではありません。注文はしません。収益性は未検証です。** このスキルは注文の送信、変更、取消をせず、証券会社、気配値、ネットワークのコードを持ちません。`CONFIRMED` や `ALERT_READY` は売買の承認ではありません。[第 6 章](#6-出力の読み方)の過去の数値は、以前のポートフォリオエンジンの結果であり、この CLI の収益性の検証ではありません。ステータスは beta です。まず観察とペーパー検証に使ってください。

**解決する問題:**
- ヒゲや接触と、ピボット超えの本当の終値を区別する
- 出来高を日全体の平均ではなく、過去 20 日分のフルセッションの同じ時間枠と比べる
- シグナルより先にストップを判定する。ストップ接触は常に優先される
- シグナルを次の足の終わりで失効させ、古いブレイクアウトを追わせない
- 欠損した足、不正な時刻、使えない参照データは推測せず、ステータスとして返す

**3 ステップのパイプライン:**

| ステップ | スキル | 役割 |
|---|---|---|
| 1 | [VCP Screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) | 候補と生のピボット `pivot_price` を見つける |
| 2 | [Breakout Trade Planner]({{ '/ja/skills/breakout-trade-planner/' | relative_url }}) | 構造的なストップ `stop_loss_price` と価格上限 `worst_entry` を、独立したリスクレビューつきで凍結する |
| 3 | VCP Intraday Entry（このスキル） | 1 銘柄 1 セッションのスナップショットを、凍結した水準と照合する |

**3 つのモード:**

| モード | 目的 | 主な動作 |
|---|---|---|
| `signal`（既定） | オフラインのスナップショット確認 | `CONFIRMED` を返し、次の足の価格は見ない |
| `replay` | 過去データでの次足執行のモデル化 | 次の足が確定するまで待ち、`next_open x (1 + slippage_bps / 10000)` をモデル価格にする。結果は代理値で、約定ではない |
| `live` | 任意のアラート専用モニター | planner と screener のファイル、永続的な claim ディレクトリ、90 秒以内のスナップショットが必要 |

---

## 2. 前提条件

- **Python 3.11 以降。**
- **API キー、ネットワーク、証券会社は不要です。** 渡された JSON ファイルだけを読みます。
- **依存は 1 つです。** `pandas-market-calendars==5.2.2` が、`scripts/_market_calendar.py` として同梱された共通の XNYS カレンダーを支えます。未インストールの場合、CLI は終了コード 2 で終了し、インストール方法を表示します。

```bash
pip install -r skills/vcp-intraday-entry/requirements.txt
```

**用意するもの:**
- 前回のレギュラー終値から今日のレギュラー始値までの間に凍結した、ピボット、ストップ、価格上限。バッファ付きの `signal_entry` ではなく、生の `pivot_price` を使います。`stop_loss_price` を `stop` に、`worst_entry` を `max_entry` に対応させます。元データの時刻を確認してから使い、注文テンプレートは取り込みません。
- 同じ配信元、同じ価格と株数の基準による、確定済みで開始時刻ラベルの 5 分足 OHLCV を 1 つにまとめたスナップショット。詳細は[入力仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/vcp-intraday-entry/references/input-contract.md)にあります。
- 寄り付きから判定時点までのすべてのレギュラー時間枠と、直近 20 日分のフルセッションのすべてのレギュラー時間枠。

---

## 3. クイックスタート

同梱の合成スナップショットで CLI を実行します。これは市場のシグナルではありません。

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input examples/vcp-intraday-entry/confirmed.json
```

期待される結果は、`status` が `CONFIRMED`、`rvol` が `1.5`、`order_submitted` が `false` です。

次に自分のスナップショットで実行するか、Claude に次のように頼みます。

- 「snapshot.json の 5 分足で、この VCP プランが確認されたか調べて」
- 「この過去のスナップショットで、スリッページ 20 bps の次足始値のリプレイをして」

---

## 4. 仕組み

### 4.1 シグナルの条件

最初に条件を満たした、確定済みのレギュラーセッションの足がシグナルです。次の条件をすべて満たす必要があります。

| 条件 | ルール |
|---|---|
| クロス | 直前に確定した終値（最初の足では始値）がピボット以下で、その足の終値がピボットを厳密に上回る |
| 終値の位置 | `(close - low) / (high - low) >= 0.60`。終値がレンジの上位 40% にある。足のレンジはゼロでないこと。ちょうど 0.60 は条件を満たす |
| 相対出来高 | その足の出来高が、直近 20 日分のフルレギュラーセッションの同じ時間枠の中央値の 1.5 倍以上 |
| ストップ優先 | 寄り付きからシグナルの足までのどこかで `low <= stop` なら、同じ足がクロスしていても `INVALIDATED` |
| 失効 | `signal` モードでは、次のレギュラーの足が終わった時点で失効する。同じセッションの後の足で更新されることはない |
| 最後の足 | 最後のレギュラーの足のシグナルには次の足がなく、`SKIP` |

参照セッションは 6 時間 30 分のフルセッションだけです。半日取引は数えず、欠けたフルセッションの代わりにもしません。祝日、週末、早期クローズ、夏時間は共通の XNYS カレンダーに従います。

### 4.2 足と時刻

- 足は確定済みで、開始時刻ラベルでなければなりません。配信元が終了時刻ラベルの場合は、先に変換します。
- 足は `start + 5 分` が `as_of` 以前になって初めて数えます。未完了の足や未来の足で確認されることはありません。
- プレマーケットとアフターマーケットの行は無視します。同一の重複行は 1 つにまとめ、内容が食い違う重複は不正入力です。
- `frozen_at` は前回のレギュラー終値から今日の始値までの間でなければなりません。
- 価格上限から見た構造的リスクには上限があります。`(max_entry - stop) / max_entry <= 8%` です。口座のリスク率ではありません。

### 4.3 live モードの安全装置

`live` モードには、オフラインのモードにはない確認があります。

| 安全装置 | 動作 |
|---|---|
| 鮮度 | スナップショットの `as_of` と `received_at` は順序が正しく、未来であってはならない。90 秒より古いスナップショットは `STALE` |
| シグナルの経過時間 | シグナルを確認した足の終了から判定までの実時間が、90 秒以内でなければならない。境界を含む。判定処理の後に時計を読み直すので、処理にかかった時間も含まれる。各予算は足し合わせない |
| 配信遅延 | データがその足の終了から 90 秒を超えて届いたシグナルは `STALE` |
| 失効 | 次の足が実時間で終わった時点で `EXPIRED` |
| プランの結び付け | 銘柄とセッションが一致する `ACTIONABLE_PREBREAKOUT` のプランが必要で、元の screener 出力と突き合わせる。水準は、バッファなしのピボットと最後の収縮の安値から再計算し、水準と凍結時刻だけを引き継ぐ |
| 重複の抑止 | 永続的な `--state-dir` に、銘柄、セッション、シグナルの時間枠ごとに claim ファイルを 1 つ作る。2 回目のポーリングは `DUPLICATE` |
| strict の参照 | `--reference-policy same_slot` は live と signal では拒否する。使えるのは replay だけ |
| 出力 | 標準出力のみ。live モードでは `--output` を拒否する |

claim は出力の前に書きます。クラッシュや配信の失敗では、アラートが 2 回送られるのではなく、失われる場合があります。スケジューラ、データ取得、通知送信は含まれません。

---

## 5. 使用例

### 例 1: オフラインのシグナル確認

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input snapshot.json
```

`CONFIRMED` は、次の足が終わるまでシグナルが有効という意味です。現在の執行可能な価格を `max_entry` と比べる作業は、自分で行います。

### 例 2: スリッページ付きの過去データのリプレイ

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input historical.json --mode replay --slippage-bps 20
```

`REPLAY_ELIGIBLE` には、次の足の始値から作った代理値 `modeled_fill` が付きます。次の始値がピボット以下の場合や、モデル価格が価格上限を超える場合は `SKIP` です。

### 例 3: 結果を新しいファイルに保存

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input snapshot.json --output reports/vcp_intraday_entry_snapshot.json
```

`--output` は新しいファイルを作り、既存のファイルは上書きしません。オフラインのモードだけで使えます。

### 例 4: replay で参照ポリシーを比較

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input historical.json --mode replay --reference-policy same_slot
```

参照データの欠損を調べる研究にだけ使います。`strict` が既定で、live で使えるのは `strict` だけです。

### 例 5: アラート専用の live 確認

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --mode live --input snapshot.json --planner planner.json --screener original-screener.json --state-dir local-alert-state
```

5 分足が確定するたびにポーリングし、同じ `--state-dir` を使い続けます。screener のメタデータの `generated_at` にタイムゾーンがない場合は `--screener-timezone IANA_ZONE` を付けますが、作成元のタイムゾーンを自分で確認できた場合に限ります。後段の通知の候補になるのは `ALERT_READY` だけです。

---

## 6. 出力の読み方

### ステータス一覧

| ステータス | モード | 意味 |
|---|---|---|
| `WAIT` | signal, replay | 確定した条件を満たすクロスがまだない、または replay が次の足の確定を待っている |
| `DATA_INSUFFICIENT` | signal, replay | セッションの時間枠、参照の時間枠、replay の次の足のいずれかが欠けている、または参照の出来高の中央値がゼロ。出来高が弱いという意味には読まない |
| `INVALIDATED` | signal, replay | シグナルの足以前に、足が構造的なストップに触れた |
| `SKIP` | signal, replay | 次のレギュラーの足がない、次の始値が買える範囲の外、またはセッションが確認なしで終わった |
| `EXPIRED` | signal, live | 次の足が終わり、シグナルの有効期間が過ぎた |
| `CONFIRMED` | signal | 有効なシグナル。オフライン専用。執行可能な価格は自分で確認する。live のアラートとして流してはならない |
| `REPLAY_ELIGIBLE` | replay | 買える範囲に収まる、次の始値でのモデル上のエントリー。代理値で、約定ではない |
| `ALERT_READY` | live | 新しく、最初の、未 claim のシグナル。通知の候補であり、売買の承認ではない |
| `STALE` | live | スナップショットが古い、時刻が不正、またはシグナルのデータや経過時間が 90 秒を超えた。抑止される |
| `DUPLICATE` | live | このシグナルの時間枠の claim がすでにある。抑止される |
| `INVALID_INPUT` | すべて | 終了コード 2。stderr に JSON のエラーを出し、トレースバックは出さない |

live モードでは、ほかのステータス（`WAIT`、`DATA_INSUFFICIENT`、`INVALIDATED`、`SKIP`）も出ることがあり、これらはアラートではありません。

### 結果のフィールド

すべての結果に `order_submitted: false` が入ります。判定まで進んだ結果には、配信元、`as_of`、`pivot`、`stop`、`max_entry`、`risk_per_share_at_cap` も入ります。live でスナップショットの鮮度確認により判定前に `STALE` になった結果は、`status`、`reason`、`order_submitted` だけです。シグナルの結果には `signal_start`、`signal_close_at`、`rvol`、`reference_sessions` が加わります。replay には `next_bar_start`、`next_open` が加わり、対象になる場合は `modeled_fill` も付きます。`fill_price` は出力されません。

### 終了コード

| コード | 意味 |
|---|---|
| 0 | 確認が実行され、結果が出力された。売買の承認ではない |
| 1 | 取引所カレンダーを照会できなかった |
| 2 | 入力が不正、またはカレンダーの依存パッケージが未インストール |

### 過去の検証結果とその限界

このルールは、以前のポートフォリオエンジンによる 2021 年から 2025 年の S&P 500 の再構成から来ています。市場フィルターなしで、ストップ、エントリー上限、20 セッションのタイムストップは固定でした。これらはそのエンジンの観察結果であり、この CLI の収益性の検証では**ありません**。

| エントリー方法 | 片道 5 bps の累積 | 最大ドローダウン | クローズした取引数 |
|---|---:|---:|---:|
| 確定した 5 分足の価格と同じ時間枠の RVOL | +25.15% | 18.70% | 456 |
| 確定した 5 分足の価格のみ、RVOL ゲートなし | +13.52% | 32.27% | 693 |
| 接触後の次の足（逆指値での執行ではない） | -0.35% | 32.14% | 606 |
| 日足の終値と出来高、翌日の始値 | +2.80% | 3.07% | 25 |

注意点:
- 片道 20 bps では、2 つの 5 分足の方式は RVOL ありで +11.38%、なしで -3.85% でした。
- 日足の方式は、平均の実現 R が高い結果でした。+0.29R に対して +0.12R で、標本ははるかに小さいです。
- ピボット接触のプラン 2,106 件のうち、データが一致したのは 1,453 件だけです。採用による偏り、コスト、エクスポージャーの比較可能性、未使用期間での検証は未解決です。
- この 1,453 件の候補日での CLI のパリティリプレイは、1,451 件で一致しました。違った 2 件は、CFG（2024-10-28）と FTNT（2025-06-30）で、終値の位置がちょうど 0.60 でした。CLI は decimal を使い、0.60 を条件に含めます。これはルールの照合であり、損益の検証ではありません。

同じ候補群を 5 bps でリプレイした strict と same-slot の監査は、判定の件数だけを数えています。

| 項目 | strict | same_slot |
|---|---:|---:|
| ピボット接触のプラン | 2,106 | 2,106 |
| 当日の日足 OHLC の突き合わせが一致 | 1,889 | 1,889 |
| `REPLAY_ELIGIBLE` | 641 | 759 |
| `SKIP` | 989 | 1,076 |
| `DATA_INSUFFICIENT` | 237 | 31 |
| `INVALIDATED` | 22 | 23 |

判定が変わったのは 206 件で、そのうち 118 件が新たにモデル化されたエントリーになり、最初に執行可能になる時間枠が変わったエントリーはありませんでした。過去の参照日は時間枠の欠損がないことだけを確認しており、日足 OHLC との突き合わせはしていません。ポートフォリオのリプレイでもありません。モデル化されたエントリーが増えるのはカバレッジの結果であり、損益の改善ではありません。

---

## 7. Tips & ベストプラクティス

- まず観察またはペーパーのモードで使います。新しい売り気配を `max_entry` と比べて記録し、出来高で落とした候補のその後も追跡します。
- 5 分足が確定するたびにポーリングします。固定のスケジュールでは、次の足での失効を見逃すことがあります。
- `DATA_INSUFFICIENT` は、上流で直すべきデータの問題として扱います。前方補完はせず、もっと遠いセッションで代用もしません。
- 標準出力を証券会社に直接つなぎません。`CONFIRMED` と `REPLAY_ELIGIBLE` は通知の経路に入れません。
- すべてのワーカーで 1 つの永続的な `--state-dir` を使います。保存先を分けると重複の抑止が働きません。
- 配信元の足が、開始時刻ラベルで、確定済みで、価格と株数の基準が 1 つであることを確認します。CLI は配信の遅延、訂正、調整を確認できません。
- 優位性に頼る前に、独立してライセンスを受けたデータと、使っていない期間で評価します。

---

## 8. 他スキルとの連携

| ワークフロー | 手順 |
|----------|-------|
| **VCP パイプライン** | VCP Screener が候補を選び、Breakout Trade Planner がストップと価格上限を凍結し、このスキルがセッション中の確認を行う |
| **確認後のサイジング** | レビュー済みのエントリーとストップを [Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }}) に渡す。このスキルはポジションサイズを計算しない |
| **マーケットタイミング** | アラートに従う前に、[Exposure Coach]({{ '/ja/skills/exposure-coach/' | relative_url }}) やブレッド系のスキルを確認する |
| **売買仮説の記録** | ペーパーで追ったアラートの結果を [Trader Memory Core]({{ '/ja/skills/trader-memory-core/' | relative_url }}) に記録する |

このスキルは、意図的に、どのパッケージ済みワークフローにも入れていません。

---

## 9. トラブルシューティング

### `INVALID_INPUT` と終了コード 2
stderr の JSON の `error` を読みます。よくある原因は、オフセットのない時刻、前回の終値から始値までの間にない `frozen_at`、祝日や週末の `session`、`stop < pivot < max_entry` が成り立たない場合です。

### 「pandas-market-calendars library not found」
`pip install -r skills/vcp-intraday-entry/requirements.txt` を実行します。依存パッケージを入れるまで、CLI はこのメッセージを出して終了コード 2 で終了します。

### `REFERENCE_SESSION_INCOMPLETE` を伴う `DATA_INSUFFICIENT`
20 日分のフル参照セッションのどれかに、時間枠の欠けがあります。欠けた足を用意してください。`--reference-policy same_slot` を比較してよいのは、研究用のリプレイだけです。

### `SESSION_SLOT_MISSING` を伴う `DATA_INSUFFICIENT`
寄り付きから判定時点までの確定済みの時間枠に、足がありません。欠損の間にストップ接触が隠れている可能性があるため、安全側に倒して失敗扱いにします。

### live モードでの `STALE`
スナップショットかシグナルが 90 秒を超えたか、`received_at` の順序が不正です。足が確定したらすぐにポーリングしてください。各予算は足し合わせません。

### `DUPLICATE`
このシグナルの時間枠は、`--state-dir` ですでに claim されています。2 回目のポーリングでは想定どおりの動作です。

### screener の時刻のエラー
タイムゾーンのない `generated_at` には、自分で確認したタイムゾーンを `--screener-timezone` で渡す必要があります。曖昧な現地時刻や存在しない現地時刻は拒否されます。

---

## 10. リファレンス

### CLI 引数

| 引数 | 必須 | 既定値 | 説明 |
|----------|----------|---------|-------------|
| `--input` | はい | なし | スナップショット JSON のパス。`-` で標準入力 |
| `--mode` | いいえ | `signal` | `signal`、`replay`、`live` |
| `--reference-policy` | いいえ | `strict` | `strict` または `same_slot`。`same_slot` は `--mode replay` のときだけ受け付け、それ以外は終了コード 2 |
| `--slippage-bps` | いいえ | `5` | replay のスリッページ。単位は bps で 0 から 500 |
| `--planner` | live で必須 | なし | 承認済みの `ACTIONABLE_PREBREAKOUT` プランを含む planner の JSON |
| `--screener` | live で必須 | なし | プランの元になった screener の JSON |
| `--screener-timezone` | いいえ | なし | タイムゾーンのない screener の時刻に使う IANA タイムゾーン |
| `--state-dir` | live で必須 | なし | 重複を抑止するための永続的な claim ディレクトリ |
| `--output` | いいえ | 標準出力 | 新しい JSON ファイルを作成する。live モードでは使えない |

### スナップショットのフィールド

| フィールド | 説明 |
|-------|-------------|
| `schema_version` | `"1.0"` でなければならない |
| `symbol`、`session`、`source` | ティッカー、取引所の日付 `YYYY-MM-DD`、配信元の説明ラベル |
| `frozen_at`、`as_of` | オフセット付きの ISO 8601。`frozen_at` は前回の終値から始値までの間 |
| `pivot`、`stop`、`max_entry` | `0 < stop < pivot < max_entry` を満たす |
| `bars` | 確定済み 5 分足の `start`、`open`、`high`、`low`、`close`、`volume` の行 |
| `received_at` | live モードのみ。スナップショットがモニターに届いた時刻 |

### ファイル

- スキル: `skills/vcp-intraday-entry/`
- CLI: `skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py`
- 合成の例。市場のシグナルではない: `examples/vcp-intraday-entry/confirmed.json`
- 参照資料: `skills/vcp-intraday-entry/references/` の `input-contract.md`、`live-monitor.md`、`review-notes.md`
