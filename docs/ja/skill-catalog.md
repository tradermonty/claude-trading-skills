---
layout: default
title: スキル一覧
parent: 日本語
nav_order: 2
lang_peer: /en/skill-catalog/
permalink: /ja/skill-catalog/
---

# スキル一覧
{: .no_toc }

全106個のClaude Trading Skillsをカテゴリ別に紹介します。各スキルのAPI要件バッジで、利用に必要な外部サービスをすぐに確認できます。
{: .fs-6 .fw-300 }

> 検索は英語スキル名（"CANSLIM", "VCP", "FinViz"等）での検索を推奨します。日本語の部分一致検索は制限があります。
{: .note }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## バッジの凡例

| バッジ | 意味 |
|--------|------|
| <span class="badge badge-free">API不要</span> | 外部APIキーなしで動作 |
| <span class="badge badge-api">FMP必須</span> | FMP APIキーが必要 |
| <span class="badge badge-optional">FMP任意</span> | FMP APIキーがあると機能強化 |
| <span class="badge badge-optional">FINVIZ任意</span> | FINVIZ Eliteがあると高速化・精度向上 |
| <span class="badge badge-optional">Alpaca任意</span> | Alpacaはスキルの一部でのみ必要で、資格情報なしで使えるローカル経路があります |
| <span class="badge badge-api">Alpaca必須</span> | Alpaca証券口座が必要 |
| <span class="badge badge-workflow">ワークフロー</span> | 他スキルと連携するワークフロースキル |

---

## 運用ロールマトリクス

<!-- skills-index:start name="operational-roles-ja" -->
<!-- このマトリクスは skills-index.yaml から scripts/generate_catalog_from_index.py で自動生成されます。手動編集しないでください。 -->

| スキル | 運用ロール | standalone の理由 |
|---|---|---|
| `adaptive-position-sizer` | `research_only` | — |
| `ai-judgment-backtester` | `research_only` | — |
| `ai-trade-opportunity-ranker` | `research_only` | — |
| `backtest-expert` | `workflow_step` | — |
| `blind-backtest-replication` | `research_only` | — |
| `breadth-chart-analyst` | `standalone` | Directly analyzes user-supplied breadth charts without a workflow handoff. |
| `breakout-breadth-analyzer` | `standalone` | Computes a market-wide breakout success-rate reading on demand from supplied events, daily bars, or a fetched universe. |
| `breakout-trade-planner` | `workflow_step` | — |
| `canslim-screener` | `workflow_step` | — |
| `contrarian-setup-gate` | `workflow_step` | — |
| `cot-contrarian-detector` | `workflow_step` | — |
| `cross-sectional-edge-miner` | `research_only` | — |
| `crypto-regime-analyzer` | `standalone` | Provides an independent crypto regime assessment on demand. |
| `data-quality-checker` | `standalone` | Checks documents or compares dated equity panels offline. |
| `dividend-growth-pullback-screener` | `workflow_step` | — |
| `dividend-growth-ranker` | `standalone` | Ranks an explicitly dated universe and dividend snapshot on demand using the fixed G1 research rules. |
| `downtrend-duration-analyzer` | `research_only` | — |
| `drawdown-circuit-breaker` | `workflow_step` | — |
| `dual-axis-skill-reviewer` | `workflow_step` | — |
| `earnings-calendar` | `standalone` | Fetches an earnings calendar as an independent event-planning utility. |
| `earnings-trade-analyzer` | `workflow_step` | — |
| `economic-calendar-fetcher` | `standalone` | Fetches economic events as an independent planning utility. |
| `edge-candidate-agent` | `workflow_step` | — |
| `edge-concept-synthesizer` | `internal_component` | — |
| `edge-hint-extractor` | `workflow_step` | — |
| `edge-pipeline-orchestrator` | `research_only` | — |
| `edge-signal-aggregator` | `standalone` | Directly consolidates selected local research outputs into a ranked dashboard. |
| `edge-strategy-designer` | `internal_component` | — |
| `edge-strategy-reviewer` | `internal_component` | — |
| `event-edge-miner` | `research_only` | — |
| `execution-feasibility-analyzer` | `research_only` | — |
| `exit-manager` | `standalone` | Evaluates user-supplied long positions without broker execution or workflow handoffs. |
| `exposure-coach` | `workflow_step` | — |
| `failed-rally-screener` | `research_only` | — |
| `finviz-screener` | `standalone` | Builds a screener URL directly from a user's standalone screening request. |
| `forward-test-designer` | `workflow_step` | — |
| `ftd-detector` | `standalone` | Runs an independent follow-through-day assessment when requested. |
| `futures-position-sizer` | `workflow_step` | — |
| `fxmacrodata-calendar` | `standalone` | Fetches official macro calendar data directly for event-risk planning. |
| `genetic-strategy-search` | `research_only` | — |
| `ibd-distribution-day-monitor` | `standalone` | Runs an independent distribution-day risk assessment for QQQ or SPY. |
| `institutional-flow-tracker` | `standalone` | Produces an independent institutional ownership and flow assessment on demand. |
| `intraday-market-state-builder` | `research_only` | — |
| `japan-trader-tax-guide` | `standalone` | Educational Japan tax-planning reference for solo traders holding US stocks; no workflow handoff or broker execution. |
| `kanchi-dividend-review-monitor` | `workflow_step` | — |
| `kanchi-dividend-sop` | `workflow_step` | — |
| `kanchi-dividend-us-tax-accounting` | `workflow_step` | — |
| `lookahead-bias-tester` | `research_only` | — |
| `macro-regime-detector` | `workflow_step` | — |
| `manifoldbt-backtester` | `research_only` | — |
| `market-breadth-analyzer` | `workflow_step` | — |
| `market-environment-analysis` | `workflow_step` | — |
| `market-news-analyst` | `workflow_step` | — |
| `market-top-detector` | `workflow_step` | — |
| `mt5-robot-tester` | `research_only` | — |
| `news-reaction-failure-analyzer` | `workflow_step` | — |
| `options-strategy-advisor` | `standalone` | Provides self-contained options education, pricing, and scenario analysis. |
| `pair-trade-screener` | `standalone` | Screens and analyzes pair-trade candidates as a self-contained tool. |
| `parabolic-short-trade-planner` | `standalone` | Runs its own screening and conditional short-planning lifecycle. |
| `pead-screener` | `workflow_step` | — |
| `portfolio-complement-search` | `research_only` | — |
| `portfolio-ledger-reconciler` | `research_only` | — |
| `portfolio-manager` | `workflow_step` | — |
| `position-sizer` | `workflow_step` | — |
| `pre-trade-discipline-gate` | `workflow_step` | — |
| `quant-method-selector` | `research_only` | — |
| `rebound-episode-analyzer` | `research_only` | — |
| `relative-strength-ranker` | `standalone` | Ranks an explicitly dated complete universe on demand before optional setup screening. |
| `research-sequence-runner` | `research_only` | — |
| `residual-edge-analyzer` | `research_only` | — |
| `scenario-analyzer` | `workflow_step` | — |
| `sector-analyst` | `workflow_step` | — |
| `signal-postmortem` | `workflow_step` | — |
| `skill-designer` | `internal_component` | — |
| `skill-idea-miner` | `internal_component` | — |
| `skill-integration-tester` | `standalone` | Validates selected skill handoffs directly as a repository maintenance tool. |
| `stanley-druckenmiller-investment` | `workflow_step` | — |
| `start-date-risk-analyzer` | `research_only` | — |
| `stockbee-20pct-study` | `workflow_step` | — |
| `stockbee-episodic-pivot-analyzer` | `workflow_step` | — |
| `stockbee-exhaustion-hammer-screener` | `workflow_step` | — |
| `stockbee-momentum-burst-screener` | `workflow_step` | — |
| `stockbee-setup-fluency-trainer` | `workflow_step` | — |
| `strategy-ablation-analyzer` | `research_only` | — |
| `strategy-pivot-designer` | `research_only` | — |
| `strategy-portfolio-analyzer` | `research_only` | — |
| `strategy-research-journal` | `workflow_step` | — |
| `strategy-robustness-tester` | `research_only` | — |
| `strategy-signal-library` | `research_only` | — |
| `technical-analyst` | `workflow_step` | — |
| `theme-detector` | `workflow_step` | — |
| `trade-hypothesis-ideator` | `workflow_step` | — |
| `trade-performance-coach` | `workflow_step` | — |
| `trade-signal-monitor` | `research_only` | — |
| `trader-memory-core` | `workflow_step` | — |
| `trading-skills-navigator` | `standalone` | Acts as the direct user on-ramp that recommends, but does not join, workflows. |
| `trading-strategy-auditor` | `workflow_step` | — |
| `uptrend-analyzer` | `workflow_step` | — |
| `us-market-bubble-detector` | `standalone` | Produces an independent market bubble-risk assessment on demand. |
| `us-stock-analysis` | `standalone` | Produces a self-contained research report for a requested US equity. |
| `us-undervalued-growth-screener` | `standalone` | Executes an end-to-end US GARP screen from a minimal request. In Claude Code it runs a local direct-FMP pipeline that keeps bulk payloads out of model context, then completes selected SEC/IR underwriting and publishes only a scope-correct audited result. |
| `value-dividend-screener` | `workflow_step` | — |
| `vcp-intraday-entry` | `standalone` | Optional alert/paper-review check on a frozen VCP plan; never submits orders and is deliberately not a workflow step. |
| `vcp-screener` | `workflow_step` | — |
| `volatility-target-sizer` | `standalone` | Sizing calculator on a user-supplied price CSV with no upstream or downstream workflow handoffs; it does not consume or produce other skills' reports. |
| `weekly-performance-digest` | `standalone` | Generates a standalone weekly digest from supplied closed-trade records. |
<!-- skills-index:end name="operational-roles-ja" -->

