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

スナップショット基準日: `2026-12-18T03:41:01Z`

## ライフサイクル

| 合計 | 本番 | ベータ | 知識のみ | 実行可能 | テストあり | テストなし |
|---:|---:|---:|---:|---:|---:|---:|
| 87 | 63 | 18 | 3 | 84 | 84 | 0 |

## テストカバレッジ

- 全体カバレッジ目標: 75.0%
- 全体カバレッジ下限: 75.0%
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
| オフライン（外部データなし） | 42 |

## ベータパイプライン

main で現在のベータ期間が始まった日から集計日までの経過日数です（UTC基準）。

| スキル | ベータ経過日数 |
|---|---:|
| `crypto-regime-analyzer` | 151 days |
| `dividend-growth-ranker` | 11 days |
| `fxmacrodata-calendar` | 150 days |
| `manifoldbt-backtester` | 111 days |
| `mt5-robot-tester` | 130 days |
| `relative-strength-ranker` | 6 days |
| `residual-edge-analyzer` | 140 days |
| `stockbee-20pct-study` | 172 days |
| `stockbee-episodic-pivot-analyzer` | 173 days |
| `stockbee-exhaustion-hammer-screener` | 172 days |
| `stockbee-momentum-burst-screener` | 180 days |
| `stockbee-setup-fluency-trainer` | 173 days |
| `strategy-portfolio-analyzer` | not yet measured |
| `strategy-research-journal` | not yet measured |
| `trade-performance-coach` | 207 days |
| `trading-strategy-auditor` | 2 days |
| `us-undervalued-growth-screener` | 109 days |
| `vcp-intraday-entry` | 12 days |

## スキル別ステータス

