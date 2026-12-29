---
layout: page
parent: 日本語
title: 品質ダッシュボード
nav_order: 3
permalink: /ja/quality-dashboard/
lang_peer: /en/quality-dashboard/
generated: true
---


# 品質ダッシュボード

> 本セクションは `scripts/generate_quality_dashboard.py` により自動生成されます。手動編集しないでください。

スナップショット基準日: `2026-12-22T14:10:04Z`

## ライフサイクル

| 合計 | 本番 | ベータ | 知識のみ | 実行可能 | 実行可能・テストあり | 実行可能・テストなし |
|---:|---:|---:|---:|---:|---:|---:|
| 95 | 64 | 18 | 3 | 90 | 90 | 0 |

「知識のみ」はカタログの分類です。実行可能なスキルにはテストとパッケージ初期化用ファイルを除くPython コードがあります。テストの有無は `scripts/tests/` または `tests/` 直下の `test_*.py` で判定します。合否はこの集計に含めません。

## テストカバレッジ

- 全体カバレッジ目標: 75.0%
- 全体カバレッジ下限: 75.0%
- テストがある実行可能スキルの割合: 100.0% (90/90)
- 許容失敗: 0 (目標 0)

## E2E リプレイ

- リプレイ一覧のワークフロー数（実行結果の測定ではありません）: 14 / 14
- CIで両方のオフラインリプレイ（必須手順のみ・全手順）に合格したワークフロー数: 14 / 14

## 依存関係

| プロバイダ | 件数 |
|---|---:|
| FMP | 35 |
| FINVIZ | 4 |
| ALPACA | 2 |
| その他の外部プロバイダ | 8 |
| オフライン（外部データなし） | 50 |

## ベータパイプライン

main で現在のベータ期間が始まった日から集計日までの経過日数です（UTC基準）。

| スキル | ベータ経過日数 |
|---|---:|
| `crypto-regime-analyzer` | 155 days |
| `dividend-growth-ranker` | 15 days |
| `fxmacrodata-calendar` | 154 days |
| `japan-trader-tax-guide` | not yet measured |
| `manifoldbt-backtester` | 115 days |
| `mt5-robot-tester` | 134 days |
| `relative-strength-ranker` | 10 days |
| `residual-edge-analyzer` | 144 days |
| `stockbee-20pct-study` | 176 days |
| `stockbee-episodic-pivot-analyzer` | 177 days |
| `stockbee-exhaustion-hammer-screener` | 176 days |
| `stockbee-momentum-burst-screener` | 184 days |
| `stockbee-setup-fluency-trainer` | 177 days |
| `strategy-portfolio-analyzer` | 3 days |
| `strategy-research-journal` | 4 days |
| `trading-strategy-auditor` | 6 days |
| `us-undervalued-growth-screener` | 113 days |
| `vcp-intraday-entry` | 16 days |

## スキル別ステータス