---

## 1. 銘柄スクリーニング

| スキル | 説明 | API要件 |
|--------|------|---------|
| **CANSLIM Screener** | William O'NeilのCANSLIM手法で成長株を7コンポーネントスコアリング。四半期決算、年次成長、新高値、需給、リーダーシップ、機関投資家、市場方向を分析 | <span class="badge badge-api">FMP必須</span> |
| **VCP Screener** | Mark MinerviniのVolatility Contraction Pattern を、S&P 500 か米国の上場株全体から検出。広い候補の層（ゆるめた VCP、カップ・ウィズ・ハンドル、急騰後の短いベース）、先に見る Focus List、今日の上抜けの表を出し、Finviz のチャートの URL も付く | <span class="badge badge-api">FMP必須</span> |
| **[Relative Strength Ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }})** | 明示した米国株リスト全体を、営業日を揃えた調整済み価格と複数期間リターンで順位付け。実際の0〜100パーセンタイル、表示フィルター後も保持する元の順位、取得範囲の監査を提供。保存済みスナップショットで計算でき、FMP取得は任意。Beta | <span class="badge badge-optional">FMP任意</span> |
| **Stockbee Momentum Burst Screener** | Stockbee型の短期モメンタムバースト候補をスクリーニング。4%ブレイクアウト、ドルブレイクアウト、レンジ拡大トリガーをセットアップ品質・リスク幅で0-100点（A/B/Watch）評価。候補生成専用で technical-analyst / position-sizer に接続 | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">ローカルJSON任意</span> |
| **[Stockbee Exhaustion Hammer Screener]({{ '/ja/skills/stockbee-exhaustion-hammer-screener/' | relative_url }})** | Stockbee型の売り枯れハンマー候補をスクリーニング。流動性、直前モメンタム、押し目の深さ、undercut/reclaim、長い下ヒゲ、終値位置、ストップまでのリスクを評価する候補生成専用スキル | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">ローカルJSON任意</span> |
| **[Failed Rally Screener]({{ '/ja/skills/failed-rally-screener/' | relative_url }})** | 週足で過熱上昇した米国株・ETFを調整後から追跡し、戻りの失敗と、確定足での20日線・20週線割れを記録する。リサーチ用の監視リストで、建玉計算や発注はしない。実験的 | <span class="badge badge-optional">FMP任意</span> |
| **Finviz Screener** | 自然言語（日本語/英語）でFinVizスクリーニング条件を構築。500以上のフィルターコードに対応し、Chromeで結果を表示。**テーマクロス検索**（30以上のテーマ × 268サブテーマ）で「AI × 物流」「データセンター × 電力」等のナラティブベース検索が可能 | <span class="badge badge-optional">FINVIZ任意</span> |
| **Value Dividend Screener** | 高配当バリュー株をスクリーニング。P/E、P/B、配当利回り、3年成長トレンドで多段階フィルタリング | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">FINVIZ推奨</span> |
| **[US Undervalued Growth Screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }})** | Claude Code向け米国中小型GARPスクリーナー。FMP直接取得パイプラインとローカルキャッシュ、FY1予想正規化、流動性検証、フォワード同一基準バリュエーション、SBC調整FCF、公開前監査、自己完結型エビデンスバンドル | <span class="badge badge-optional">FMP推奨</span> |
| **Dividend Growth Pullback Screener** | 年間配当成長12%以上の高品質配当成長株で、RSI 40以下のプルバック中の銘柄を検出 | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">FINVIZ推奨</span> |
| **Earnings Trade Analyzer** | 直近決算銘柄を5要素加重スコアリング（ギャップ、トレンド、出来高、MA200、MA50）でA-Dグレード評価 | <span class="badge badge-api">FMP必須</span> |
| **PEAD Screener** | 決算ギャップアップ銘柄のPost-Earnings Announcement Drift パターンを週足分析。MONITORING→SIGNAL_READY→BREAKOUTのステージ管理 | <span class="badge badge-api">FMP必須</span> |
| **FTD Detector** | William O'Neilの手法でFollow-Through Day シグナルを検出。市場底打ち確認のためのデュアルインデックス追跡 | <span class="badge badge-api">FMP必須</span> |
| **Institutional Flow Tracker** | 13F SEC提出書類で機関投資家の蓄積・分配パターンを追跡。スーパーインベスター重み付き品質フレームワーク | <span class="badge badge-api">FMP必須</span> |

---

## 2. マーケット分析

