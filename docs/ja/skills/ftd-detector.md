---
layout: default
title: "FTD Detector"
grand_parent: 日本語
parent: スキルガイド
nav_order: 24
lang_peer: /en/skills/ftd-detector/
permalink: /ja/skills/ftd-detector/
---

# FTD Detector
{: .no_toc }

William O'Neilの手法に基づくフォロースルーデー（FTD）シグナル検出スキル。S&P 500とNASDAQ/QQQのデュアルインデックス追跡により、ラリーアテンプト、FTD判定、FTD後の健全性モニタリングをステートマシンで実行します。Market Top Detector（防御的）と対になる、攻撃的（底打ち確認）スキルです。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ftd-detector.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ftd-detector){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 判定仕様の訂正（#765）

FTDの発生と現在の健全性を分けます。FTD当日の安値を終値で割ることは警戒材料です。その後、ラリー安値（ラリー試行が始まった押しの安値で、Day 1で固定。調整局面全体の最安値ではありません）を場中に割った場合に失敗とします。失敗または無効化のバーで押しの区間が新しく始まります。FTDが有効なのは4〜10日目だけです。10日目までにFTDがなければ、11日目に相当するバーでラリー試行は失効し（RALLY_FAILED）、そのバーから押しの区間が新しく始まります。下落の引けで数え直しの準備ができ（準備のバー自体はDay 1になりません）、新しい試行のラリー安値は失効バーからDay 1までの最安の場中安値です。FTD前後で同じ基準です。Day 1安値は参考情報です。履歴全体を古い順にリプレイして状態を持ち越すため、確定済みFTDは定義した事象が起きるまで維持されます。`market_status` は IBD の3区分（`confirmed_uptrend`、`uptrend_under_pressure`、`market_in_correction`、判定不能は null）で、ストーリングデー（上げ幅が小さく出来高が増えた日）をディストリビューションデーに数える任意の設定があります（`FTD_STALLING_DD=on`、既定はoff、`FTD_STALLING_MAX_GAIN_PCT` は0〜1.0で既定0.4、`FTD_STALLING_REQUIRE_LOWER_HALF` はon/offで既定on。定義は情報源により異なります）。調整局面を抜けるのはFTDか新高値です。FTDなしに指数が新高値で引けると、IBDと同様に上昇トレンドが再開したとみなし、状態は `UPTREND_RESUMED`（`cycle.resumed_without_ftd`）になります。新高値の基準は環境変数 `FTD_RESUME_NEW_HIGH`（`pre_correction_high`が既定、`52w`、`replay_high`、`off`。未校正の既定値）で調整できます。50日SMAを終値で割ることが「圧力下」の原因になるのは、FTD以降に一度その線の上で引けた後だけです。上昇トレンドは、ディストリビューションデーが6日以上あり終値が50日線を割った場合（環境変数 `FTD_CORRECTION_DD_COUNT`（6〜10の整数、既定6）と `FTD_CORRECTION_MIN_DRAWDOWN_PCT`（0〜9.99、既定0は制限なし）でより厳しくできます。既定値は未校正）、またはFTD後のピークから10%下落した場合に終わります。IBDの基準は二次情報で解釈が分かれ、21日EMAとする情報もあります。このモデルは、上昇相場の浅い押しを調整局面と判定しないよう50日線を使います。ディストリビューション数、50日SMA、10%下落の閾値は未検証のモデル上の選択です。同値は割れに含めず、安値データが欠ける場合は判定不能です。

Nasdaqの既定は総合指数 `^IXIC` です。`--nasdaq-symbol QQQ` はNasdaq-100 ETFの明示的な代替分析で、指数と同じ出来高・DD件数とは扱いません。価格・出来高は同一銘柄のものを使います。

警戒時は公開スコアを59点以下に制限し、数値だけを読む下流にも弱まりを伝えます。この上限は保守的なモデル方針であり、統計的な校正値ではありません。技術スコアは成功確率ではありません。`exposure_range` は常に `Not assessed` とし、市場の広がり、主導銘柄、ポートフォリオの制約を別途確認します。FTD成立だけから保有比率を提案しません。FTDが有効なのは4〜10日目だけで、11日目以降のFTDは認めません。

## 1. 概要

FTD Detectorは、市場の調整局面からの底打ちシグナルを検出するスキルです。O'Neilのフォロースルーデー手法をステートマシンとして実装し、S&P 500とNASDAQ/QQQの2指数を同時追跡します。