| スキル | ステータス | 実行可能 | テスト | カバレッジ |
|---|---|---|---|---|
| **Backtest Expert** (`backtest-expert`) | 本番 | はい | はい | 85.5% |
| **Blind Backtest Replication** (`blind-backtest-replication`) | その他 (experimental) | はい | はい | not yet measured |
| **Breadth Chart Analyst** (`breadth-chart-analyst`) | 本番 | はい | はい | 98.1% |
| **Breakout Breadth Analyzer** (`breakout-breadth-analyzer`) | その他 (experimental) | はい | はい | 93.0% |
| **Breakout Trade Planner** (`breakout-trade-planner`) | 本番 | はい | はい | 83.5% |
| **CANSLIM Screener** (`canslim-screener`) | 本番 | はい | はい | 97.0% |
| **Contrarian Setup Gate** (`contrarian-setup-gate`) | 本番 | はい | はい | 98.2% |
| **COT Contrarian Detector** (`cot-contrarian-detector`) | 本番 | はい | はい | 88.4% |
| **Cross-Sectional Edge Miner** (`cross-sectional-edge-miner`) | その他 (experimental) | はい | はい | 92.6% |
| **Crypto Regime Analyzer** (`crypto-regime-analyzer`) | ベータ | はい | はい | 93.7% |
| **Data Quality Checker** (`data-quality-checker`) | 本番 | はい | はい | 91.0% |
| **Dividend Growth Pullback Screener** (`dividend-growth-pullback-screener`) | 本番 | はい | はい | 87.2% |
| **Dividend Growth Ranker** (`dividend-growth-ranker`) | ベータ | はい | はい | 84.7% |
| **Downtrend Duration Analyzer** (`downtrend-duration-analyzer`) | 本番 | はい | はい | 78.8% |
| **Drawdown Circuit Breaker** (`drawdown-circuit-breaker`) | 本番 | はい | はい | 90.6% |
| **Dual Axis Skill Reviewer** (`dual-axis-skill-reviewer`) | 本番 | はい | はい | 73.2% |
| **Earnings Calendar** (`earnings-calendar`) | 本番 | はい | はい | 77.6% |
| **Earnings Trade Analyzer** (`earnings-trade-analyzer`) | 本番 | はい | はい | 86.0% |
| **Economic Calendar Fetcher** (`economic-calendar-fetcher`) | 本番 | はい | はい | 86.8% |
| **Edge Candidate Agent** (`edge-candidate-agent`) | 本番 | はい | はい | 98.8% |
| **Edge Concept Synthesizer** (`edge-concept-synthesizer`) | 本番 | はい | はい | 91.9% |
| **Edge Hint Extractor** (`edge-hint-extractor`) | 本番 | はい | はい | 74.3% |
| **Edge Pipeline Orchestrator** (`edge-pipeline-orchestrator`) | 本番 | はい | はい | 88.4% |
| **Edge Signal Aggregator** (`edge-signal-aggregator`) | 本番 | はい | はい | 79.3% |
| **Edge Strategy Designer** (`edge-strategy-designer`) | 本番 | はい | はい | 99.3% |
| **Edge Strategy Reviewer** (`edge-strategy-reviewer`) | 本番 | はい | はい | 95.5% |
| **Event Edge Miner** (`event-edge-miner`) | その他 (experimental) | はい | はい | 92.2% |
| **Execution Feasibility Analyzer** (`execution-feasibility-analyzer`) | その他 (experimental) | はい | はい | not yet measured |
| **Exit Manager** (`exit-manager`) | 本番 | はい | はい | 95.2% |
| **Exposure Coach** (`exposure-coach`) | 本番 | はい | はい | 84.0% |
| **Failed Rally Screener** (`failed-rally-screener`) | その他 (experimental) | はい | はい | 91.1% |
| **Finviz Screener** (`finviz-screener`) | 本番 | はい | はい | 97.1% |
| **Forward Test Designer** (`forward-test-designer`) | その他 (experimental) | はい | はい | not yet measured |
| **FTD Detector** (`ftd-detector`) | 本番 | はい | はい | 90.6% |
| **Futures Position Sizer** (`futures-position-sizer`) | 本番 | はい | はい | 94.4% |
| **FXMacroData Calendar** (`fxmacrodata-calendar`) | ベータ | はい | はい | 96.3% |
| **IBD Distribution Day Monitor** (`ibd-distribution-day-monitor`) | 本番 | はい | はい | 93.1% |
| **Institutional Flow Tracker** (`institutional-flow-tracker`) | 本番 | はい | はい | 78.0% |
| **Intraday Market State Builder** (`intraday-market-state-builder`) | その他 (experimental) | はい | はい | not yet measured |
| **Japan Trader Tax Guide** (`japan-trader-tax-guide`) | ベータ | いいえ | いいえ | not yet measured |
| **Kanchi Dividend Review Monitor** (`kanchi-dividend-review-monitor`) | 本番 | はい | はい | 86.6% |
| **Kanchi Dividend SOP** (`kanchi-dividend-sop`) | 本番 | はい | はい | 87.0% |
| **Kanchi Dividend US Tax Accounting** (`kanchi-dividend-us-tax-accounting`) | 本番 | はい | はい | 100.0% |
| **Lookahead Bias Tester** (`lookahead-bias-tester`) | その他 (experimental) | はい | はい | not yet measured |
| **Macro Regime Detector** (`macro-regime-detector`) | 本番 | はい | はい | 87.0% |
| **manifoldbt Backtester** (`manifoldbt-backtester`) | ベータ | はい | はい | 87.8% |
| **Market Breadth Analyzer** (`market-breadth-analyzer`) | 本番 | はい | はい | 93.5% |
| **Market Environment Analysis** (`market-environment-analysis`) | 本番 | はい | はい | 88.3% |
| **Market News Analyst** (`market-news-analyst`) | 本番 | いいえ | はい | not yet measured |
| **Market Top Detector** (`market-top-detector`) | 本番 | はい | はい | 88.1% |
| **MT5 Robot Tester** (`mt5-robot-tester`) | ベータ | はい | はい | 79.0% |
| **News Reaction Failure Analyzer** (`news-reaction-failure-analyzer`) | 本番 | はい | はい | 79.3% |
| **Options Strategy Advisor** (`options-strategy-advisor`) | 本番 | はい | はい | 85.8% |
| **Pair Trade Screener** (`pair-trade-screener`) | 本番 | はい | はい | 92.0% |
| **Parabolic Short Trade Planner** (`parabolic-short-trade-planner`) | 本番 | はい | はい | 82.7% |
| **PEAD Screener** (`pead-screener`) | 本番 | はい | はい | 87.3% |
| **Portfolio Manager** (`portfolio-manager`) | 本番 | はい | はい | 97.6% |
| **Position Sizer** (`position-sizer`) | 本番 | はい | はい | 95.1% |
| **Pre-Trade Discipline Gate** (`pre-trade-discipline-gate`) | 本番 | はい | はい | 93.3% |
| **Quant Method Selector** (`quant-method-selector`) | その他 (experimental) | いいえ | はい | not yet measured |
| **Rebound Episode Analyzer** (`rebound-episode-analyzer`) | その他 (experimental) | はい | はい | not yet measured |
| **Relative Strength Ranker** (`relative-strength-ranker`) | ベータ | はい | はい | 86.2% |
| **Residual Edge Analyzer** (`residual-edge-analyzer`) | ベータ | はい | はい | 82.4% |
| **Scenario Analyzer** (`scenario-analyzer`) | 本番 | いいえ | はい | not yet measured |
| **Sector Analyst** (`sector-analyst`) | 本番 | はい | はい | 80.1% |
| **Signal Postmortem** (`signal-postmortem`) | 本番 | はい | はい | 80.0% |
| **Skill Designer** (`skill-designer`) | 本番 | はい | はい | 100.0% |
| **Skill Idea Miner** (`skill-idea-miner`) | 本番 | はい | はい | 85.6% |
| **Skill Integration Tester** (`skill-integration-tester`) | 本番 | はい | はい | 70.5% |
| **Stanley Druckenmiller Investment** (`stanley-druckenmiller-investment`) | 本番 | はい | はい | 88.8% |
| **Stockbee 20% Study** (`stockbee-20pct-study`) | ベータ | はい | はい | 77.9% |
| **Stockbee Episodic Pivot Analyzer** (`stockbee-episodic-pivot-analyzer`) | ベータ | はい | はい | 85.3% |
| **Stockbee Exhaustion Hammer Screener** (`stockbee-exhaustion-hammer-screener`) | ベータ | はい | はい | 87.6% |
| **Stockbee Momentum Burst Screener** (`stockbee-momentum-burst-screener`) | ベータ | はい | はい | 85.8% |
| **Stockbee Setup Fluency Trainer** (`stockbee-setup-fluency-trainer`) | ベータ | はい | はい | 89.3% |
| **Strategy Ablation Analyzer** (`strategy-ablation-analyzer`) | その他 (experimental) | はい | はい | not yet measured |
| **Strategy Pivot Designer** (`strategy-pivot-designer`) | 本番 | はい | はい | 94.1% |
| **Strategy Portfolio Analyzer** (`strategy-portfolio-analyzer`) | ベータ | はい | はい | 94.5% |
| **Strategy Research Journal** (`strategy-research-journal`) | ベータ | はい | はい | 91.4% |
| **Technical Analyst** (`technical-analyst`) | 本番 | はい | はい | 79.5% |
| **Theme Detector** (`theme-detector`) | 本番 | はい | はい | 86.1% |
| **Trade Hypothesis Ideator** (`trade-hypothesis-ideator`) | 本番 | はい | はい | 72.9% |
| **Trade Performance Coach** (`trade-performance-coach`) | 本番 | はい | はい | 96.2% |
| **Trader Memory Core** (`trader-memory-core`) | 本番 | はい | はい | 86.8% |
| **Trading Skills Navigator** (`trading-skills-navigator`) | 本番 | はい | はい | 88.2% |
| **Trading Strategy Auditor** (`trading-strategy-auditor`) | ベータ | はい | はい | 95.7% |
| **Uptrend Analyzer** (`uptrend-analyzer`) | 本番 | はい | はい | 91.9% |
| **US Market Bubble Detector** (`us-market-bubble-detector`) | 本番 | はい | はい | 96.2% |
| **US Stock Analysis** (`us-stock-analysis`) | 本番 | いいえ | はい | not yet measured |
| **US Undervalued Growth Screener** (`us-undervalued-growth-screener`) | ベータ | はい | はい | 80.4% |
| **Value Dividend Screener** (`value-dividend-screener`) | 本番 | はい | はい | 87.0% |
| **VCP Intraday Entry** (`vcp-intraday-entry`) | ベータ | はい | はい | 87.0% |
| **VCP Screener** (`vcp-screener`) | 本番 | はい | はい | 86.2% |
| **Volatility Target Sizer** (`volatility-target-sizer`) | その他 (experimental) | はい | はい | 98.1% |
| **Weekly Performance Digest** (`weekly-performance-digest`) | 本番 | はい | はい | 94.6% |