| スキル | 説明 | API要件 |
|--------|------|---------|
| **Sector Analyst** | セクター・業種パフォーマンスチャートを分析し、マーケットサイクル理論に基づくローテーションパターンを評価 | <span class="badge badge-free">API不要</span> |
| **Breadth Chart Analyst** | S&P 500ブレッドインデックスと上昇トレンド比率チャートで市場の健全性を診断 | <span class="badge badge-free">API不要</span> |
| **Technical Analyst** | 週足チャートの純粋テクニカル分析。トレンド、サポート/レジスタンス、チャートパターン、モメンタム指標を識別 | <span class="badge badge-optional">FMP任意</span> |
| **[Market News Analyst]({{ '/ja/skills/market-news-analyst/' | relative_url }})** | WebSearch/WebFetchで過去10日間のニュースを収集。定量的インパクトスコアリングでランキング | <span class="badge badge-free">API不要</span> |
| **Market Environment Analysis** | グローバルマクロブリーフィング。株式指数、為替、コモディティ、金利、センチメントを網羅 | <span class="badge badge-free">API不要</span> |
| **[Market Breadth Analyzer]({{ '/ja/skills/market-breadth-analyzer/' | relative_url }})** | TraderMontyの公開CSVデータで6コンポーネントスコアリング（0-100）の市場幅評価 | <span class="badge badge-free">API不要</span> |
| **[Breakout Breadth Analyzer]({{ '/ja/skills/breakout-breadth-analyzer/' | relative_url }})** | 米国株で直近に63営業日の高値を終値で上抜けた銘柄のうち、5営業日後にコスト控除後も利益が残った割合を、指定日の寄り前に分かる直近20営業日分で集計し、その前の20営業日と比べる。イベントCSVからの研究再現、ローカル日足と時点別の銘柄リストからの検出、FMPでの日次更新に対応。過去のイベントの割合であり、確率や買いシグナルではない。experimental | <span class="badge badge-optional">FMP任意</span> |
| **Uptrend Analyzer** | 約2,800銘柄・11セクターの上昇トレンド比率を5コンポーネント複合スコアで診断 | <span class="badge badge-free">API不要</span> |
| **Macro Regime Detector** | クロスアセット比率分析で構造的マクロレジーム転換（1-2年ホライズン）を検出 | <span class="badge badge-optional">FMP任意</span> |
| **[US Market Bubble Detector]({{ '/ja/skills/us-market-bubble-detector/' | relative_url }})** | ミンスキー/キンドルバーガーフレームワークの8指標バブルメーター。ステージ別プレイブック付き | <span class="badge badge-free">API不要</span> |
| **Market Top Detector** | O'NeilのDistribution Days、MinerviniのLeading Stock劣化、Defensive Rotationで天井確率を検出 | <span class="badge badge-api">FMP必須</span> |
| **[IBD Distribution Day Monitor]({{ '/ja/skills/ibd-distribution-day-monitor/' | relative_url }})** | QQQ/SPYのIBD式Distribution Dayを日次検出。25セッション失効・5%上昇無効化を追跡し、d5/d15/d25クラスタからNORMAL/CAUTION/HIGH/SEVERE判定とTQQQ/QQQエクスポージャ推奨を生成 | <span class="badge badge-api">FMP必須</span> |
| **[Downtrend Duration Analyzer]({{ '/ja/skills/downtrend-duration-analyzer/' | relative_url }})** | 過去の下落トレンド期間（ピーク→トラフ）を分析し、セクター・時価総額別のインタラクティブヒストグラムを生成 | <span class="badge badge-api">FMP必須</span> |
| **[COT Contrarian Detector]({{ '/ja/skills/cot-contrarian-detector/' | relative_url }})** | COT Indexにより65のCFTC先物市場における大口投機筋の偏ったポジションを検出。ジェイソン・シャピロ式逆張り手法のステップ1 | <span class="badge badge-api">FMP必須</span> |
| **[News Reaction Failure Analyzer]({{ '/ja/skills/news-reaction-failure-analyzer/' | relative_url }})** | モンテカルロ検証済みのドリフト有意性検定により、偏った市場が好材料に反応しなかったかを判定。ジェイソン・シャピロ式逆張り手法のステップ2 | <span class="badge badge-api">FMP必須</span> |
| **[Contrarian Setup Gate]({{ '/ja/skills/contrarian-setup-gate/' | relative_url }})** | 偏りポジション・ニュースフェイリュア・価格アクションの3判定をフェイルクローズドな優先順位付き状態遷移マシンで統合し、ジェイソン・シャピロ式逆張り手法の判断中枢を担う。ベータ版、完全オフライン計算 | <span class="badge badge-free">API不要</span> |
| **[Crypto Regime Analyzer]({{ '/ja/skills/crypto-regime-analyzer/' | relative_url }})** | 無料・キー不要の公開データ6要素から暗号資産市場のレジーム健全性を定量化。オフラインスナップショットにも対応 | <span class="badge badge-free">API不要</span> |

---

## 3. テーマ・戦略

| スキル | 説明 | API要件 |
|--------|------|---------|
| **Theme Detector** | FINVIZの業種データで上昇・下落テーマを3次元スコアリング（Heat、Lifecycle、Confidence）で検出 | <span class="badge badge-optional">FMP任意</span> <span class="badge badge-optional">FINVIZ推奨</span> |
| **[Scenario Analyzer]({{ '/ja/skills/scenario-analyzer/' | relative_url }})** | ニュースヘッドラインから18ヶ月シナリオ分析。1次・2次・3次影響と推奨銘柄を生成 | <span class="badge badge-free">API不要</span> |
| **[Backtest Expert]({{ '/ja/skills/backtest-expert/' | relative_url }})** | 戦略仮説のパラメータ堅牢性検証、ウォークフォワード検証を含むプロフェッショナルグレード検証フレームワーク | <span class="badge badge-free">API不要</span> |
| **[manifoldbt Backtester]({{ '/ja/skills/manifoldbt-backtester/' | relative_url }})** | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine and emits the eight inputs backtest-expert scores _(EN, awaiting translation)_ | <span class="badge badge-free">API不要</span> |
| **[MT5 Robot Tester]({{ '/ja/skills/mt5-robot-tester/' | relative_url }})** | ローカルのMetaTrader 5 EAを再開可能な3ラウンドで一括検証し、上書きを防ぐファイル処理、決定論的ゲート、実行間学習を提供。Windows、MT5、EAファイル、ブローカーのtick dataが必要 | <span class="badge badge-free">API不要</span> |
| **[Stockbee 20% Study]({{ '/ja/skills/stockbee-20pct-study/' | relative_url }})** | +20% / -20% mover のモデルブックを日次で作成し、カタリスト、チャート文脈、将来リターン、コホート傾向を研究用に整理。売買シグナルではなく仮説作成専用 | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">ローカルJSON任意</span> |
| **Options Strategy Advisor** | Black-Scholesモデルで理論価格・グリークス算出。17以上のオプション戦略を教育的に解説 | <span class="badge badge-optional">FMP任意</span> |
| **Pair Trade Screener** | 共和分検定でペアトレード機会を検出。ヘッジ比率、半減期、z-scoreシグナルを算出 | <span class="badge badge-api">FMP必須</span> |
| **Stanley Druckenmiller Investment** | ドラッケンミラーの投資哲学をエンコード。マクロポジショニング、非対称リスク/リターン評価 | <span class="badge badge-free">API不要</span> |
| **Strategy Pivot Designer** | バックテスト停滞時に構造的に異なる戦略ピボット案を生成。4つの決定論的トリガーで局所最適を脱出 | <span class="badge badge-free">API不要</span> |
| **[Strategy Portfolio Analyzer]({{ '/ja/skills/strategy-portfolio-analyzer/' | relative_url }})** | 同じ資金を複数戦略へ配分する、明示的で全額投資のロングオンリー配分を比較。指定した資金源から調達した候補、同額の現金代替とパッシブ代替、1戦略ずつ外した対照、固定グリッドを扱う。リターンと保有銘柄の冗長性を別々に示し、リスク寄与、符号付きの指標差、危機時の効果と平常時の負担、上限の超過を報告する。重みの最適化も取引の承認もしない。ベータ版。監査向けの A10 ペアを1組出力でき、ジャーナル出力は次回 | <span class="badge badge-free">API不要</span> |
| **[Portfolio Complement Search]({{ '/ja/skills/portfolio-complement-search/' | relative_url }})** | 戦略を1本ずつ加え、元の配分を維持する場合や同額を現金・指数運用に回す場合と比較します。費用控除後のシャープレシオや最大ドローダウンが改善した組み合わせと、各候補の除外理由を確認できます。試験版です。 | <span class="badge badge-free">API不要</span> |

