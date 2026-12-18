---
layout: default
title: 米国株の引け後レビュー
grand_parent: 日本語
parent: プレイブック
nav_order: 22
lang_peer: /en/playbooks/after-close/
permalink: /ja/playbooks/after-close/
---

# 米国株の引けで何が変わったか

取引が終了した直近2営業日を比べます。[手元に保存するノート](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/after-close/note.md)に、指数のフォロースルーデー（FTD）とETFのディストリビューションデー（DD）を分けて記録し、未確認事項を翌営業日の朝に人が確認します。既存の朝のワークフロー `market-regime-daily` は、引き続き有料データなしで使えます。

## 入力を用意する

- **保存済みレポートの確認** — 各営業日のJSONレポート2種類と、作成に使った日付入りの日足を残します。保存済みレポートの確認と[架空データでの練習](https://github.com/tradermonty/claude-trading-skills/tree/main/examples/after-close)には通信もAPIキーも不要です。比較スクリプトを使う場合は、`pandas-market-calendars==5.2.2` とニューヨークのタイムゾーン情報を備えたリポジトリのPython環境を使います。
- **最新レポートの作成** — [FTD Detector]({{ '/ja/skills/ftd-detector/' | relative_url }}) と [IBD Distribution Day Monitor]({{ '/ja/skills/ibd-distribution-day-monitor/' | relative_url }}) を個別に実行します。ライブ取得には `FMP_API_KEY` と必要な履歴・株価へのアクセス権が必要です。FTD Detector では、用意したスナップショットを `--input-dir` で指定することもできます。両日の対象銘柄と設定を揃えてください。

## 比較する前に日付を照合する

1. 確認時刻を `America/New_York` に換算します。XNYSの取引カレンダーで、予定の引け時刻を過ぎた直近の取引日と、その1営業日前を選びます。土日・休場日は飛ばします。短縮取引日の引け前なら、前営業日が直近の完了日です。カレンダーを確認できない場合は比較を保留します。
2. **各営業日につき1ファイル**、見本のJSONをコピーして必要な値を手作業で転記します。比較スクリプトには転記後のファイルを渡します。レポート2種類の対象日と各銘柄の実際の最終日足の日付を `YYYY-MM-DD` で入力します。配信元で価格と出来高が確定した日足にだけ `final` を true と設定します。ファイルの更新時刻、`generated_at`、取得日を示す `data_provenance.as_of` だけでは確定を判断できません。
3. 対象日が不明、またはレポート内に複数の基準日が混在する場合は、該当レポートの対象日を `null` にします。未確定の足は `"final": false` とします。エラー、データ欠損、出来高の比較不能、履歴不足は該当銘柄を `{"unavailable":"missing"}` として、確認できた値を別途残します。変化が不明なときは「問題なし」と判定しません。

| 確認対象 | 転記・照合する項目 |
|---|---|
| 指数レポート | `metadata.instruments` で `sp500`（^GSPC）と `nasdaq`（^IXIC）を確認。代替のQQQは ^IXIC 欄には使えません。両指数の履歴またはスナップショットの `metadata.data_source.latest_bar_date` で `ftd_session` を照合し、`market_state.session_mismatch` と `data_gap` を確認します。 |
| 各指数 | `state` を転記します。FTD確認後・無効化後は `ftd.ftd_date` と `ftd_lifecycle` の `warning_date`、`invalidation_date` を記録します。警告・無効化の各フラグが明示的に false の場合だけ該当日を null とします。 |
| ETFレポート | `market_distribution_state.as_of` を `dd_session` に転記します。`market_distribution_state.index_results` からQQQとSPYを銘柄名で選び、各 `today.date` を `audit.session_dates` と元の日足に照合します。`audit.symbols_unavailable` に契約上の制限がないかも確認します。 |
| 各ETF | `active_distribution_days` の日付を `active` に転記し、`removed_distribution_days` の日付と `status` の対応を `removed` に記録します。空のリストや辞書は該当なしと確認できた場合だけ使います。 |

## 2営業日を比較する

リポジトリのルートから実行します。2026年11月27日（金）13時30分（米東部時間）は、短縮取引の13時の引けを過ぎています。26日（木）は休場のため、比較対象は25日（水）です。

```bash
python3 scripts/review_market_close.py --as-of 2026-11-27T13:30:00-05:00 examples/after-close/previous.json examples/after-close/current.json
```

| 銘柄 | 11月25日 | 11月27日 | 変化 |
|---|---|---|---|
| ^GSPC | FTD_CONFIRMED | FTD_CONFIRMED | 終値が11月20日のFTD当日安値を初めて下回り、警告。 |
| ^IXIC | FTD_WINDOW | FTD_CONFIRMED | 11月27日に新たにFTDを確認。 |
| QQQ | 有効DD 2件 | 1件 | 11月18日分が無効化され、23日分が残る。 |
| SPY | 有効DD 1件 | 1件 | 10月21日分が期限切れになり、11月27日分が追加。 |

任意の参照水準は、銘柄・基準日・価格・比較条件をセットで記録します。ノートの例では ^GSPC の終値6,140が11月20日のFTD当日安値6,150を下回りました。一方、日中安値6,110は11月13日のラリー基準安値6,010を維持しました。価格によるラリー失敗は、日中安値が固定した基準安値を厳密に下回った場合です。`RALLY_FAILED` なら `rally_attempt.end_reason` で期限切れの可能性を確認し、`FTD_INVALIDATED` は無効化日を記録します。`UPTREND_RESUMED` だけで新規FTDを数えません。

DD件数が同じでも日付を照合します。除外理由と、短縮取引日およびその次の営業日の出来高比較に使う通常取引日はモニターの出力に従います。理由不明の消失や過去分の追加は再確認します。

## 不完全な例を試す

```bash
python3 scripts/review_market_close.py --as-of 2026-11-27T13:30:00-05:00 examples/after-close/previous.json examples/after-close/incomplete.json
```

結果は **INCOMPLETE** です。SPYの入れ替わりは確認できます。^GSPC は当日分がありますが、^IXIC は25日までのためFTDレポートの対象日が未確定です。QQQは `{"unavailable":"plan_gated"}` です。次の営業日、11月30日（月）の朝に次の項目を確認します。

- [ ] ^IXIC を再取得し、更新したFTDレポートの両指数の対象日を照合する。
- [ ] QQQのアクセス権を確認してDD履歴を更新する。前回の件数は過去の記録としてのみ残す。
- [ ] 日足の訂正がないか確認する。修正時は11月27日分のノートを置き換え、銘柄・イベント種別・発生日の組み合わせごとに1件だけ残す。

スクリプトは置き換え用のノートを標準出力に表示し、ファイルには書き込みません。同じ入力での再実行結果は同一です。正常終了時も見出しと確認項目を読みます。**COMPLETE** は入力が揃ったことを示し、市場リスクの評価は行いません。

**任意のローカル予定** — 平日17時15分（`America/New_York`）に、休場日を除き、引けを過ぎて全銘柄の日足が確定したか確認します。未確定分は保留し、翌営業日8時30分（同タイムゾーン）に再確認します。この手順でジョブが有効になることはなく、外部通知や証券口座の操作も行いません。
