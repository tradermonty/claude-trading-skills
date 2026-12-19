---
layout: default
title: 実行方法別のFMP利用条件
parent: 日本語
nav_order: 3
lang_peer: /en/fmp-access/
permalink: /ja/fmp-access/
---

# 実行方法別のFMP利用条件

スキルIDを探し、実行したい処理の行を確認してください。見出しは[スキル一覧]({{ '/ja/skill-catalog/' | relative_url }})の区分に対応します。**必須**のスキルでも、手元に必要なファイルがあればローカルで実行できる処理があります。別の取得先を使う場合は、そのサービスのアカウントやネット接続が必要なことがあります。

回数はFMPへのリクエストの概算です。再試行、キャッシュ、代替取得で変わります。回数が少なくても、契約によっては取得できません。エンドポイントと対象銘柄の両方を確認してください。料金とプランの注意点は[FMPプラン]({{ '/ja/getting-started/' | relative_url }}#fmp-plans)にまとめています。

## 確認状況の読み方

- [Basicキーでの実行記録（2026-11-10〜11、版163ceb4）](https://github.com/tradermonty/claude-trading-skills/issues/707)と[VCPの追記](https://github.com/tradermonty/claude-trading-skills/issues/707#issuecomment-6782039396)は、1アカウントでの限定的な結果です。FTD、天井判定、決算カレンダー、決算分析、PEAD、CANSLIM（候補3件）にも実行実績がありますが、全モードや銘柄の記録はなく、現行の利用可否は未確認です。
- [拒否応答の模擬試験（2026-11-15）](https://github.com/tradermonty/claude-trading-skills/issues/777)では、FMPでの抽出後の財務比率、FINVIZでの抽出後の財務諸表・配当・価格履歴の取得を想定しました。分析段階で拒否された場合の試験で、実際の契約での利用可否は確認していません。
- **未確認**は該当経路の実測記録なし、**—** はこの処理でFMPへのアクセスなしを示します。空の応答や理由の分からない403だけではプラン制限と断定できません。候補が0件でも、データ欠損があれば未確認の項目を記録してから結果を解釈してください。

<!-- fmp-access:start -->
<!-- Regenerate with python scripts/generate_fmp_access.py -->

## FMP 必須 (20)

| スキルID | FMPキー | 実行方法・入力・推定リクエスト数 | Basicでの確認状況 |
|---|---|---|---|
| [canslim-screener]({{ '/ja/skills/canslim-screener/' | relative_url }}) | 必須 | 全項目の評価 · `^GSPC` と `^VIX` で共通3回、企業情報、株価、財務、保有情報で各銘柄8回。40銘柄で再試行や代替取得を除き323回。`--rs-benchmark` の変更で履歴取得が1回増加。 | 未確認 |
| [canslim-screener]({{ '/ja/skills/canslim-screener/' | relative_url }}) | 必須 | 相対強度を省略 · `--disable-rs` でも市場データ3回と各銘柄約7回の取得が必要。Lスコアは50固定。Finvizで補えるのは保有情報のみ。 | 未確認 |
| [cot-contrarian-detector]({{ '/ja/skills/cot-contrarian-detector/' | relative_url }}) | 必須 | 先物ポジション · `commitment-of-traders-list` 1回と先物市場ごとに `commitment-of-traders-report` 1回。`--core` または `--symbols` で一覧取得を省略してもレポートへのアクセスは必要。 | 未確認 |
| [dividend-growth-pullback-screener]({{ '/ja/skills/dividend-growth-pullback-screener/' | relative_url }}) | 必須 | FMPで抽出 · `company-screener` 1回に加え、配当、株価、財務三表、主要指標で再試行を除き各銘柄最大6回。途中で除外されれば回数は減る。`--max-candidates` で候補数を制限。 | 初期候補なし。原因不明。後続の拒否は模擬試験のみ。 |
| [dividend-growth-pullback-screener]({{ '/ja/skills/dividend-growth-pullback-screener/' | relative_url }}) | 必須 | Finvizで一次抽出 · `--use-finviz` の一覧取得にはFinviz Eliteが必要。抽出銘柄ごとにFMPで株価と企業情報の2回に加え、再試行を除き最大6回の評価用取得が必要。 | 模擬試験のみ。後続のFMP呼び出しで拒否（402）。 |
| [downtrend-duration-analyzer]({{ '/ja/skills/downtrend-duration-analyzer/' | relative_url }}) | 必須 | 下落期間の分析 · `company-screener` 1回と各銘柄の `historical-price-eod/full` 1回（`--max-stocks` の既定は100）。利用できる履歴のみ集計。 | 銘柄一覧の取得失敗。HTTPステータス不明。 |
| [downtrend-duration-analyzer]({{ '/ja/skills/downtrend-duration-analyzer/' | relative_url }}) | ローカル · 0回 | 保存結果の可視化 · `generate_histogram_html.py --input` で分析JSONからローカルでHTMLを生成。グラフの表示時にはCDNからPlotlyを読み込む。 | — |
| [earnings-calendar]({{ '/ja/skills/earnings-calendar/' | relative_url }}) | 必須 | 決算予定の取得 · `fetch_earnings_fmp.py START_DATE END_DATE` で土日を含む各日1回、絞り込み前の各銘柄の企業情報を1回取得。再試行は別途加算。レポート作成前に取得漏れを確認。 | 未確認 |
| [earnings-calendar]({{ '/ja/skills/earnings-calendar/' | relative_url }}) | ローカル · 0回 | 保存結果のレポート化 · `generate_report.py` で取得済みの完全な決算JSONを読み込む。取得元情報の有無は問わず、予定の再取得は行わない。 | — |
| [earnings-trade-analyzer]({{ '/ja/skills/earnings-trade-analyzer/' | relative_url }}) | 必須 | 決算後の分析 · 決算予定を `--lookback-days` の日数に1日を加えた回数、各銘柄の企業情報を1回、選別後の候補ごとに株価履歴を1回取得。`--max-api-calls`（既定200）で履歴の取得対象が減る場合あり。 | 未確認 |
| [economic-calendar-fetcher]({{ '/ja/skills/economic-calendar-fetcher/' | relative_url }}) | 必須 | 経済指標の取得 · `--from` と `--to` の期間（日付差90日以内）ごとに `economic-calendar` 1回と再試行分。このエンドポイントへのアクセスが必要で、旧APIへの切り替えはない。 | エンドポイントで拒否（402）。 |
| [ftd-detector]({{ '/ja/skills/ftd-detector/' | relative_url }}) | 必須 | ライブ判定 · `^GSPC` と `^IXIC` の日足と株価で約4回。S&Pの履歴は必須。ETFで代替する場合は `--nasdaq-symbol QQQ` を指定。 | 未確認 |
| [ftd-detector]({{ '/ja/skills/ftd-detector/' | relative_url }}) | ローカル · 0回 | 保存データで判定 · `--input-dir` 配下の `history/` に銘柄別CSVかJSONを配置。`quote/` のJSONがなければ保存済みの直近終値を使用。 必要ファイルはアクセス権のあるFMPコネクタなどで別途取得。 | — |
| [ibd-distribution-day-monitor]({{ '/ja/skills/ibd-distribution-day-monitor/' | relative_url }}) | 必須 | ETF監視 · `--symbols QQQ,SPY` はETFごとに日足の四本値と出来高を1回、通常計2回取得。SPYが取得できても `audit.symbols_unavailable` で欠落を確認。 | 一部成功。SPYは取得、QQQは402、旧APIへの切替後に403。 |
| [institutional-flow-tracker]({{ '/ja/skills/institutional-flow-tracker/' | relative_url }}) | 必須 | 13Fスクリーニング · `track_institutional_flow.py --limit 100` は企業検索1回に加え、各銘柄の四半期別保有集計を1回以上照会。データがあれば保有者一覧も1回取得。 | 未確認 |
| [institutional-flow-tracker]({{ '/ja/skills/institutional-flow-tracker/' | relative_url }}) | 必須 | 個別株 · `analyze_single_stock.py SYMBOL` は企業情報1回、最新期の探索最大5回、各期の13F集計（`--quarters 8`）と保有者一覧を取得。最低2期分のデータが必要。 | AAPLの13Fデータなし。HTTP拒否の記録なし。 |
| [institutional-flow-tracker]({{ '/ja/skills/institutional-flow-tracker/' | relative_url }}) | 別の取得先 · 0回 | 機関別の手動調査 · CIKでSEC EDGARの13F提出書類を確認（FMPは0回）。`track_institution_portfolio.py` は手順を表示して終了。 | — |
| [market-top-detector]({{ '/ja/skills/market-top-detector/' | relative_url }}) | 必須 | 天井判定 · `^GSPC`、QQQ、ボラティリティ指数、ETFの株価や日足で約43回。`--static-basket` なら約29回。S&Pの株価と日足は必須。`--vix-term` で `^VIX3M` の照会を省略。 キー設定後、欠損時はyfinanceで補完を試みる。 | 未確認 |
| [news-reaction-failure-analyzer]({{ '/ja/skills/news-reaction-failure-analyzer/' | relative_url }}) | 必須 | イベント判定 · `--symbol`、`--events-json` と、`--detector-json` または `--direction` を指定。代替ETFを含む価格候補ごとに軽量版の日足を1回照会。`--price-symbol` で1銘柄に固定。 | 未確認 |
| [pair-trade-screener]({{ '/ja/skills/pair-trade-screener/' | relative_url }}) | 必須 | 業種別検索 · `find_pairs.py --sector` は企業検索1回に加え、対象銘柄ごとに配当調整済み日足を1回取得。通常の日足だけでは実行不可。 | 未確認 |
| [pair-trade-screener]({{ '/ja/skills/pair-trade-screener/' | relative_url }}) | 必須 | 銘柄指定 · `find_pairs.py --symbols AAPL,MSFT` は企業検索を省き、配当調整済み日足を銘柄ごとに1回取得。`analyze_spread.py --stock-a AAPL --stock-b MSFT` も2回。 | `--symbols` の少数例で成功。スプレッド分析は未確認。 |
| [parabolic-short-trade-planner]({{ '/ja/skills/parabolic-short-trade-planner/' | relative_url }}) | 必須 | 第1段階 · S&P 500構成銘柄と決算予定を各1回、銘柄ごとに日足と企業情報を取得。`--universe finviz-csv --universe-csv FILE` で置換できるのは銘柄一覧のみ。既定の `--max-api-calls 800` で途中終了する場合あり。 | 銘柄指定で拒否（402）、旧APIへの切替後に403。 |
| [parabolic-short-trade-planner]({{ '/ja/skills/parabolic-short-trade-planner/' | relative_url }}) | ローカル · 0回 | オフライン実行 · 保存済みJSONを `--dry-run --fixture FILE` で選別。`--broker none` で監視専用計画を作成し、`--bars-source fixture --bars-fixture FILE` で再生可能。 | — |
| [parabolic-short-trade-planner]({{ '/ja/skills/parabolic-short-trade-planner/' | relative_url }}) | 別の取得先 · 0回 | 第2・3段階 · 保存済みの `--candidates-json` または `--plans-json` を使い、Alpacaで貸株可否や5分足を取得（FMPは0回）。別途Alpacaの利用環境が必要。 | — |
| [pead-screener]({{ '/ja/skills/pead-screener/' | relative_url }}) | 必須 | モードA · 決算カレンダーを日ごとに1回（`--lookback-days` + 1、既定15回）、企業検索、不足銘柄の企業情報に加え、残った候補ごとに90日分の日足を取得。既定の `--max-api-calls 200` で対象数が減る場合あり。 | 未確認 |
| [pead-screener]({{ '/ja/skills/pead-screener/' | relative_url }}) | 必須 | モードB · `earnings-trade-analyzer` の結果を `--candidates-json` で渡すと決算カレンダーと企業情報の取得を省略。評価と回数制限を通過した候補ごとに90日分の日足を1回オンライン取得。 | 未確認 |
| [stockbee-20pct-study]({{ '/ja/skills/stockbee-20pct-study/' | relative_url }}) | 必須 | オンラインの `scan` と `update-outcomes` · `--fmp-universe` は米国株の company-screener を1回、日足を各銘柄1回取得。`--symbols` で省けるのは銘柄一覧の取得のみ。 | 未確認 |
| [stockbee-20pct-study]({{ '/ja/skills/stockbee-20pct-study/' | relative_url }}) | ローカル · 0回 | 保存データで検証 · `--prices-json` の OHLCV でスキャンと成績更新が可能。`backfill` には同ファイルが必須で、`enrich` はイベントと任意のニュースの JSON を使用。 | — |
| [stockbee-exhaustion-hammer-screener]({{ '/ja/skills/stockbee-exhaustion-hammer-screener/' | relative_url }}) | 必須 | 日足スキャン · `--fmp-universe` は米国株の company-screener を1回、日足を各銘柄1回取得。`--symbols` または `--universe-file` で省けるのは銘柄一覧の取得のみ。 | `--fmp-universe` は拒否（402）。日足は未確認。 |
| [stockbee-exhaustion-hammer-screener]({{ '/ja/skills/stockbee-exhaustion-hammer-screener/' | relative_url }}) | 必須 | 引け前のスキャン · `--use-quote-latest` はオンライン取得に各銘柄最大1回の quote を追加。気配値から作る当日足は暫定値。 | 未確認 |
| [stockbee-exhaustion-hammer-screener]({{ '/ja/skills/stockbee-exhaustion-hammer-screener/' | relative_url }}) | ローカル · 0回 | 保存データでスキャン · `--prices-json` の OHLCV を使い、気配値の取得も省略。時価総額には `--profiles-json` を追加。 | — |
| [stockbee-momentum-burst-screener]({{ '/ja/skills/stockbee-momentum-burst-screener/' | relative_url }}) | 必須 | オンラインスキャン · `--fmp-universe` は米国株の company-screener を1回、日足を各銘柄1回取得。`--symbols` や `--universe-file` でも日足の取得権限は必要。 | `--fmp-universe` は拒否（402）。日足は未確認。 |
| [stockbee-momentum-burst-screener]({{ '/ja/skills/stockbee-momentum-burst-screener/' | relative_url }}) | ローカル · 0回 | 保存データでスキャン · `--prices-json` から銘柄別の日足 OHLCV を読み込み、`--as-of` で対象データの最終日を指定。 | — |
| [value-dividend-screener]({{ '/ja/skills/value-dividend-screener/' | relative_url }}) | 必須 | FMP で抽出 · company-screener を1回、`--max-candidates` を上限に各候補の ratios を1回取得。通過銘柄ごとに財務諸表、指標、配当、日足を数回に分けて取得。 | 一覧取得で拒否（402）。後続の比率取得の拒否は模擬試験のみ。 |
| [value-dividend-screener]({{ '/ja/skills/value-dividend-screener/' | relative_url }}) | 必須 | FINVIZ Elite で一次抽出 · `--use-finviz` には Elite の利用権限が必要。FMP の銘柄一覧取得を省き、気配値、企業情報、指標、財務詳細、日足は銘柄ごとに複数回取得。 | 模擬試験のみ。後続のFMP呼び出しで拒否（402）。 |
| [vcp-screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) | 必須 | オンラインスキャン · S&P 500 構成銘柄（代替は CSV）または `--universe` の銘柄を対象に、5銘柄ずつ気配値を取得し、SPY と選抜銘柄の日足を各1回取得。`--full-sp500` は候補数の上限を解除。 | 既定および指定銘柄のサンプルでクォート取得を拒否（402）、旧APIで403。 |
| [vcp-screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) | 必須 | 米国上場株 · `--universe-us` は company-screener の後に5銘柄ずつ気配値を取得し、SPY と一次選考通過全銘柄の日足を各1回取得。S&P 500 への自動切り替えはない。 | 未確認 |
| [vcp-screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) | 必須 | 過去の検証 · `--history --ticker SYM` は指定銘柄と SPY の日足を各1回、計2回取得。 | 未確認 |

## FMP 推奨 (3)

| スキルID | FMPキー | 実行方法・入力・推定リクエスト数 | Basicでの確認状況 |
|---|---|---|---|
| [kanchi-dividend-review-monitor]({{ '/ja/skills/kanchi-dividend-review-monitor/' | relative_url }}) | ローカル · 0回 | レビュー対象の抽出 · `build_review_queue.py --input` は整形済みJSONを読み込む。配当の比較値、配当余力、開示資料の抜粋は別途用意し、収集時のFMP利用回数は方法により変動。 | — |
| [kanchi-dividend-sop]({{ '/ja/skills/kanchi-dividend-sop/' | relative_url }}) | ローカル · 0回 | 計画のひな型 · `build_sop_plan.py` は `--tickers` または `--input` のJSONからチェックリストを作成。最新の買いシグナル判定は別工程。 | — |
| [kanchi-dividend-sop]({{ '/ja/skills/kanchi-dividend-sop/' | relative_url }}) | 必須 | 買いシグナル · `build_entry_signals.py` は株価、企業情報、比率、財務諸表2種、配当、日足、分割で1銘柄約8回。`--yield-history-json` に含まれる銘柄は約5回。`--financials-json` でもオンライン取得が必要。 | 未確認 |
| [us-undervalued-growth-screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }}) | 必須 | 候補を絞った探索 · `run_pipeline.py` は company-screener の後、予想値・財務データを一括または対象を絞って銘柄別に取得。`--max-api-calls` 内で回数は変わり、限定サンプルで市場全体は評価できない。 | 旧v3は拒否（403）。現行経路は未確認。 |
| [us-undervalued-growth-screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }}) | 必須 | 全銘柄の検証 · `--stage collect-estimates` で対象銘柄を固定し、分割して予想値を収集。`--stage screen-full-snapshot` には全分割分と追加データの取得が必要で、回数は銘柄数と選抜数による。 | 未確認 |
| [us-undervalued-growth-screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }}) | ローカル · 0回 | キャッシュ再利用 · `--offline` は保存済みの応答だけを使用。不足分は取得できず、スクリーニングが完了しない場合がある。 | — |