---

## 4. ポートフォリオ・執行

| スキル | 説明 | API要件 |
|--------|------|---------|
| **[Exit Manager]({{ '/ja/skills/exit-manager/' | relative_url }})** | 保存した買いポジションの決済ルールを評価し、発注せずに判定と理由を出力。 | <span class="badge badge-free">API不要</span> |
| **Portfolio Manager** | Alpaca MCP Serverでリアルタイム保有データを取得。資産配分、リスク指標、HOLD/ADD/TRIM/SELL推奨を生成 | <span class="badge badge-optional">Alpaca任意</span> |
| **[Trader Memory Core]({{ '/ja/skills/trader-memory-core/' | relative_url }})** | 投資仮説のライフサイクルを永続追跡。スクリーナー出力をIDEAとして登録し、ENTRY_READY→ACTIVE→CLOSEDのステート遷移、ポジションサイジング付与、レビュースケジュール、MAE/MFE付きポストモーテム生成をサポート | <span class="badge badge-optional">FMP任意</span> |
| **[Trade Performance Coach]({{ '/ja/skills/trade-performance-coach/' | relative_url }})** | クローズドトレード・部分クローズ・月次集計をプロセス／リスク／執行／行動パターン／レビュー品質の5軸でレビューし、OK/WARN/REVIEW_REQUIRED/RULE_VIOLATION/COOL_DOWN の verdict と次セッション運用ルール、人間判断ゲートを生成するポストトレードコーチ。 | <span class="badge badge-free">API不要</span> |
| **[Drawdown Circuit Breaker]({{ '/ja/skills/drawdown-circuit-breaker/' | relative_url }})** | trader-memory-coreの状態を読み、実現損益・連敗・週次/月次ドローダウンから TRADING_ALLOWED / COOLDOWN / HALTED を返す口座レベルの新規リスクゲート | <span class="badge badge-free">API不要</span> |
| **[Weekly Performance Digest]({{ '/ja/skills/weekly-performance-digest/' | relative_url }})** | クローズドトレードから週次パフォーマンスサマリを生成。勝率・期待値・プロフィットファクター・Rマルチプル・MAE/MFE と、ソーススキル／エグジット理由／テシスタイプ／セクター／メカニズム別の勝敗パターン分析を出力。ローカル計算のみ | <span class="badge badge-free">API不要</span> |
| **[Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }})** | Fixed Fractional、ATRベース、Kelly Criterionの3手法でリスクベースポジションサイズを計算 | <span class="badge badge-free">API不要</span> |
| **[Futures Position Sizer]({{ '/ja/skills/futures-position-sizer/' | relative_url }})** | 方向・エントリー・ストップから先物のコントラクト数を計算。検証済みの23銘柄契約仕様テーブル（乗数・ティックサイズ・ティック価値）を使用し、明示フラグまたはcontrarian-setup-gateのREADY_FOR_PLAN引き継ぎに対応。Beta。オフラインで動作 | <span class="badge badge-free">API不要</span> |
| **[Volatility Target Sizer]({{ '/ja/skills/volatility-target-sizer/' | relative_url }})** | 手元の CSV から単一資産や固定ウェイトのポートフォリオの保有比率と売買数量を計算。研究専用モードでは比率の引き上げにベンチマーク、引き下げに戦略のボラティリティを使用 | <span class="badge badge-free">API不要</span> |
| **[Breakout Trade Planner]({{ '/ja/skills/breakout-trade-planner/' | relative_url }})** | VCPスクリーナー出力からミネルヴィニ式ブレイクアウトトレードプランを生成。worst-case entryベースのGate、stop-limit bracketテンプレート（pre_place / post_confirm）、ポートフォリオヒート管理 | <span class="badge badge-free">API不要</span> |
| **[VCP Intraday Entry]({{ '/ja/skills/vcp-intraday-entry/' | relative_url }})** | 凍結した日足の VCP プランを、確定済みの米国 5 分足と同じ時間枠の相対出来高で確認します（ピボット超えの終値、レンジ上位 40%、RVOL 1.5 倍以上）。オフラインの signal と replay、アラートのみの live モードがあり、発注はしません。Beta | <span class="badge badge-free">API不要</span> |
| **[Parabolic Short Trade Planner]({{ '/ja/skills/parabolic-short-trade-planner/' | relative_url }})** | Parabolic Short 候補の日次スクリーナー（5因子加重スコア）と寄り前プラン生成器。候補ごとに3種類のトリガー（5min ORL ブレイク / First Red 5-min / VWAP fail）を条件付きプランとして出力。Alpaca ETB-only ショート確認は `requests` 直叩き（SDK 非依存）、SEC Rule 201 SSR トラッカー、blocking / advisory 分離型 manual confirmation | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">Alpaca任意</span> |
| **[Exposure Coach]({{ '/ja/skills/exposure-coach/' | relative_url }})** | ブレッド、レジーム、トップリスク、フローの各スキル出力を統合し、エクスポージャー上限（0-100%）、グロース/バリュー傾斜、NEW_ENTRY_ALLOWED / REDUCE_ONLY / CASH_PRIORITY推奨を含むマーケットポスチャーサマリーを生成 | <span class="badge badge-free">API不要</span> |
| **[US Stock Analysis]({{ '/ja/skills/us-stock-analysis/' | relative_url }})** | ファンダメンタル、テクニカル、同業比較を網羅した包括的米国株リサーチアシスタント | <span class="badge badge-free">API不要</span> |
| **Earnings Calendar** | FMP APIで今後の決算発表を取得。時価総額$2B以上の中大型株に焦点 | <span class="badge badge-api">FMP必須</span> |
| **Economic Calendar Fetcher** | FMP APIで7-90日間の経済イベントを取得。インパクト評価付き時系列レポート | <span class="badge badge-api">FMP必須</span> |
| **[FXMacroData Calendar]({{ '/ja/skills/fxmacrodata-calendar/' | relative_url }})** | FXMacroDataを使い公式ソースのマクロ発表カレンダーイベントを取得。トレードプランニングとイベントリスクフィルタに利用。USDの公開カレンダー行はキーなしで動作。Beta | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FXMacroDataキー任意</span> |
| **[Pre-Trade Discipline Gate]({{ '/ja/skills/pre-trade-discipline-gate/' | relative_url }})** | 注文計画を進める前に決定論的な事前チェックリストとフェイルクローズド判断ゲートを適用 | <span class="badge badge-free">API不要</span> |