## 入力証跡

上記の収集日時は各入力の測定日時とは異なります。生成ページの一致は再現性の確認であり、証跡の鮮度を保証しません。

| 入力 | 測定コミット | 測定 / 実行更新日時 | 出典 |
|---|---|---|---|
| catalog | not-yet-measured | not-yet-measured | not-yet-measured |
| per\_skill\_coverage\_pct | 67525e633376c04e91d259853f2f4951879158e8 | 2026-12-21T16:53:36Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50849032790/artifacts/17458797536 |
| beta\_since | 6f530aa3e1a3c84d0915e083cd5e86825c508928 | 2026-12-22T14:10:04Z | skills-index.yaml (first-parent Git history) |
| dual\_axis\_score\_distribution | de0ccc385bba674a4d735e88d231db147a02cc05 | 2026-12-21T05:09:14Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50732974731/artifacts/17408959122 |
| open\_high\_severity\_issues | not applicable (live issue state) | 2026-12-22T14:10:04Z | https://github.com/tradermonty/claude-trading-skills/issues |
| last\_successful\_ci\_timestamp | 67525e633376c04e91d259853f2f4951879158e8 | 2026-12-21T16:53:36Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50849032790 |
| drift\_status | b1d0c9909422fe83add4c667097401c366404c9e | 2026-12-22T06:28:13Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50988495309 |
| production\_verification\_declarations | not-yet-measured | not-yet-measured | skills-index.yaml |
| executed\_smoke\_count | b1d0c9909422fe83add4c667097401c366404c9e | 2026-12-22T06:24:09Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50988743663/artifacts/17518008327 |
| workflow\_replay | b1d0c9909422fe83add4c667097401c366404c9e | 2026-12-22T06:28:13Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50988495309/artifacts/17517677906 |
| latest\_successful\_live\_sample | not-yet-measured | not-yet-measured | not-yet-measured |