## FMP 任意 (12)

| スキルID | FMPキー | 実行方法・入力・推定リクエスト数 | Basicでの確認状況 |
|---|---|---|---|
| [breakout-breadth-analyzer]({{ '/ja/skills/breakout-breadth-analyzer/' | relative_url }}) | ローカル · 0回 | ローカル集計 · `--calendar` に加え、ブレイクアウトの `--events` CSV、または株式分割調整済みの `--daily-bars` と日付別の `--universe` を指定。 | — |
| [breakout-breadth-analyzer]({{ '/ja/skills/breakout-breadth-analyzer/' | relative_url }}) | 必須 | 日足取得 · `--fmp` は `--universe` または `--current-symbols-file` の未キャッシュ銘柄ごとに `historical-price-eod/full` を原則1回取得。`--current-constituents` は構成銘柄取得が1回増え、過去にも現在の構成を適用。 | 未確認 |
| [edge-candidate-agent]({{ '/ja/skills/edge-candidate-agent/' | relative_url }}) | ローカル · 0回 | ローカル検出 · `auto_detect_candidates.py --ohlcv` で別途用意した日足OHLCVのParquetを読み込む。FMPは入力データの調達先の一例。外部コマンドを呼ばない場合は `--llm-ideas-cmd` を省略。 | — |
| [failed-rally-screener]({{ '/ja/skills/failed-rally-screener/' | relative_url }}) | ローカル · 0回 | ローカル株価 · `--prices` には調整基準をそろえ、各銘柄で米国市場の連続140営業日以上を含む日足OHLCのCSVを指定。`--universe` で既定のサンプル一覧を置換。 | — |
| [failed-rally-screener]({{ '/ja/skills/failed-rally-screener/' | relative_url }}) | 必須 | 株価取得 · `--fmp` は `--start-year` 以降を5年ごとに区切り、株式・ETFごとに各区間で `historical-price-eod/dividend-adjusted` を1回取得。取得できない銘柄は除外し、SPYの欠損時は処理を停止。 | 未確認 |
| [macro-regime-detector]({{ '/ja/skills/macro-regime-detector/' | relative_url }}) | 追加取得時 | FMP併用 · ETF9本の日足と米国債利回りで約10回。取得できないETFはyfinanceを試す。SPYの履歴は必須。 | 未確認 |
| [macro-regime-detector]({{ '/ja/skills/macro-regime-detector/' | relative_url }}) | 別の取得先 · 0回 | yfinanceのみ · FMPキー未設定時はETF9本の日足をオンライン取得（FMPは0回）。SPYは必須。イールドカーブの代用にSHY/TLTを使用。 | — |
| [options-strategy-advisor]({{ '/ja/skills/options-strategy-advisor/' | relative_url }}) | ローカル · 0回 | 理論価格 · `OptionPricer` に原資産価格、権利行使価格、残存期間、金利、ボラティリティ、配当利回りを入力。`black_scholes.py` のデモは固定値を使用。 | — |
| [options-strategy-advisor]({{ '/ja/skills/options-strategy-advisor/' | relative_url }}) | 追加取得時 | Pythonの補助関数 · 原資産の株価、企業情報、日足を必要に応じ各1回取得。オプションチェーンは対象外。配当取得失敗時の代替値ゼロは検証するか `q` を明示。 | 未確認 |
| [relative-strength-ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }}) | 必須 | FMPスナップショット · `fetch_fmp.py` でベンチマーク（既定はSPY）を含む各銘柄の調整済み日足を1回取得。指数構成取得1回、または `--universe us-stocks` では `company-screener` のページ数分を加算。`--symbols` か `--symbols-file` で一覧取得のみ省略。 | 未確認 |
| [relative-strength-ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }}) | 別の取得先 · 0回 | 他社データ · データコネクタで対象銘柄とベンチマークを含む同形式のJSONを作成。取得回数は一括取得件数と履歴範囲による。 | — |
| [relative-strength-ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }}) | ローカル · 0回 | ローカル順位計算 · `rank_rs.py --input` で保存済みJSONを読み込む。既定の加重スコアには調整基準と取引日をそろえた終値253日分が必要。 | — |
| [signal-postmortem]({{ '/ja/skills/signal-postmortem/' | relative_url }}) | ローカル · 0回 | 手動記録 · `--signals-file` と `--signal-id` で保存済みシグナルを選び、`--exit-price` と `--exit-date` で決済を指定。 | — |
| [signal-postmortem]({{ '/ja/skills/signal-postmortem/' | relative_url }}) | 必須 | 一括検証 · `--signals-file` の有効なシグナルごとに日足を1回取得し、全期間で共用。5日後の決済を確認できないシグナルは除外。 | 未確認 |
| [stockbee-episodic-pivot-analyzer]({{ '/ja/skills/stockbee-episodic-pivot-analyzer/' | relative_url }}) | ローカル · 0回 | イベント分析 · `--events-json` または `--earnings-json` を指定し、必要に応じて `--momentum-json` と `--prices-json` を追加。オフライン実行時は FMP キーを未設定にする。 | — |
| [stockbee-episodic-pivot-analyzer]({{ '/ja/skills/stockbee-episodic-pivot-analyzer/' | relative_url }}) | 追加取得時 | 日足の補完 · `--api-key` または `FMP_API_KEY` を設定すると、価格ファイルがあっても該当銘柄の日足がないイベントごとに100日分を1回取得。 | 未確認 |
| [stockbee-setup-fluency-trainer]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }}) | 必須 | オンラインの `update` · モデルブックの重複を除く各銘柄で日足を1回取得。既定は80本で、`--max-api-calls` で回数を制限。 | 未確認 |
| [stockbee-setup-fluency-trainer]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }}) | ローカル · 0回 | 保存データで訓練 · `ingest` はスクリーナーの JSON を読み込む。`update --prices-json` は保存した OHLCV を使い、リプレイの `reveal` には同ファイルが必須。 | — |
| [technical-analyst]({{ '/ja/skills/technical-analyst/' | relative_url }}) | ローカル · 0回 | チャート分析 · 提供された画像に表示される値動きや出来高を読み取る。 | — |
| [technical-analyst]({{ '/ja/skills/technical-analyst/' | relative_url }}) | 必須 | 週足の確認 · `--symbol` と `--direction` または `--detector-json` を指定し、代替銘柄を含め試した各銘柄の日足を1回取得。`--price-symbol` で取得先を固定。 | 未確認 |
| [theme-detector]({{ '/ja/skills/theme-detector/' | relative_url }}) | 別の取得先 · 0回 | FMP を使わないテーマ分析 · FINVIZ の公開データまたは Elite で業種情報、yfinance で市場データを取得。FINVIZ の業種データが得られない場合は停止。 | — |
| [theme-detector]({{ '/ja/skills/theme-detector/' | relative_url }}) | 追加取得時 | FMP による補完 · `--fmp-api-key` または `FMP_API_KEY` で日足、株価、必要に応じて ETF の構成銘柄を取得。回数は ETF と銘柄の数に応じて変わり、FINVIZ も必要。 | 未確認 |
| [trader-memory-core]({{ '/ja/skills/trader-memory-core/' | relative_url }}) | ローカル · 0回 | 投資仮説の記録 · CLI は保存済みの仮説と売買記録を使用。価格取得アダプターがない場合、振り返りの MAE と MFE は未設定。 | — |
| [trader-memory-core]({{ '/ja/skills/trader-memory-core/' | relative_url }}) | 追加取得時 | Python での振り返り · `generate_postmortem` に `price_adapter=FMPPriceAdapter()` を渡すと、対象の仮説ごとに保有期間の日足を1回取得。 | 未確認 |

<!-- fmp-access:end -->
