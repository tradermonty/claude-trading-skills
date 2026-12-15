---
layout: default
title: "Failed Rally Screener"
grand_parent: 日本語
parent: スキルガイド
nav_order: 104
lang_peer: /en/skills/failed-rally-screener/
permalink: /ja/skills/failed-rally-screener/
generated: false
---

# Failed Rally Screener

週足で大きく上昇した米国株・ETFを、調整後から追跡します。戻りを待っている銘柄と、戻りが失敗して20日線や20週線を割った銘柄を分けて記録します。判定には確定した日足と週足だけを使います。建玉の計算や発注は行いません。実験的なスキルです。

## 実行手順

Python 3.10 以上で、`skills/failed-rally-screener/requirements.txt` をインストールします。出力先は毎回、新規または空のディレクトリを指定します。

```bash
# 手元の調整済み日足 CSV で過去の日付を再現する
python3 skills/failed-rally-screener/scripts/screen_failed_rally.py --prices prices.csv --as-of 2026-10-02 --out runs/oct02

# 環境変数 FMP_API_KEY を設定して最新を取得する
python3 skills/failed-rally-screener/scripts/screen_failed_rally.py --fmp --out runs/latest
```

価格ファイルの列は `symbol,date,open,high,low,close` で、`volume` は省略できます。日付は米東部の通常取引日です。分割と配当の調整を四本値でそろえてください。1銘柄あたり最低140営業日、できれば2〜3年分を用意します。価格データは同梱していません。`--fmp` は FMP の配当調整済み日足を使います。利用できる範囲と呼び出し回数は FMP の契約によります。

`--as-of` を省略すると、ニューヨークの当日を基準日にします。当日の取引終了の予定時刻までは、寄り付き前も含めて前日です。休場日は取引がないので、その日のままです。終値には基準日以前の最後の取引日を使います。このため金曜が休場の週は、短縮された週足がその金曜日に確定します。取引終了前に当日を指定すると停止します。データの確認で不合格になった銘柄は `excluded.csv` に記録して続けます。ただし対象に SPY があり、SPY が不合格になった場合は停止します。FMP の応答が使えない場合も同じです。同梱の対象リストは ETF 45本と個別株30社の固定の例で、過去の事例を見て選んだものです。独自のリストは `symbol,kind` の列で作り、kind に `Stock` か `ETF` を入れて `--universe` に渡します。

## 判定条件

| 引数と既定値 | 意味 |
|---|---|
| `--gain 30`、`--ext 20` | 過去26週の高値以上となった週の高値が、26週前の終値を30%、20週線を20%上回ると「過熱」 |
| `--drop 10` | その後の週安値が高値から10%以上下がると調整 |
| `--recovery 50` | 安値を切り上げた週に、週終値が高値と安値の50%の水準を下から上抜くと監視開始 |
| `--deep 75` | 最大戻り率が75%以上なら `deep_retest` |
| `--window 6`、`--life 26` | 監視開始から判定する週数と、高値を追跡する最長の週数 |

閾値の単位はパーセントポイント、期間は週です。日中の高値が起点の高値に達すると、監視は取り消されます。同じ日に線割れがあっても、取り消しが先です。期間内に、前日の終値が20日線以上で当日の終値が20日線を下回った最初の日と、週足で同じことが20週線で起きた最初の週を、それぞれ記録します。もともと線の下にある終値では記録しません。

## 結果の読み方

| ファイル | 内容 |
|---|---|
| `summary.json`、`excluded.csv` | 基準日、最後の確定週、条件、件数、入力のハッシュ値と、対象外にした銘柄とその理由 |
| `watchlist.csv` | 過熱した銘柄を段階別に並べた一覧。`deep_retest`、`rebound`、`day_fired`、`week_fired`、`both_fired`、続いて `correction` と `peak_watch` |
| `signals.csv` | 過熱した銘柄の線割れの履歴。`signal` は足の日付、`release` は判定できる日付。`prior_deep_week` は線割れより前に深い戻りを確認した最初の金曜日 |
| `status.csv`、`weekly_history.csv`、`alerts.csv` | 過熱していない銘柄も含む、すべての状態と履歴 |

銘柄が判定の対象になるのは140営業日目からです。それより前の足は指標の計算には使いますが、`alerts.csv`、`signals.csv`、`weekly_history.csv` はその日以降だけを記録します。このため過去の再現でも、当時の実運用で見えたものだけが出ます。FMP が404を返した銘柄は、その銘柄だけを対象外にします。ただし SPY の場合は停止します。段階はリサーチ用のラベルです。期待リターン、成功確率、空売りの可否、売買の指示は示しません。閾値は少数の過去事例から決めたもので、検証はしていません。

[SKILL.md](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/failed-rally-screener/SKILL.md)