---

## 5. 配当投資

| スキル | 説明 | API要件 |
|--------|------|---------|
| **[Dividend Growth Ranker]({{ '/ja/skills/dividend-growth-ranker/' | relative_url }})** | 日付を固定したローカルスナップショットにG1の増配ルールを適用。完了した4暦年の普通配当と初年より前の配当実績、3年DPS CAGR 5%以上、年ごとの減配なし、前年配当利回り0.5%以上、180日以内の普通配当を確認し、監査可能な順位と最大10銘柄×10%・残余BILの目標配分を出力。Betaのオフライン研究用スクリーナー。FMP MCPによる事前データ取得は任意 | <span class="badge badge-free">API不要</span> |
| **Kanchi Dividend SOP** | かんち式5ステップを米国株向け再現可能ワークフローに変換。閾値表、評価基準、銘柄メモテンプレを収録 | <span class="badge badge-optional">FMP推奨</span> |
| **Kanchi Dividend Review Monitor** | T1-T6トリガーで異常検知。OK/WARN/REVIEWの機械判定で強制点検キューを生成 | <span class="badge badge-optional">FMP推奨</span> |
| **Kanchi Dividend US Tax Accounting** | qualified/ordinaryの前提整理、保有期間チェック、口座配置の意思決定を支援 | <span class="badge badge-free">API不要</span> |
| **[Japan Trader Tax Guide]({{ '/ja/skills/japan-trader-tax-guide/' | relative_url }})** | 米国株・ETFを保有する日本居住の個人トレーダー向け教育ガイド（新NISAと特定口座の使い分け、米国10%源泉徴収と外国税額控除、スイング売買の譲渡所得・繰越控除の基礎。税務助言ではない）。Beta | <span class="badge badge-free">API不要</span> |

---

## 6. エッジリサーチパイプライン