## 本番スキルの検証宣言

現在の skills-index.yaml で本番に指定されたスキルの検証宣言を集計しています。監査の再実行は行いません。

| Axis | passed | not_verified | not_applicable |
|---|---:|---:|---:|
| data\_provenance | 0 | 62 | 2 |
| empirical\_validation | 0 | 55 | 9 |
| end\_to\_end\_replay | 5 | 33 | 26 |
| financial\_logic\_review | 1 | 62 | 1 |
| instruction\_contract | 5 | 59 | 0 |
| security\_review | 18 | 46 | 0 |
| unit\_tests | 17 | 44 | 3 |
| workflow\_contract | 5 | 33 | 26 |

## ランタイム指標（スナップショット）

高深刻度件数はリポジトリ全体の P0/P1 タイトル・ラベルによる集計であり、各スキルのリリース承認ではありません。

差分欄は main への push で直近に完了した CI の個別検査結果です。スモーク実行件数は直近に完了した夜間検査のコマンド数で、失敗を含み、スキップを除きます。

| 指標 | 値 |
|---|---|
| スナップショット基準日: | 2026-12-22T14:10:04Z |
| Dual-axis スコア分布 | 90-100: 0; 80-89: 68; 70-79: 13; &lt;70: 6 (n=87; auto-axis, tests skipped) |
| 高深刻度の未解決 Issue | 5 |
| 直近の成功 CI | 2026-12-21T16:53:36Z |
| パッケージ差分 | clean |
| ドキュメント差分 | clean |
| ナビゲータ差分 | clean |
| スモーク実行件数 | 40 |
| 直近の成功ライブデータサンプル | not-yet-measured |

[週次ライブ検証](https://github.com/tradermonty/claude-trading-skills/issues/506)の実測日は、外部データを取得して検証に成功した記録から集計します。CI やオフラインのスモークテストの成功日は使用しません。
