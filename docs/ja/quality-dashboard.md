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

スナップショット基準日: `2026-12-28T16:24:33Z`

## ライフサイクル

| 合計 | 本番 | ベータ | 知識のみ | 実行可能 | 実行可能・テストあり | 実行可能・テストなし |
|---:|---:|---:|---:|---:|---:|---:|
| 106 | 64 | 18 | 3 | 101 | 101 | 0 |

「知識のみ」はカタログの分類です。実行可能なスキルにはテストとパッケージ初期化用ファイルを除くPython コードがあります。テストの有無は `scripts/tests/` または `tests/` 直下の `test_*.py` で判定します。合否はこの集計に含めません。

## テストカバレッジ

- 全体カバレッジ目標: 75.0%
- 全体カバレッジ下限: 75.0%
- テストがある実行可能スキルの割合: 100.0% (101/101)
- 許容失敗: 0 (目標 0)

## E2E リプレイ

- リプレイ一覧のワークフロー数（実行結果の測定ではありません）: 15 / 15
- CIで両方のオフラインリプレイ（必須手順のみ・全手順）に合格したワークフロー数: 14 / 14

## 依存関係

| プロバイダ | 件数 |
|---|---:|
| FMP | 35 |
| FINVIZ | 4 |
| ALPACA | 2 |
| その他の外部プロバイダ | 9 |
| オフライン（外部データなし） | 60 |

## ベータパイプライン

main で現在のベータ期間が始まった日から集計日までの経過日数です（UTC基準）。

| スキル | ベータ経過日数 |
|---|---:|
| `crypto-regime-analyzer` | 161 days |
| `dividend-growth-ranker` | 21 days |
| `fxmacrodata-calendar` | 160 days |
| `japan-trader-tax-guide` | 2 days |
| `manifoldbt-backtester` | 121 days |
| `mt5-robot-tester` | 140 days |
| `relative-strength-ranker` | 16 days |
| `residual-edge-analyzer` | 150 days |
| `stockbee-20pct-study` | 182 days |
| `stockbee-episodic-pivot-analyzer` | 183 days |
| `stockbee-exhaustion-hammer-screener` | 182 days |
| `stockbee-momentum-burst-screener` | 190 days |
| `stockbee-setup-fluency-trainer` | 183 days |
| `strategy-portfolio-analyzer` | 9 days |
| `strategy-research-journal` | 10 days |
| `trading-strategy-auditor` | 12 days |
| `us-undervalued-growth-screener` | 119 days |
| `vcp-intraday-entry` | 22 days |

## スキル別ステータス