| スキル | 説明 | API要件 |
|--------|------|---------|
| **Edge Candidate Agent** | 日次マーケット観察をリサーチチケットに変換。`strategy.yaml` + `metadata.json`をエクスポート | <span class="badge badge-optional">FMP任意</span> |
| **Edge Hint Extractor** | マーケットサマリーとアノマリーからヒントを抽出し `hints.yaml` を生成 | <span class="badge badge-free">API不要</span> |
| **Edge Concept Synthesizer** | リサーチチケットとヒントからエッジコンセプトを統合し `edge_concepts.yaml` を生成 | <span class="badge badge-free">API不要</span> |
| **Edge Strategy Designer** | エッジコンセプトから戦略ドラフト（`strategy_drafts/*.yaml`）を設計 | <span class="badge badge-free">API不要</span> |
| **Edge Strategy Reviewer** | 戦略ドラフトを8基準（C1-C8）で評価。PASS/REVISE/REJECT判定とエクスポート適格性を決定 | <span class="badge badge-free">API不要</span> |
| **Edge Pipeline Orchestrator** | エッジ研究パイプライン全体をエンドツーエンドでオーケストレーション。レビュー→修正フィードバックループ付き | <span class="badge badge-free">API不要</span> |
| **Edge Signal Aggregator** | edge-candidate-agent、theme-detector、sector-analyst、institutional-flow-trackerの出力を重み付け・重複排除・矛盾処理して確信度順ダッシュボードを生成 | <span class="badge badge-free">API不要</span> |
| **[Signal Postmortem]({{ '/ja/skills/signal-postmortem/' | relative_url }})** | エッジパイプラインやスクリーナーのシグナル結果を記録・分析。TRUE_POSITIVE/FALSE_POSITIVE/REGIME_MISMATCH分類、edge-signal-aggregatorへのウェイトフィードバック、スキル改善バックログ生成 | <span class="badge badge-optional">FMP任意</span> |
| **[Intraday Market State Builder]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }})** | 指定時刻までに受信したデータで監視銘柄の値動きと出来高を再現し、更新の遅れや欠損を銘柄ごとに示します。 | <span class="badge badge-free">API不要</span> |
| **[Adaptive Position Sizer]({{ '/ja/skills/adaptive-position-sizer/' | relative_url }})** | 同じ株式売買シグナルで、固定リスク、単純なルール、リッジ回帰による配分を比較します。実際に取ったリスクと費用控除後のシャープレシオ、最大ドローダウンを確認できます。 | <span class="badge badge-free">API不要</span> |
| **[AI Judgment Backtester]({{ '/ja/skills/ai-judgment-backtester/' | relative_url }})** | 元のルール、特徴量だけの順位付け、保存済みのAI判定を同じ条件で再生し、銘柄選択とタイミングが費用控除後の損益に与える影響を比較します。 | <span class="badge badge-free">API不要</span> |
| **[AI Trade Opportunity Ranker]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }})** | 監視銘柄や絞り込み済みの候補を4つの戦略ごとに順位付けし、上位に入った銘柄、上位から外れた銘柄、判定できなかった銘柄を確認します。 | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">Jev任意</span> |
| **[Trade Signal Monitor]({{ '/ja/skills/trade-signal-monitor/' | relative_url }})** | 監視銘柄を登録順に保ちながら、日中の戦略ごとに、新たに候補に入った銘柄、残った銘柄、有効期限が切れた銘柄を確認します。 | <span class="badge badge-free">API不要</span> |
| **[Rebound Episode Analyzer]({{ '/ja/skills/rebound-episode-analyzer/' | relative_url }})** | 同じ下落局面で繰り返し出たシグナルをまとめ、初回だけ買う場合と買い増す場合を同じ資金上限で比べます。回復まで観測できた期間を監査用に出力します。 | <span class="badge badge-free">API不要</span> |
| **[Residual Edge Analyzer]({{ '/ja/skills/residual-edge-analyzer/' | relative_url }})** | 戦略のリターン系列を、宣言したベースライン・エクスポージャーと残差エッジに分解。HAC推定を用いたOLSアトリビューション、ローリング安定性、代替ベースライン感応度、レジーム別内訳を出力し、市場・モメンタム・セクターへの連動を超えた独自アルファの有無を判定 | <span class="badge badge-free">API不要</span> |
| **[Cross-Sectional Edge Miner]({{ '/ja/skills/cross-sectional-edge-miner/' | relative_url }})** | 個別株の3つの選別指標を同じ時点の単純モメンタムと比較し、順位相関・五分位別収益・売買費用の影響を測定 | <span class="badge badge-free">API不要</span> |
| **[Event Edge Miner]({{ '/ja/skills/event-edge-miner/' | relative_url }})** | 決算発表直前の予想と実績の差、初動、決算集中日ごとに同業他社との収益差を検証 | <span class="badge badge-free">API不要</span> |
| **[Quant Method Selector]({{ '/ja/skills/quant-method-selector/' | relative_url }})** | トレード研究の問いに合わせて、統計検定、特徴量の診断、機械学習、検証方法を選ぶ。単純な比較対象、採用しない手法とその理由、情報漏れを防ぐ検証設計、最初の実験を示す。研究設計の相談用で、データ取得、モデル学習、バックテストの実行機能は持たない。experimental | <span class="badge badge-free">API不要</span> |
| **[Blind Backtest Replication]({{ '/ja/skills/blind-backtest-replication/' | relative_url }})** | 独立実装の初回提出を全員分固定してから作者の結果と照合します。最初の不一致を特定し、監査項目 A1 の再現証拠を出力します。 | <span class="badge badge-free">API不要</span> |
| **[Lookahead Bias Tester]({{ '/ja/skills/lookahead-bias-tester/' | relative_url }})** | 未来のデータを削除・変更し、過去の判断、注文、純資産に影響が出るかを検査します。未検査の入力を示し、監査項目 A2 の証拠を出力します。 | <span class="badge badge-free">API不要</span> |
| **[Execution Feasibility Analyzer]({{ '/ja/skills/execution-feasibility-analyzer/' | relative_url }})** | 注文時点の価格と余力、受渡日を使って約定を再現します。理論値との差を示し、資金台帳と監査項目 A4 向けの約定明細を出力します。 | <span class="badge badge-free">API不要</span> |
| **[Portfolio Ledger Reconciler]({{ '/ja/skills/portfolio-ledger-reconciler/' | relative_url }})** | 約定・受渡・株式分割・配当などの記録から日々の現金残高、保有数量、純資産額を再計算します。別の記録と初めて食い違った日と項目を特定し、関連する取引や処理を示します。 | <span class="badge badge-free">API不要</span> |
| **[Strategy Ablation Analyzer]({{ '/ja/skills/strategy-ablation-analyzer/' | relative_url }})** | 各ルールがコスト控除後のリターンと最大ドローダウンに与える影響を測ります。ルール同士の相互作用を調べ、現金保有や投資比率をそろえた場合と比較します。 | <span class="badge badge-free">API不要</span> |
| **[Strategy Robustness Tester]({{ '/ja/skills/strategy-robustness-tester/' | relative_url }})** | 戦略のパラメータを少し変えたり、約定を遅らせたりしたときに、同じベンチマークに対する優位性が逆転するかを調べます。価格にノイズを加えた場合やエントリー時点を無作為に変えた場合も比較し、未検証の条件を示します。試験版です。 | <span class="badge badge-free">API不要</span> |
| **[Strategy Signal Library]({{ '/ja/skills/strategy-signal-library/' | relative_url }})** | 判断時点で入手できた日足データを使い、6種類の指標を検証します。高値更新や出来高の条件、指標の交差を判定し、データ不足や到着遅れで判定できない理由も示します。試験版です。 | <span class="badge badge-free">API不要</span> |
| **[Genetic Strategy Search]({{ '/ja/skills/genetic-strategy-search/' | relative_url }})** | 同じ日足の条件・取引コスト・試行回数の上限で遺伝的探索とランダム探索を比較します。失敗した試行も記録し、選んだ候補を固定して別の期間で検証します。試験版です。 | <span class="badge badge-free">API不要</span> |
| **[Research Sequence Runner]({{ '/ja/skills/research-sequence-runner/' | relative_url }})** | 検証済みの段階から研究を再開し、固定した候補だけを最終評価に回します。監査に不足している証拠も記録します。試験版です。 | <span class="badge badge-free">API不要</span> |
| **[Forward Test Designer]({{ '/ja/skills/forward-test-designer/' | relative_url }})** | フォワードテストを始める前に計画を作ります。必要な独立した取引数と期間を見積もり、誤検出率と検出力を乱数シード固定のシミュレーションで確かめ、中間確認の時期と終了条件をハッシュ付きの計画に残します。観測や発注は始めません。 | <span class="badge badge-free">API不要</span> |
| **[Start Date Risk Analyzer]({{ '/ja/skills/start-date-risk-analyzer/' | relative_url }})** | 運用開始月ごとに3・6・12か月後の純損益、最大ドローダウン、元本回復までの期間を比較します。継続運用中の戦略の履歴と新規口座ごとの再現結果を分けて集計します。試験版です。 | <span class="badge badge-free">API不要</span> |
| **[Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }})** | 完了したバックテストをフォワードテストの前に監査。証拠ファイルを SHA-256 で実行に結び付け、日次の NAV またはリターン系列から指標を再計算し、研究上の処分を 1 つ出力する（INVALID_BACKTEST、INSUFFICIENT_EVIDENCE、ARCHIVE、HOLD、SHADOW_REVIEW_CANDIDATE）。ベータ版。SHADOW_REVIEW_CANDIDATE には完全で事前宣言された証拠が必要なため、実行の多くは INSUFFICIENT_EVIDENCE か HOLD で終わる。実取引は承認しない | <span class="badge badge-free">API不要</span> |
| **[Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }})** | 戦略ファミリーのリサーチ記録をオフラインの追記専用ジャーナルとして保持。仮説の改訂、全試行と実行、ホールドアウトの閲覧、理由つきの選択と却下を残し、試行数を透明に集計し、閲覧済みの検証期間を警告する。取引は承認しない。監査スキルのチェック A6 向けに `strategy_trial_ledger` を書き出せる。ベータ版で、計画との紐付けとディスカバリー台帳へのマッピングは次回 | <span class="badge badge-free">API不要</span> |

---

## 7. 品質・ワークフロー