```
NO_SIGNAL → CORRECTION → RALLY_ATTEMPT → FTD_WINDOW → FTD_CONFIRMED
                 ↑              ↓               ↓            ↓
                 └── RALLY_FAILED ←─────────────┘    FTD_INVALIDATED
```

**解決する課題:**
- 調整後の買い戻しタイミングの客観的判断
- 感覚ではなくルールベースの底打ち確認
- FTD後の健全性モニタリング（ディストリビューションデー、パワートレンド）
- 技術品質スコア（0-100）と警戒情報。保有比率は評価しません

**主要機能:**
- デュアルインデックス追跡（片方のFTDでもシグナル発動、両方ならより強い確認）
- 6ステータスのステートマシン（前進限定 + 無効化経路）
- FTD品質スコア（ベーススコア + ゲインボーナス + 出来高 + デュアル確認 + FTD後健全性）
- 警戒（FTD当日の安値割れ）と失敗（ラリー安値の場中割れ）の区別
- ポストFTDディストリビューションデーカウント
- パワートレンド検出（21EMA > 50SMA、価格 > 21EMA）

---

## 2. 使用タイミング

- 「底打ちした？」「買い戻して良い？」と判断したいとき
- 調整局面（3%以上の下落）からの**エントリータイミング**を知りたいとき
- **フォロースルーデー**やラリーアテンプトの状態を確認したいとき
- 直近の反発が**持続可能か評価**したいとき
- 調整後の**エクスポージャー拡大**の判断材料が欲しいとき
- Market Top Detectorが高リスク表示 → その後の底打ちシグナルを確認したいとき

**トリガーフレーズ:** 「底打ちシグナル」「フォロースルーデー」「ラリーアテンプト」「買い増しタイミング」「エクスポージャー拡大」「FTD確認」

---

## 3. 前提条件

- **FMP API キー:** ライブ取得では対象銘柄の履歴とクォートを取得できるキーを `FMP_API_KEY` に設定します。`--input-dir` では別途取得したスナップショットを使用します。
- **Python 3.9+:** `requests` ライブラリが必要（プロジェクト依存に含まれます）
- **API使用量:** ライブ取得は再試行を除いて約4回。保存済みのデータを読む場合は0回。

> FMP APIキーは選択した指数・ETFの価格データとクォート取得に使用されます。利用可能なエンドポイントは契約プランによります。
{: .api_required }

---

## 4. クイックスタート

```bash
# 基本実行
python3 skills/ftd-detector/scripts/ftd_detector.py --api-key $FMP_API_KEY

# 出力先を指定
python3 skills/ftd-detector/scripts/ftd_detector.py \
  --api-key $FMP_API_KEY --output-dir reports/
```

---

## 5. ワークフロー

### Phase 1: スクリプト実行

FTD Detectorスクリプトを実行します:

```bash
python3 skills/ftd-detector/scripts/ftd_detector.py --api-key $FMP_API_KEY
```

スクリプトの処理内容:
1. FMP APIからS&P 500（^GSPC）とNasdaq総合指数（^IXIC、QQQは明示指定時のみ）の過去500営業日分のデータを取得し、履歴全体を古い順にリプレイ
2. 両指数の現在クォートを取得
3. デュアルインデックスのステートマシンを実行（調整 → ラリー → FTD検出）
4. FTD後の健全性評価（ディストリビューションデー、無効化チェック、パワートレンド）
5. 品質スコア（0-100）を算出
6. JSONとMarkdownレポートを生成

### Phase 2: 結果の確認

生成されたMarkdownレポートの主要ポイント:

| 項目 | 内容 |
|------|------|
| **現在の市場状態** | CORRECTION / RALLY_ATTEMPT / FTD_WINDOW / FTD_CONFIRMED / FTD_INVALIDATED |
| **品質スコア** | 0-100（ベース + ゲイン + 出来高 + デュアル確認 + FTD後健全性） |
| **シグナル強度** | Strong FTD / Moderate FTD / Weak FTD / Failed |
| **保有比率の評価** | 未評価（技術スコアだけから比率を算出しません） |
| **キーウォッチレベル** | スイングロー、ラリー安値（失敗判定）とFTD当日の安値（警戒水準）、Day 1安値（参考） |
| **FTD後の健全性** | ディストリビューションデー数、パワートレンド有無 |

**データ欠損の扱い。** 終値や出来高が欠けている、または NaN などの非有限値である場合、その値を 0 として読むことはありません。バーを間引くこともしません。間引くと FTD を誤って作り出すおそれがあるためです。毎回の出力に次の項目が入ります。