| スキル | ステータス | 実行可能 | テスト | カバレッジ |
|---|---|---|---|---|
| **Backtest Expert** (`backtest-expert`) | 本番 | はい | はい | 85.5% |
| **Breadth Chart Analyst** (`breadth-chart-analyst`) | 本番 | はい | はい | 98.1% |
| **Breakout Breadth Analyzer** (`breakout-breadth-analyzer`) | その他 (experimental) | はい | はい | 93.0% |
| **Breakout Trade Planner** (`breakout-trade-planner`) | 本番 | はい | はい | 83.5% |
| **CANSLIM Screener** (`canslim-screener`) | 本番 | はい | はい | 97.8% |
| **Contrarian Setup Gate** (`contrarian-setup-gate`) | 本番 | はい | はい | 98.2% |
| **COT Contrarian Detector** (`cot-contrarian-detector`) | 本番 | はい | はい | 88.4% |
| **Cross-Sectional Edge Miner** (`cross-sectional-edge-miner`) | その他 (experimental) | はい | はい | 92.6% |
| **Crypto Regime Analyzer** (`crypto-regime-analyzer`) | ベータ | はい | はい | 93.7% |
| **Data Quality Checker** (`data-quality-checker`) | 本番 | はい | はい | 91.0% |
| **Dividend Growth Pullback Screener** (`dividend-growth-pullback-screener`) | 本番 | はい | はい | 86.9% |
| **Dividend Growth Ranker** (`dividend-growth-ranker`) | ベータ | はい | はい | 84.7% |
| **Downtrend Duration Analyzer** (`downtrend-duration-analyzer`) | 本番 | はい | はい | 78.9% |
| **Drawdown Circuit Breaker** (`drawdown-circuit-breaker`) | 本番 | はい | はい | 90.6% |
| **Dual Axis Skill Reviewer** (`dual-axis-skill-reviewer`) | 本番 | はい | はい | 73.2% |
| **Earnings Calendar** (`earnings-calendar`) | 本番 | はい | はい | 75.6% |
| **Earnings Trade Analyzer** (`earnings-trade-analyzer`) | 本番 | はい | はい | 84.1% |
| **Economic Calendar Fetcher** (`economic-calendar-fetcher`) | 本番 | はい | はい | 88.2% |
| **Edge Candidate Agent** (`edge-candidate-agent`) | 本番 | はい | はい | 98.8% |
| **Edge Concept Synthesizer** (`edge-concept-synthesizer`) | 本番 | はい | はい | 91.9% |
| **Edge Hint Extractor** (`edge-hint-extractor`) | 本番 | はい | はい | 74.3% |
| **Edge Pipeline Orchestrator** (`edge-pipeline-orchestrator`) | 本番 | はい | はい | 91.8% |
| **Edge Signal Aggregator** (`edge-signal-aggregator`) | 本番 | はい | はい | 79.3% |
| **Edge Strategy Designer** (`edge-strategy-designer`) | 本番 | はい | はい | 99.3% |
| **Edge Strategy Reviewer** (`edge-strategy-reviewer`) | 本番 | はい | はい | 95.5% |
| **Event Edge Miner** (`event-edge-miner`) | その他 (experimental) | はい | はい | 92.2% |
| **Exit Manager** (`exit-manager`) | 本番 | はい | はい | 95.2% |
| **Exposure Coach** (`exposure-coach`) | 本番 | はい | はい | 84.2% |
| **Failed Rally Screener** (`failed-rally-screener`) | その他 (experimental) | はい | はい | 91.1% |
| **Finviz Screener** (`finviz-screener`) | 本番 | はい | はい | 97.7% |
| **FTD Detector** (`ftd-detector`) | 本番 | はい | はい | 91.4% |
| **Futures Position Sizer** (`futures-position-sizer`) | 本番 | はい | はい | 94.4% |
| **FXMacroData Calendar** (`fxmacrodata-calendar`) | ベータ | はい | はい | 96.3% |
| **IBD Distribution Day Monitor** (`ibd-distribution-day-monitor`) | 本番 | はい | はい | 93.4% |
| **Institutional Flow Tracker** (`institutional-flow-tracker`) | 本番 | はい | はい | 79.1% |
| **Kanchi Dividend Review Monitor** (`kanchi-dividend-review-monitor`) | 本番 | はい | はい | 82.2% |
| **Kanchi Dividend SOP** (`kanchi-dividend-sop`) | 本番 | はい | はい | 87.0% |
| **Kanchi Dividend US Tax Accounting** (`kanchi-dividend-us-tax-accounting`) | 本番 | はい | はい | 100.0% |
| **Macro Regime Detector** (`macro-regime-detector`) | 本番 | はい | はい | 87.0% |
| **manifoldbt Backtester** (`manifoldbt-backtester`) | ベータ | はい | はい | 87.8% |
| **Market Breadth Analyzer** (`market-breadth-analyzer`) | 本番 | はい | はい | 93.5% |
| **Market Environment Analysis** (`market-environment-analysis`) | 本番 | はい | はい | 88.3% |
| **Market News Analyst** (`market-news-analyst`) | 本番 | いいえ | いいえ | not yet measured |
| **Market Top Detector** (`market-top-detector`) | 本番 | はい | はい | 88.9% |
| **MT5 Robot Tester** (`mt5-robot-tester`) | ベータ | はい | はい | 79.0% |
| **News Reaction Failure Analyzer** (`news-reaction-failure-analyzer`) | 本番 | はい | はい | 79.4% |
| **Options Strategy Advisor** (`options-strategy-advisor`) | 本番 | はい | はい | 85.8% |
| **Pair Trade Screener** (`pair-trade-screener`) | 本番 | はい | はい | 93.9% |
| **Parabolic Short Trade Planner** (`parabolic-short-trade-planner`) | 本番 | はい | はい | 83.4% |
| **PEAD Screener** (`pead-screener`) | 本番 | はい | はい | 89.4% |
| **Portfolio Manager** (`portfolio-manager`) | 本番 | はい | はい | 97.6% |
| **Position Sizer** (`position-sizer`) | 本番 | はい | はい | 95.1% |
| **Pre-Trade Discipline Gate** (`pre-trade-discipline-gate`) | 本番 | はい | はい | 93.3% |
| **Quant Method Selector** (`quant-method-selector`) | その他 (experimental) | はい | はい | not yet measured |
| **Relative Strength Ranker** (`relative-strength-ranker`) | ベータ | はい | はい | 86.2% |
| **Residual Edge Analyzer** (`residual-edge-analyzer`) | ベータ | はい | はい | 82.4% |
| **Scenario Analyzer** (`scenario-analyzer`) | 本番 | いいえ | いいえ | not yet measured |
| **Sector Analyst** (`sector-analyst`) | 本番 | はい | はい | 80.1% |
| **Signal Postmortem** (`signal-postmortem`) | 本番 | はい | はい | 80.0% |
| **Skill Designer** (`skill-designer`) | 本番 | はい | はい | 100.0% |
| **Skill Idea Miner** (`skill-idea-miner`) | 本番 | はい | はい | 85.6% |
| **Skill Integration Tester** (`skill-integration-tester`) | 本番 | はい | はい | 70.5% |
| **Stanley Druckenmiller Investment** (`stanley-druckenmiller-investment`) | 本番 | はい | はい | 88.8% |
| **Stockbee 20% Study** (`stockbee-20pct-study`) | ベータ | はい | はい | 77.8% |
| **Stockbee Episodic Pivot Analyzer** (`stockbee-episodic-pivot-analyzer`) | ベータ | はい | はい | 85.3% |
| **Stockbee Exhaustion Hammer Screener** (`stockbee-exhaustion-hammer-screener`) | ベータ | はい | はい | 88.0% |
| **Stockbee Momentum Burst Screener** (`stockbee-momentum-burst-screener`) | ベータ | はい | はい | 86.2% |
| **Stockbee Setup Fluency Trainer** (`stockbee-setup-fluency-trainer`) | ベータ | はい | はい | 89.3% |
| **Strategy Pivot Designer** (`strategy-pivot-designer`) | 本番 | はい | はい | 95.9% |
| **Strategy Portfolio Analyzer** (`strategy-portfolio-analyzer`) | ベータ | はい | はい | not yet measured |
| **Strategy Research Journal** (`strategy-research-journal`) | ベータ | はい | はい | not yet measured |
| **Technical Analyst** (`technical-analyst`) | 本番 | はい | はい | 79.5% |
| **Theme Detector** (`theme-detector`) | 本番 | はい | はい | 86.1% |
| **Trade Hypothesis Ideator** (`trade-hypothesis-ideator`) | 本番 | はい | はい | 72.9% |
| **Trade Performance Coach** (`trade-performance-coach`) | ベータ | はい | はい | 96.2% |
| **Trader Memory Core** (`trader-memory-core`) | 本番 | はい | はい | 86.1% |
| **Trading Skills Navigator** (`trading-skills-navigator`) | 本番 | はい | はい | 86.1% |
| **Trading Strategy Auditor** (`trading-strategy-auditor`) | ベータ | はい | はい | 95.7% |
| **Uptrend Analyzer** (`uptrend-analyzer`) | 本番 | はい | はい | 91.9% |
| **US Market Bubble Detector** (`us-market-bubble-detector`) | 本番 | はい | はい | 96.2% |
| **US Stock Analysis** (`us-stock-analysis`) | 本番 | いいえ | いいえ | not yet measured |
| **US Undervalued Growth Screener** (`us-undervalued-growth-screener`) | ベータ | はい | はい | 81.9% |
| **Value Dividend Screener** (`value-dividend-screener`) | 本番 | はい | はい | 88.4% |
| **VCP Intraday Entry** (`vcp-intraday-entry`) | ベータ | はい | はい | 87.0% |
| **VCP Screener** (`vcp-screener`) | 本番 | はい | はい | 86.6% |
| **Volatility Target Sizer** (`volatility-target-sizer`) | その他 (experimental) | はい | はい | 98.1% |
| **Weekly Performance Digest** (`weekly-performance-digest`) | 本番 | はい | はい | 94.6% |