| スキル | 説明 | API要件 |
|--------|------|---------|
| **Data Quality Checker** | 市場分析記事の点検、株式の過去データの検査、複数の提供元にまたがる株価・構成銘柄・分割・配当のオフライン照合 | <span class="badge badge-free">API不要</span> |
| **Dual Axis Skill Reviewer** | デュアルアクシス方式でスキル品質をレビュー。決定論的オートスコアリング + オプションLLMレビュー | <span class="badge badge-free">API不要</span> |
| **Skill Designer** | 構造化されたアイデア仕様からClaudeスキルを設計。SKILL.md、references、scripts、testsを含む完全なスキルディレクトリを生成 | <span class="badge badge-free">API不要</span> |
| **Skill Idea Miner** | Claude Codeセッションログからスキルアイデア候補を抽出・スコアリング・バックログ化 | <span class="badge badge-free">API不要</span> |
| **Skill Integration Tester** | CLAUDE.mdで定義されたマルチスキルワークフローをスキル存在、データ契約互換性、ハンドオフ整合性の観点で検証 | <span class="badge badge-free">API不要</span> |
| **[Trade Hypothesis Ideator]({{ '/ja/skills/trade-hypothesis-ideator/' | relative_url }})** | 取引記録から仮説に優先順位を付けるほか、目的に沿った戦略の設計や研究仕様の検査も可能。仕様を参照するカードはYAMLに変換できません。 | <span class="badge badge-free">API不要</span> |
| **[Stockbee Episodic Pivot Analyzer]({{ '/ja/skills/stockbee-episodic-pivot-analyzer/' | relative_url }})** | エピソディックピボット候補のカタリスト、価格、出来高、フォロースルーの根拠を分析 | <span class="badge badge-optional">FMP任意</span> |
| **[Stockbee Setup Fluency Trainer]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }})** | ローカル事例からStockbeeセットアップ認識を反復練習し、必要に応じてFMPデータで補強 | <span class="badge badge-optional">FMP任意</span> |
| **[Trading Skills Navigator]({{ '/ja/skills/trading-skills-navigator/' | relative_url }})** | オンランプ。自然言語のトレード目標から最適なワークフロー・スキルセット・API要件・セットアップ手順を推奨。決定論的レコメンダーと「該当ワークフロー未提供」の正直なギャップ提示。API不要・初心者向けパス対応 | <span class="badge badge-free">API不要</span> |
| **Weekly Trade Strategy** | 週次トレード戦略の構造化テンプレートとワークフロー | <span class="badge badge-workflow">ワークフロー</span> |

---

## どのスキルを使うべき？

目的に応じた推奨スキルを紹介します。

### グロース株を見つけたい

- **CANSLIM Screener** - O'Neilの手法で成長株をスコアリング
- **VCP Screener** - Minerviniのボラティリティ収縮パターンを検出
- **FinViz Screener** - 自然言語で自由にグロース条件を指定

### 配当収入がほしい

- **[US Undervalued Growth Screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }})** - 米国中小型株の監査付きGARPスクリーニング
- **Value Dividend Screener** - 高配当バリュー株をスクリーニング
- **Dividend Growth Pullback Screener** - 増配株のプルバック買い機会を検出
- **[Dividend Growth Ranker]({{ '/ja/skills/dividend-growth-ranker/' | relative_url }})** - 日付を固定したデータからG1の普通配当成長を順位付けし、銘柄ごとの採否理由と目標配分を出力
- **Kanchi Dividend SOP** - かんち式5ステップで体系的に配当株を選定

### 市場環境を把握したい

- **Breadth Chart Analyst** - 市場幅の健全性を診断
- **Sector Analyst** - セクターローテーションのパターンを評価
- **Market Environment Analysis** - グローバルマクロの包括的ブリーフィング
- **Uptrend Analyzer** - 上昇トレンド比率で市場幅の健全性を定量化

### テーマ投資をしたい

- **Theme Detector** - 上昇・下落テーマを3次元スコアリングで検出
- **FinViz Screener** - AIテーマ、サイバーセキュリティ等のテーマフィルターが利用可能

### 決算モメンタムを狙いたい

- **Earnings Trade Analyzer** - 決算リアクションを5要素でスコアリング
- **PEAD Screener** - 決算後のプルバック→ブレイクアウトパターンを検出
- **Earnings Calendar** - 今後の決算日を時系列で把握

### 戦略を検証したい

- **[Backtest Expert]({{ '/ja/skills/backtest-expert/' | relative_url }})** - 戦略仮説のプロフェッショナルグレード検証
- **[manifoldbt Backtester]({{ '/ja/skills/manifoldbt-backtester/' | relative_url }})** - Executes a strategy spec and produces the metrics backtest-expert scores _(EN, awaiting translation)_
- **Strategy Pivot Designer** - 停滞した戦略から新しいアプローチを生成
- **[Strategy Portfolio Analyzer]({{ '/ja/skills/strategy-portfolio-analyzer/' | relative_url }})** - 候補の資金調達が複数戦略の配分に与える影響を、現金とパッシブの対照と比べる
- **[Portfolio Complement Search]({{ '/ja/skills/portfolio-complement-search/' | relative_url }})** - 試行数と資金の振り替え方を先に決め、ポートフォリオに追加する戦略の候補を絞る
- **[Intraday Market State Builder]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }})** - 遅れて届いた約定や訂正を反映する前の監視リストを確認する
- **[Adaptive Position Sizer]({{ '/ja/skills/adaptive-position-sizer/' | relative_url }})** - 売買ルールを固定し、取引ごとのリスク調整で費用控除後の成績が改善するかを検証する
- **[AI Judgment Backtester]({{ '/ja/skills/ai-judgment-backtester/' | relative_url }})** - 保有枠をそろえ、コストと判定の遅れを含めてもAI判定に効果があるかを調べる
- **[AI Trade Opportunity Ranker]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }})** - 反発候補30銘柄から先にチャートを確認する5銘柄を選ぶ
- **[Trade Signal Monitor]({{ '/ja/skills/trade-signal-monitor/' | relative_url }})** - 新たに確認対象になった銘柄と、データの更新が止まり候補から外れた銘柄を見分ける
- **[Rebound Episode Analyzer]({{ '/ja/skills/rebound-episode-analyzer/' | relative_url }})** - 反発戦略を裏付ける下落局面の数と買い増しの効果を確認する
- **[Blind Backtest Replication]({{ '/ja/skills/blind-backtest-replication/' | relative_url }})** - 独立した初回提出と凍結した作者の結果を照合する
- **[Lookahead Bias Tester]({{ '/ja/skills/lookahead-bias-tester/' | relative_url }})** - 将来の入力を変えて過去の判定への影響を調べる
- **[Execution Feasibility Analyzer]({{ '/ja/skills/execution-feasibility-analyzer/' | relative_url }})** - 注文時点の価格と資金で約定できたか確認する
- **[Portfolio Ledger Reconciler]({{ '/ja/skills/portfolio-ledger-reconciler/' | relative_url }})** - シミュレーション口座の現金・保有数量・純資産額が初めて食い違った日を調べる
- **[Strategy Ablation Analyzer]({{ '/ja/skills/strategy-ablation-analyzer/' | relative_url }})** - 資金とコストの条件をそろえ、各ルールの有無で戦略の成績がどう変わるか確認する
- **[Strategy Robustness Tester]({{ '/ja/skills/strategy-robustness-tester/' | relative_url }})** - 条件を少し変えると、同じベンチマークに対する戦略の優位性が逆転するか調べる
- **[Strategy Signal Library]({{ '/ja/skills/strategy-signal-library/' | relative_url }})** - 判断時点で入手できたデータだけで日足の条件が成立したか確かめる
- **[Genetic Strategy Search]({{ '/ja/skills/genetic-strategy-search/' | relative_url }})** - 同じ試行回数の上限で、日足ルールの遺伝的探索とランダム探索を比較する
- **[Research Sequence Runner]({{ '/ja/skills/research-sequence-runner/' | relative_url }})** - 最終評価を重複させず、中断した検証を再開する
- **[Forward Test Designer]({{ '/ja/skills/forward-test-designer/' | relative_url }})** - フォワードテストに必要な期間と終了条件を決める
- **[Start Date Risk Analyzer]({{ '/ja/skills/start-date-risk-analyzer/' | relative_url }})** - 運用開始月によって、初年度に損失が出た割合や元本回復までの期間がどう変わるかを調べる
- **[Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }})** - 全試行、改訂、却下、ホールドアウト閲覧を追記専用で記録