- `data_gap`（真偽値）: いずれかの指数のリプレイが、再開できない不正なバー（終値・出来高・安値の欠損）に当たった場合、または FTD 後のチェックで不正なバーがあれば true になります。不正なバーがあるとその後ろから再開し、クリーンな60営業日が必要です。トップレベルと `market_state` の両方に入ります。
- `data_quality`: 指数ごとの直近60営業日の終値・出来高の検査結果です。`window_sessions`、`bad_bars`、`bad_dates`、`latest_bad` を含みます。S&P 500 にはパワートレンド入力の `power_trend_bad_bars` も入りますが、数えるのはパワートレンドを計算する50本以上のときだけです。分析できなかった指数には `error` が付きます。

両系列の最終取引日が異なる場合、`market_state.session_mismatch` に両日付と遅れている銘柄、理由を記録します。銘柄ごとの状態と `last_session_date` は残し、総合判定は `NO_SIGNAL`、`data_gap: true`、市場ステータスは null、品質は判定不能とします。遅れている履歴を更新してから再判定してください。過去のスナップショットは両系列の最終日が一致すれば、判定の上限日より前でも利用できます。

必要な終値・出来高に欠損がある指数は `NO_SIGNAL` となり、価格は null です。その指数では FTD 判定を行いません。Day 1やFTD後の安値の根拠だけが欠ける場合も、指数別stateは `data_gap: true` 付きの `NO_SIGNAL` です。ただし、既知の価格や確認済みの過去イベント情報は透明性のため残る場合があり、有効性を判定できるという意味ではありません。このとき全体の `combined_state` は `data_gap: true` 付きの `NO_SIGNAL` として出力されます。これは上昇トレンドではなく「状態を判定できない」という意味です。FTD 指数は null となり、FTD 後のチェックも行いません。もう一方の指数の状態を繰り上げて使うことはしません。欠損が、欠損側の指数の FTD やその無効化を隠している可能性があるためです。各指数の分析結果は JSON に残り、Markdown の見出しは「State unavailable (data gap)」と表示されます。いずれかの指数、または FTD 後のチェックに欠損があると、品質スコアは **Unavailable** になります。`total_score` は常に整数の 0 で、シグナルは `Unavailable: data gap`、エクスポージャーは `Not assessed` です。Markdown には「Unavailable (理由)」と、行動指針「Data gap: confirmation unavailable — do not increase exposure on this signal」が表示されます。欠損がパワートレンドの入力だけにある場合は、パワートレンドのみが Unavailable となり、スコアは変わりません。出来高 0 は欠損として扱います。^GSPC や QQQ では出来高 0 はデータ提供元の欠損であるためです。以前のバージョンでは 0 を実際の値として扱っていたため、これは挙動の変更です。米国市場の早期終了（半日）当日とその翌セッションでは、出来高の比較にベンダー化した XNYS カレンダーから求めた直近の通常取引時間セッションを使います。該当する FTD または FTD 後 Distribution のレコードには、basis `previous_full_session` と基準日を持つ `volume_reference` が入ります。

### Phase 3: 状態別ガイダンス

**FTD確認済み（スコア60+）の場合:**
- 適切なベースを形成しているリーダー株に注目
- CANSLIMスクリーナーで候補銘柄を検索
- ポジションサイズとストップの設定を忘れずに

**ラリーアテンプト中（Day 1-3）の場合:**
- FTD前に買いを入れないこと
- ウォッチリストの構築に集中

**調整なし / NO_SIGNALの場合:**
- FTD分析は上昇トレンド中は適用外
- Market Top Detectorで防御シグナルを確認

---

## 6. リソース

**リファレンス:**
- `skills/ftd-detector/references/ftd_methodology.md` -- FTD手法の詳細（O'Neilルール）
- `skills/ftd-detector/references/post_ftd_guide.md` -- FTD後の健全性評価ガイド

**スクリプト:**
- `skills/ftd-detector/scripts/ftd_detector.py` -- メインCLIエントリーポイント
- `skills/ftd-detector/scripts/rally_tracker.py` -- ステートマシン（スイングロー検出、ラリー追跡、FTD判定）
- `skills/ftd-detector/scripts/post_ftd_monitor.py` -- FTD後の健全性評価、品質スコア算出
- `skills/ftd-detector/scripts/report_generator.py` -- Markdown/JSONレポート生成
- `skills/ftd-detector/scripts/fmp_client.py` -- FMP APIクライアント（レート制限、キャッシュ付き）
- `skills/ftd-detector/scripts/_price_bars.py` -- 価格バーの読み取りヘルパー。`scripts/price_bars/` から生成されるため直接編集しない