| スキル | ステータス | 実行可能 | テスト | カバレッジ |
|---|---|---|---|---|
| **Adaptive Position Sizer** (`adaptive-position-sizer`) | その他 (experimental) | はい | はい | not yet measured |
| **AI Judgment Backtester** (`ai-judgment-backtester`) | その他 (experimental) | はい | はい | not yet measured |
| **AI Trade Opportunity Ranker** (`ai-trade-opportunity-ranker`) | その他 (experimental) | はい | はい | not yet measured |
| **Backtest Expert** (`backtest-expert`) | 本番 | はい | はい | 85.5% |
| **Blind Backtest Replication** (`blind-backtest-replication`) | その他 (experimental) | はい | はい | 100.0% |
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
| **Execution Feasibility Analyzer** (`execution-feasibility-analyzer`) | その他 (experimental) | はい | はい | 100.0% |
| **Exit Manager** (`exit-manager`) | 本番 | はい | はい | 95.2% |
| **Exposure Coach** (`exposure-coach`) | 本番 | はい | はい | 84.0% |
| **Failed Rally Screener** (`failed-rally-screener`) | その他 (experimental) | はい | はい | 91.1% |
| **Finviz Screener** (`finviz-screener`) | 本番 | はい | はい | 97.1% |
| **Forward Test Designer** (`forward-test-designer`) | その他 (experimental) | はい | はい | not yet measured |
| **FTD Detector** (`ftd-detector`) | 本番 | はい | はい | 90.8% |
| **Futures Position Sizer** (`futures-position-sizer`) | 本番 | はい | はい | 94.4% |
| **FXMacroData Calendar** (`fxmacrodata-calendar`) | ベータ | はい | はい | 96.3% |
| **Genetic Strategy Search** (`genetic-strategy-search`) | その他 (experimental) | はい | はい | not yet measured |
| **IBD Distribution Day Monitor** (`ibd-distribution-day-monitor`) | 本番 | はい | はい | 93.2% |
| **Institutional Flow Tracker** (`institutional-flow-tracker`) | 本番 | はい | はい | 78.0% |
| **Intraday Market State Builder** (`intraday-market-state-builder`) | その他 (experimental) | はい | はい | not yet measured |
| **Japan Trader Tax Guide** (`japan-trader-tax-guide`) | ベータ | いいえ | いいえ | not yet measured |
| **Kanchi Dividend Review Monitor** (`kanchi-dividend-review-monitor`) | 本番 | はい | はい | 90.3% |
| **Kanchi Dividend SOP** (`kanchi-dividend-sop`) | 本番 | はい | はい | 87.2% |
| **Kanchi Dividend US Tax Accounting** (`kanchi-dividend-us-tax-accounting`) | 本番 | はい | はい | 100.0% |
| **Lookahead Bias Tester** (`lookahead-bias-tester`) | その他 (experimental) | はい | はい | 99.7% |
| **Macro Regime Detector** (`macro-regime-detector`) | 本番 | はい | はい | 87.0% |
| **manifoldbt Backtester** (`manifoldbt-backtester`) | ベータ | はい | はい | 87.8% |
| **Market Breadth Analyzer** (`market-breadth-analyzer`) | 本番 | はい | はい | 93.5% |
| **Market Environment Analysis** (`market-environment-analysis`) | 本番 | はい | はい | 88.3% |
| **Market News Analyst** (`market-news-analyst`) | 本番 | いいえ | はい | not yet measured |
| **Market Top Detector** (`market-top-detector`) | 本番 | はい | はい | 88.4% |
| **MT5 Robot Tester** (`mt5-robot-tester`) | ベータ | はい | はい | 79.0% |
| **News Reaction Failure Analyzer** (`news-reaction-failure-analyzer`) | 本番 | はい | はい | 79.3% |
| **Options Strategy Advisor** (`options-strategy-advisor`) | 本番 | はい | はい | 85.8% |
| **Pair Trade Screener** (`pair-trade-screener`) | 本番 | はい | はい | 92.0% |
| **Parabolic Short Trade Planner** (`parabolic-short-trade-planner`) | 本番 | はい | はい | 86.8% |
| **PEAD Screener** (`pead-screener`) | 本番 | はい | はい | 87.3% |
| **Portfolio Complement Search** (`portfolio-complement-search`) | その他 (experimental) | はい | はい | not yet measured |
| **Portfolio Ledger Reconciler** (`portfolio-ledger-reconciler`) | その他 (experimental) | はい | はい | not yet measured |
| **Portfolio Manager** (`portfolio-manager`) | 本番 | はい | はい | 97.6% |
| **Position Sizer** (`position-sizer`) | 本番 | はい | はい | 95.1% |
| **Pre-Trade Discipline Gate** (`pre-trade-discipline-gate`) | 本番 | はい | はい | 93.3% |
| **Quant Method Selector** (`quant-method-selector`) | その他 (experimental) | いいえ | はい | not yet measured |
| **Rebound Episode Analyzer** (`rebound-episode-analyzer`) | その他 (experimental) | はい | はい | 100.0% |
| **Relative Strength Ranker** (`relative-strength-ranker`) | ベータ | はい | はい | 86.2% |
| **Research Sequence Runner** (`research-sequence-runner`) | その他 (experimental) | はい | はい | not yet measured |
| **Residual Edge Analyzer** (`residual-edge-analyzer`) | ベータ | はい | はい | 82.4% |
| **Scenario Analyzer** (`scenario-analyzer`) | 本番 | いいえ | はい | not yet measured |
| **Sector Analyst** (`sector-analyst`) | 本番 | はい | はい | 80.1% |
| **Signal Postmortem** (`signal-postmortem`) | 本番 | はい | はい | 80.4% |
| **Skill Designer** (`skill-designer`) | 本番 | はい | はい | 100.0% |
| **Skill Idea Miner** (`skill-idea-miner`) | 本番 | はい | はい | 85.6% |
| **Skill Integration Tester** (`skill-integration-tester`) | 本番 | はい | はい | 70.5% |
| **Stanley Druckenmiller Investment** (`stanley-druckenmiller-investment`) | 本番 | はい | はい | 88.8% |
| **Start Date Risk Analyzer** (`start-date-risk-analyzer`) | その他 (experimental) | はい | はい | not yet measured |
| **Stockbee 20% Study** (`stockbee-20pct-study`) | ベータ | はい | はい | 78.9% |
| **Stockbee Episodic Pivot Analyzer** (`stockbee-episodic-pivot-analyzer`) | ベータ | はい | はい | 85.6% |
| **Stockbee Exhaustion Hammer Screener** (`stockbee-exhaustion-hammer-screener`) | ベータ | はい | はい | 87.6% |
| **Stockbee Momentum Burst Screener** (`stockbee-momentum-burst-screener`) | ベータ | はい | はい | 85.8% |
| **Stockbee Setup Fluency Trainer** (`stockbee-setup-fluency-trainer`) | ベータ | はい | はい | 89.5% |
| **Strategy Ablation Analyzer** (`strategy-ablation-analyzer`) | その他 (experimental) | はい | はい | 100.0% |
| **Strategy Pivot Designer** (`strategy-pivot-designer`) | 本番 | はい | はい | 94.1% |
| **Strategy Portfolio Analyzer** (`strategy-portfolio-analyzer`) | ベータ | はい | はい | 94.5% |
| **Strategy Research Journal** (`strategy-research-journal`) | ベータ | はい | はい | 92.0% |
| **Strategy Robustness Tester** (`strategy-robustness-tester`) | その他 (experimental) | はい | はい | not yet measured |
| **Strategy Signal Library** (`strategy-signal-library`) | その他 (experimental) | はい | はい | not yet measured |
| **Technical Analyst** (`technical-analyst`) | 本番 | はい | はい | 79.5% |
| **Theme Detector** (`theme-detector`) | 本番 | はい | はい | 86.7% |
| **Trade Hypothesis Ideator** (`trade-hypothesis-ideator`) | 本番 | はい | はい | 72.9% |
| **Trade Performance Coach** (`trade-performance-coach`) | 本番 | はい | はい | 98.7% |
| **Trade Signal Monitor** (`trade-signal-monitor`) | その他 (experimental) | はい | はい | not yet measured |
| **Trader Memory Core** (`trader-memory-core`) | 本番 | はい | はい | 87.4% |
| **Trading Skills Navigator** (`trading-skills-navigator`) | 本番 | はい | はい | 88.2% |
| **Trading Strategy Auditor** (`trading-strategy-auditor`) | ベータ | はい | はい | 95.8% |
| **Uptrend Analyzer** (`uptrend-analyzer`) | 本番 | はい | はい | 91.9% |
| **US Market Bubble Detector** (`us-market-bubble-detector`) | 本番 | はい | はい | 96.2% |
| **US Stock Analysis** (`us-stock-analysis`) | 本番 | いいえ | はい | not yet measured |
| **US Undervalued Growth Screener** (`us-undervalued-growth-screener`) | ベータ | はい | はい | 80.8% |
| **Value Dividend Screener** (`value-dividend-screener`) | 本番 | はい | はい | 87.0% |
| **VCP Intraday Entry** (`vcp-intraday-entry`) | ベータ | はい | はい | 87.0% |
| **VCP Screener** (`vcp-screener`) | 本番 | はい | はい | 89.6% |
| **Volatility Target Sizer** (`volatility-target-sizer`) | その他 (experimental) | はい | はい | 98.1% |
| **Weekly Performance Digest** (`weekly-performance-digest`) | 本番 | はい | はい | 94.9% |