## 入力証跡

上記の収集日時は各入力の測定日時とは異なります。生成ページの一致は再現性の確認であり、証跡の鮮度を保証しません。

| 入力 | 測定コミット | 測定 / 実行更新日時 | 出典 |
|---|---|---|---|
| catalog | not-yet-measured | not-yet-measured | not-yet-measured |
| per\_skill\_coverage\_pct | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-17T16:51:39Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50102669279/artifacts/17141322146 |
| beta\_since | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-18T03:41:01Z | skills-index.yaml (first-parent Git history) |
| dual\_axis\_score\_distribution | not-yet-measured | not-yet-measured | not-yet-measured |
| open\_high\_severity\_issues | not applicable (live issue state) | 2026-12-18T03:41:01Z | https://github.com/tradermonty/claude-trading-skills/issues |
| last\_successful\_ci\_timestamp | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-17T16:51:39Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50102669279 |
| drift\_status | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-17T16:51:39Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50102669279 |
| production\_verification\_declarations | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-18T03:41:01Z | skills-index.yaml; config/ci-test-policy.yaml; examples/workflows/replay-coverage.yaml |
| executed\_smoke\_count | not-yet-measured | not-yet-measured | not-yet-measured |
| workflow\_replay | 405c5a88d3f5d6a9efc4858510fb8faf5f3a86bb | 2026-12-17T16:51:39Z | https://github.com/tradermonty/claude-trading-skills/actions/runs/50102669279/artifacts/17139563070 |
| latest\_successful\_live\_sample | not-yet-measured | not-yet-measured | not-yet-measured |

## 本番スキルの検証宣言

カタログ上の宣言です。この収集処理は元の監査を再実行しません。

| Axis | passed | not_verified | not_applicable |
|---|---:|---:|---:|
| data\_provenance | 0 | 62 | 1 |
| empirical\_validation | 0 | 55 | 8 |
| end\_to\_end\_replay | 4 | 33 | 26 |
| financial\_logic\_review | 0 | 62 | 1 |
| instruction\_contract | 0 | 63 | 0 |
| security\_review | 22 | 41 | 0 |
| unit\_tests | 12 | 48 | 3 |
| workflow\_contract | 4 | 33 | 26 |

## ランタイム指標（スナップショット）

高深刻度件数はリポジトリ全体の P0/P1 タイトル・ラベルによる集計であり、各スキルのリリース承認ではありません。

差分欄は main への push で直近に完了した CI の個別検査結果です。スモーク実行件数は直近に完了した夜間検査のコマンド数で、失敗を含み、スキップを除きます。

| 指標 | 値 |
|---|---|
| スナップショット基準日: | 2026-12-18T03:41:01Z |
| Dual-axis スコア分布 | not-yet-measured |
| 高深刻度の未解決 Issue | 10 |
| 直近の成功 CI | 2026-12-17T16:51:39Z |
| パッケージ差分 | clean |
| ドキュメント差分 | clean |
| ナビゲータ差分 | clean |
| スモーク実行件数 | not-yet-measured |
| 直近の成功ライブデータサンプル | not-yet-measured |