### ポートフォリオを管理したい

- **Portfolio Manager** - リアルタイム保有分析とリバランス推奨
- **[Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }})** - リスクベースのポジションサイズ計算
- **[Futures Position Sizer]({{ '/ja/skills/futures-position-sizer/' | relative_url }})** - 乗数とティック価値を考慮した先物コントラクト数の計算
- **[Volatility Target Sizer]({{ '/ja/skills/volatility-target-sizer/' | relative_url }})** - 選んだ目標ボラティリティに合わせた保有比率と売買数量の計算（利用者の CSV、算術のみ）
- **[Trader Memory Core]({{ '/ja/skills/trader-memory-core/' | relative_url }})** - 仮説登録からポストモーテムまで永続的にトラッキング

---

## API要件マトリクス

[実行方法別のFMP利用条件、保存ファイル・代替手段、推定リクエスト数を確認する]({{ '/ja/fmp-access/' | relative_url }})。

[AI Trade Opportunity Ranker]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }}) はオフラインで使えます。Jev で判定する場合だけ `TYPESAFE_API_KEY` が必要です。

| スキル | FMP | FINVIZ Elite | Alpaca |
|-------|-----|--------------|--------|
| Exit Manager | - | - | - |
| Blind Backtest Replication | - | - | - |
| Lookahead Bias Tester | - | - | - |
| Execution Feasibility Analyzer | - | - | - |
| Trading Strategy Auditor | - | - | - |
| Strategy Research Journal | - | - | - |
| Strategy Robustness Tester | - | - | - |
| Strategy Signal Library | - | - | - |
| Adaptive Position Sizer | - | - | - |
| AI Judgment Backtester | - | - | - |
| AI Trade Opportunity Ranker | - | - | - |
| Genetic Strategy Search | - | - | - |
| Research Sequence Runner | - | - | - |
| Backtest Expert | - | - | - |
| Breadth Chart Analyst | - | - | - |
| Breakout Breadth Analyzer | 任意 | - | - |
| Breakout Trade Planner | - | - | - |
| CANSLIM Screener | 必須 | - | - |
| Contrarian Setup Gate | - | - | - |
| COT Contrarian Detector | 必須 | - | - |
| Cross-Sectional Edge Miner | - | - | - |
| Crypto Regime Analyzer | - | - | - |
| Data Quality Checker | - | - | - |
| Dividend Growth Pullback Screener | 必須 | 推奨 | - |
| Dividend Growth Ranker | - | - | - |
| Downtrend Duration Analyzer | 必須 | - | - |
| Drawdown Circuit Breaker | - | - | - |
| Dual Axis Skill Reviewer | - | - | - |
| Earnings Calendar | 必須 | - | - |
| Earnings Trade Analyzer | 必須 | - | - |
| Economic Calendar Fetcher | 必須 | - | - |
| FXMacroData Calendar | - | - | - |
| Edge Candidate Agent | 任意 | - | - |
| Edge Concept Synthesizer | - | - | - |
| Edge Hint Extractor | - | - | - |
| Edge Pipeline Orchestrator | - | - | - |
| Edge Signal Aggregator | - | - | - |
| Edge Strategy Designer | - | - | - |
| Edge Strategy Reviewer | - | - | - |
| Exposure Coach | - | - | - |
| Failed Rally Screener | 任意 | - | - |
| Finviz Screener | - | 任意 | - |
| Forward Test Designer | - | - | - |
| FTD Detector | 必須 | - | - |
| Futures Position Sizer | - | - | - |
| IBD Distribution Day Monitor | 必須 | - | - |
| Institutional Flow Tracker | 必須 | - | - |
| Kanchi Dividend Review Monitor | 推奨 | - | - |
| Kanchi Dividend SOP | 推奨 | - | - |
| Kanchi Dividend US Tax Accounting | - | - | - |
| Macro Regime Detector | 任意 | - | - |
| manifoldbt Backtester | - | - | - |
| Market Breadth Analyzer | - | - | - |
| Market Environment Analysis | - | - | - |
| Market News Analyst | - | - | - |
| Market Top Detector | 必須 | - | - |
| MT5 Robot Tester | - | - | - |
| News Reaction Failure Analyzer | 必須 | - | - |
| Options Strategy Advisor | 任意 | - | - |
| Pair Trade Screener | 必須 | - | - |
| Parabolic Short Trade Planner | 必須 | - | 任意 |
| PEAD Screener | 必須 | - | - |
| Portfolio Complement Search | - | - | - |
| Portfolio Ledger Reconciler | - | - | - |
| Portfolio Manager | - | - | 任意 |
| Position Sizer | - | - | - |
| Pre-Trade Discipline Gate | - | - | - |
| Event Edge Miner | - | - | - |
| Quant Method Selector | - | - | - |
| Intraday Market State Builder | - | - | - |
| Rebound Episode Analyzer | - | - | - |
| Relative Strength Ranker | 任意 | - | - |
| Residual Edge Analyzer | - | - | - |
| Scenario Analyzer | - | - | - |
| Sector Analyst | - | - | - |
| Signal Postmortem | 任意 | - | - |
| Skill Designer | - | - | - |
| Skill Idea Miner | - | - | - |
| Skill Integration Tester | - | - | - |
| Stanley Druckenmiller Investment | - | - | - |
| Start Date Risk Analyzer | - | - | - |
| Stockbee 20% Study | 必須 | - | - |
| Stockbee Episodic Pivot Analyzer | 任意 | - | - |
| Stockbee Exhaustion Hammer Screener | 必須 | - | - |
| Stockbee Momentum Burst Screener | 必須 | - | - |
| Stockbee Setup Fluency Trainer | 任意 | - | - |
| Strategy Ablation Analyzer | - | - | - |
| Strategy Pivot Designer | - | - | - |
| Strategy Portfolio Analyzer | - | - | - |
| Technical Analyst | 任意 | - | - |
| Theme Detector | 任意 | 推奨 | - |
| Trade Hypothesis Ideator | - | - | - |
| Trade Performance Coach | - | - | - |
| Trade Signal Monitor | - | - | - |
| Trader Memory Core | 任意 | - | - |
| Trading Skills Navigator | - | - | - |
| Uptrend Analyzer | - | - | - |
| US Market Bubble Detector | - | - | - |
| US Stock Analysis | - | - | - |
| US Undervalued Growth Screener | 推奨 | - | - |
| Value Dividend Screener | 必須 | 推奨 | - |
| VCP Intraday Entry | - | - | - |
| VCP Screener | 必須 | - | - |
| Volatility Target Sizer | - | - | - |
| Weekly Performance Digest | - | - | - |
| Japan Trader Tax Guide | - | - | - |

「-」は不要を意味します。「必須」はそのプロバイダーなしでは実行できないこと、「推奨」は代替手段があるものの優先される経路であること、「任意」は機能強化にのみ使用することを意味します。