## 入力証跡

上記の収集日時は各入力の測定日時とは異なります。生成ページの一致は再現性の確認であり、証跡の鮮度を保証しません。

| 入力 | 測定コミット | 測定 / 実行更新日時 | 出典 |
|---|---|---|---|
| catalog | not-yet-measured | not-yet-measured | not-yet-measured |
| per\_skill\_coverage\_pct | d35b19f2edc9db0d9d435b5b5215f402e63a2cda | 2026-12-28T16:03:54Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/52330226087/artifacts/18063254691 |
| beta\_since | bb99b25cc901c7cdfbe4e4b42fd1929903c86119 | 2026-12-28T16:24:33Z | skills-index.yaml (first-parent Git history) |
| dual\_axis\_score\_distribution | not-yet-measured | not-yet-measured | not-yet-measured |
| open\_high\_severity\_issues | not applicable (live issue state) | 2026-12-28T16:24:33Z | https://github.com/tradermonty/claude-trading-skills/issues |
| last\_successful\_ci\_timestamp | d35b19f2edc9db0d9d435b5b5215f402e63a2cda | 2026-12-28T16:03:54Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/52330226087 |
| drift\_status | 05039e40bbe6eb0ffd0f676e669a7101f54c8100 | 2026-12-28T16:24:06Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/52334985338 |
| production\_verification\_declarations | not-yet-measured | not-yet-measured | skills-index.yaml |
| executed\_smoke\_count | 9d63d606f18b5c76aaf521597ddaa461a88db3d5 | 2026-12-28T06:30:25Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/52238971924/artifacts/18028475316 |
| workflow\_replay | 05039e40bbe6eb0ffd0f676e669a7101f54c8100 | 2026-12-28T16:24:06Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/52334985338/artifacts/18065099584 |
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
| security\_review | 15 | 49 | 0 |
| unit\_tests | 16 | 45 | 3 |
| workflow\_contract | 5 | 33 | 26 |

## ランタイム指標（スナップショット）

高深刻度件数はリポジトリ全体の P0/P1 タイトル・ラベルによる集計であり、各スキルのリリース承認ではありません。

差分欄は main への push で直近に完了した CI の個別検査結果です。スモーク実行件数は直近に完了した夜間検査のコマンド数で、失敗を含み、スキップを除きます。

| 指標 | 値 |
|---|---|
| スナップショット基準日: | 2026-12-28T16:24:33Z |
| Dual-axis スコア分布 | not-yet-measured |
| 高深刻度の未解決 Issue | 3 |
| 直近の成功 CI | 2026-12-28T16:03:54Z |
| パッケージ差分 | clean |
| ドキュメント差分 | clean |
| ナビゲータ差分 | clean |
| スモーク実行件数 | 59 |
| 直近の成功ライブデータサンプル | not-yet-measured |

[週次ライブ検証](https://github.com/tradermonty/claude-trading-skills/issues/506)の実測日は、外部データを取得して検証に成功した記録から集計します。CI やオフラインのスモークテストの成功日は使用しません。
