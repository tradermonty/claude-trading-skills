---
layout: default
title: VCP Screener
grand_parent: 日本語
parent: スキルガイド
nav_order: 3
lang_peer: /en/skills/vcp-screener/
permalink: /ja/skills/vcp-screener/
---

# VCP Screener
{: .no_toc }

Mark Minervini の Volatility Contraction Pattern（VCP）と、本人が実際に買うベースを、S&P 500 か米国の上場株全体から探すスキルです。毎回、厳しい VCP、広い候補の一覧、先に見る Focus List、今日の上抜けを出します。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/vcp-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/vcp-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

VCP Screenerは、Mark Minerviniが著書「Trade Like a Stock Market Wizard」で解説したVolatility Contraction Pattern (VCP) を自動検出するスキルです。Stage 2上昇トレンドにある銘柄の中から、ボラティリティが段階的に収縮しブレイクアウトに近づいている銘柄を識別します。

**主な特徴:**
- **3フェーズパイプライン:** プレフィルタ → トレンドテンプレート → VCP検出・スコアリング
- **Minerviniのトレンドテンプレート:** 7ポイントのStage 2フィルター
- **VCPパターン分析:** T1/T2/T3の収縮深度、収縮比率、出来高ドライアップ検出
- **トレードセットアップ生成:** ピボットポイント、ストップロス、リスク%を自動計算
- **2軸スコアリング:** パターンの品質（Quality）とエントリー可能性（Execution State）を分離。強いが延長済みの銘柄に誤って買いシグナルを出すことを防止
- **チューニング可能:** バックテストや研究用に全パラメータを調整可能
- **広い候補の層:** 厳しい VCP に加えて、ゆるめた VCP、カップ・ウィズ・ハンドル、急騰後の短いベースを候補として拾う。2021 年の選手権のエントリーでは、厳しい VCP は 0 件、候補の層は 20 件中 15 件を拾った
- **先に見る順番:** Focus List（注目）と Breakouts Today（今日の上抜け）で、読む銘柄を数十件に絞る
- **米国全体:** `--universe-us` で、NYSE、NASDAQ、AMEX の普通株と ADR、約 2,300 銘柄を対象にできる

**解決する問題:**
- 数百銘柄からVCPパターンを手動で探す手間を自動化
- 定量的なパターン品質スコアリングで主観を排除
- 具体的なエントリーポイントとリスク管理値を提示

**1 回の実行で出るもの（2026-11-30 の終値、米国の上場株全体）:**

| 表 | 中身 | 件数 |
|---|---|---|
| Breakouts Today | 狭い一休みの高値か候補のピボットを、出来高 1.4 倍以上で上抜けた銘柄 | 24 |
| Focus List | 12 か月の強さが上位半分、ピボットの -5%〜+3%、ベースの深さ 8% 以内の候補 | 54 |
| Setup Candidates | ゆるめた VCP、カップ・ウィズ・ハンドル、急騰後の短いベースで、ピボットの -8%〜+3% にある銘柄 | 246 |
| Strict VCP | これまでの `valid_vcp` を満たす銘柄。「Finviz Charts」の URL として出る | 7 |
| Quick Scan / Section A / Section B | 分析した全銘柄を総合点の順に並べた一覧とトレードセットアップ。`entry_ready` で A と B に分かれる | `--top` で指定した件数 |

---

## 2. 前提条件

> FMP APIキーが必須です。無料プランの 250回/日 の枠はデフォルトの上位100候補のスクリーニングを賄えますが、無料プランでは気配値リクエストが拒否されることがあります（HTTP 402/403）。その場合は VCP 候補ではなくプラン制限として報告され、有料プランが必要になることがあります（[FMP プラン]({{ '/ja/getting-started/' | relative_url }}#fmp-plans) を参照）。全S&P 500のスクリーニング（`--full-sp500`）にはPaidティアが推奨されます。
{: .api_required }

| 項目 | 要否 | 説明 |
|------|------|------|
| FMP APIキー | 必須 | 株価データ、コンポーネント情報の取得 |
| Python 3.7+ | 必須 | スクリプト実行用 |

**APIキー設定:**

```bash
export FMP_API_KEY=your_key_here
```

### APIコール予算

| フェーズ | 概算コール数 | 内容 |
|---------|------------|------|
| プレフィルタ | 約101回 | 株価、出来高、52週ポジション |
| トレンドテンプレート | 約100回 | 260日ヒストリカルデータ |
| VCP検出 | 0回 | 既存データで計算（追加APIコール不要） |
| **合計** | **約201回** | 無料ティア（250回/日）で対応可能 |

---

## 3. クイックスタート

### 最小限の実行

```bash
# デフォルト: S&P 500、上位100候補をスクリーニング
python3 skills/vcp-screener/scripts/screen_vcp.py --output-dir reports/
```

### カスタムユニバース

```bash
# 特定銘柄のみ分析
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --universe AAPL NVDA MSFT AMZN META AVGO CRM ADBE \
  --output-dir reports/
```

### 対象を広げる

```bash
# S&P 500 の全銘柄
python3 skills/vcp-screener/scripts/screen_vcp.py --full-sp500 --output-dir reports/

# 米国の上場株と ADR 全体（API 約 2,300 回、10〜15 分）
python3 skills/vcp-screener/scripts/screen_vcp.py --universe-us --output-dir reports/
```

コンソールに、表ごとの Finviz のチャートの URL が出ます。開くとチャートをまとめて確かめられます。

### Claudeへの自然言語

```
S&P 500からVCPパターンを探して。ブレイクアウト候補を教えて。
米国株全体で VCP の候補を探して、今日の上抜けと注目の銘柄を見せて。
```

---

## 4. 仕組み

### 3フェーズパイプライン

```
Phase 1: プレフィルタ（Quote API）
  ↓ ~101 API calls
Phase 2: トレンドテンプレート（260日履歴）
  ↓ ~100 API calls
Phase 3: VCP検出・スコアリング・レポート生成
  ↓ 0 API calls（計算のみ）
```

**Phase 1: プレフィルタ**
- 株価、出来高、52週高値/安値ポジションで粗いフィルタリング
- 流動性、最低株価、基本的なトレンド条件を確認

**Phase 2: トレンドテンプレート**
- Minerviniの7ポイントStage 2基準を適用：
  1. 株価 > 150日SMA
  2. 150日SMA > 200日SMA
  3. 200日SMAが少なくとも1ヶ月上昇中
  4. 50日SMA > 150日SMA および 200日SMA
  5. 株価 > 50日SMA
  6. 株価が52週安値から25%以上上昇
  7. 株価が52週高値の75%以上
- スコア85以上（デフォルト）の銘柄のみ通過

**Phase 3: VCPパターン検出**
- ATRベースのZigZag分析で価格スイングを検出
- 連続する収縮（T1, T2, T3...）の深度と比率を計算
- 出来高のドライアップ（収縮中の出来高減少）を確認
- ピボットポイント（ブレイクアウト水準）を自動計算
- 複合スコアリングとレーティング付与

### VCPの核心: ボラティリティ収縮

典型的なVCPパターンは以下のように進行します：

```
T1（第1収縮）: 30%下落 → 回復
T2（第2収縮）: 15%下落 → 回復  ← T1の半分以下
T3（第3収縮）: 7%下落  → 回復  ← さらに縮小
                               ↑ ピボットポイント = ブレイクアウト水準
```

各収縮が前の収縮より浅くなることが、機関投資家の蓄積と売り圧力の消化を示しています。

---

### フェーズ 3 の後: 候補、注目、今日の上抜け（追加の API なし）

- **候補の層:** 厳しい VCP より広い一覧です。終値がピボットの -8%〜+3% にあり、次のどれかに当たる銘柄を拾います。ゆるめた VCP、カップ・ウィズ・ハンドルかチートの一休み、急騰の後の 2〜4 週の短いベースです。上場から 30〜199 日の銘柄も、上場直後の扱いで評価します。
- **並べ方:** 12 か月の強さ（SPY との差）、売買代金、出来高の細りの 3 つの順位で並べます。
- **注目:** 12 か月の強さが上位半分、ピボットの -5%〜+3%、ベースの深さ 8% 以内の 3 つを満たす候補に `focus` を付け、先に出します。ベースが浅いので、損切りを近くに置けます。
- **今日の上抜け:** 前日までの狭い一休み（3〜10 日、値幅 8% 以内、出来高は平均以下）の高値か、前日の候補のピボットを、50 日平均の 1.4 倍以上の出来高で上抜けた銘柄です。一休みの上抜けは、終値が 50 日移動平均より上であることも条件です。
- どれも、厳しい VCP の判定、総合点、執行の状態は変えません。

---

## 5. 使用例

### 例1: デフォルトスキャン

**プロンプト:**
```
VCPスクリーニングを実行して
```

**Claudeの動作:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py --output-dir reports/
```

**期待される出力:** S&P 500からVCPスコア上位20銘柄のレポート（各銘柄にピボット価格、ストップロス、リスク%を含む）

---

### 例2: カスタムユニバース

**プロンプト:**
```
半導体銘柄でVCPパターンを探して。NVDA, AVGO, AMD, MRVL, AMAT, LRCX, KLAC, TXN を分析して。
```

**Claudeの動作:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --universe NVDA AVGO AMD MRVL AMAT LRCX KLAC TXN \
  --output-dir reports/
```

**なぜ有用か:** 特定セクター内のVCPブレイクアウト候補を効率的に発見できます。

---

### 例3: 厳格な品質フィルタ

**プロンプト:**
```
高品質なVCPのみ表示して。最低3回の収縮、ブレイクアウト出来高2倍以上、トレンドスコア90以上で。
```

**Claudeの動作:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --min-contractions 3 \
  --breakout-volume-ratio 2.0 \
  --trend-min-score 90 \
  --output-dir reports/
```

**なぜ有用か:** より厳しい条件で、テキストブックVCPに近いパターンのみに絞り込めます。

---

### 例4: 収縮パターンの読み方

**プロンプト:**
```
VCPレポートの収縮データの見方を教えて
```

**Claudeの動作:**
- T1/T2/T3の深度と収縮比率の意味を解説
- 例: 「T1=25%, T2=12%, T3=5% の場合、収縮比率は0.48, 0.42。0.75以下なので健全な収縮パターンです」
- 出来高ドライアップ率の判読方法

**なぜ有用か:** VCPの品質を自分で判断するスキルが身につきます。

---

### 例5: エントリー準備 vs 拡張済み

**プロンプト:**
```
エントリー可能な銘柄だけ表示して。ピボットから3%以内のもの。
```

**Claudeの動作:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --mode prebreakout \
  --max-above-pivot 3.0 \
  --output-dir reports/
```

**なぜ有用か:** `prebreakout` モードで、すでにブレイクアウトして上昇しすぎた銘柄を除外し、まだエントリー可能な銘柄のみに集中できます。

---

### 例6: トレードセットアップの構築

**プロンプト:**
```
VCPの上位候補について、エントリー、ストップロス、リスク%を含むトレードプランを作って
```

**Claudeの動作:**
- VCPレポートからピボットポイント、ストップロス、リスク%を抽出
- Position Sizerスキルと連携して具体的な株数を計算
- エントリー条件: ピボットを出来高増加で上抜け

**なぜ有用か:** VCPスコアからそのまま実行可能なトレードプランを作成できます。

### 例7: 米国全体で毎朝のチェック

```bash
python3 skills/vcp-screener/scripts/screen_vcp.py --universe-us --output-dir reports/
```

レポートは上から読みます。
1. **Breakouts Today:** 今日、狭い一休みかピボットを出来高を伴って上抜けた銘柄。チャートと、水準からどれだけ上で引けたかを確かめます。5% 以上上なら追いかけない目安です。
2. **Focus List:** 強く、ピボットに近く、ベースが浅い候補。上抜けを待つ銘柄です。
3. **Setup Candidates:** 順位の順に並んだ監視リスト全体。注目から外れた銘柄もここで見られます。
4. **Quick Scan、Section A、Section B:** 分析した全銘柄を総合点の順に並べ、トレードセットアップを付けた一覧。`entry_ready` で A と B に分かれます。厳しい VCP だけの表はありません。Finviz Charts の「Strict VCP」の URL を開くか、`--strict` を付けて実行すると、この一覧が `valid_vcp` の銘柄だけになります。

2026-11-30 には、ADPT と FENC が上抜けてピボットより +4.6%、+4.8% 上で引け、候補の表から外れて Breakouts Today に出ました。CME は 3 日の一休みの高値 $314.58 を出来高 1.74 倍で抜け、早めの入り口として出ました。

**なぜ有用か:** 約 2,300 銘柄を、寄り付き前に読める数十件にまで絞れます。名人が実際に買うベースの形は落としません。

---

## 6. 出力の読み方

まず `evaluation_coverage` を確認します。評価済み件数 / 全件数と、`complete`・
`partial`・`not_evaluable` を表示します。評価が不完全な場合、候補0件は「機会なし」
ではなく **判定不能（undetermined）** です。有効なデータでの条件不一致は評価済み、
欠損データ・API/契約制限・候補数上限による除外は未評価として数えます。
候補の完全評価には、ベンチマークの取引日が253日、銘柄の取引日が30日必要です。各行に有効なISO日付があり、日付は重複せず新しい順に並んでいる必要があります。重複・日付なし・順序不正の履歴は未評価として扱います。価格と出来高は取得全履歴ではなく、実際に使う範囲だけ検証します。
表示上位件数や出力モードは評価件数を変更しません。対象は横断スクリーニングであり、
単一銘柄の履歴スキャンではありません。

**使用する価格・出来高の欠損:** 欠損、非有限値、真偽値、0以下の価格は0で補完せず、
該当コンポーネントを利用不可にします。有限の出来高0は有効です。RSは銘柄・指数の
リターン端点、Trend Templateは移動平均の対象期間、出来高分析は50本の基準値・直近窓・
収縮ゾーン・価格比較、停滞価格判定は指定したH/L/C窓だけを検証します。
VCPパターンも指定lookbackのH/L/Cだけが対象です。終値を使う計算では、`close`キーが
存在しない場合だけ`adjClose`を使用でき、明示的に無効な終値は置換しません。
流動性は従来の`avgVolume`優先・当日`volume`へのフォールバックを維持し、
平均出来高0の場合も当日の出来高を使用します。

該当銘柄は総合スコア計算・順位付けの前に除外します。JSONの`results`には含めず、
`metadata.price_bar_gap_exclusions`に銘柄・日付付き理由・`data_gaps`を記録します。
Markdownには不完全なスクリーニングの警告と理由リスト、コンソールには除外件数を表示します。
クオートと提供された日付を明示し、日付がなければ`quote (date unavailable)`と表示します。
実行日を取引日として補いません。正常データの候補とレポートは変更しません。

RS・Trend Template・出来高の履歴本数不足は、パターン検出と同様に従来の0点とエラーを
返し、価格欠損フラグを追加しません。直接分析と履歴スキャンはこの動作を維持し、
横断スクリーニングの既存の最低履歴本数要件は変更しません。

履歴スキャンは使用窓に欠損があればレポート出力前に明示的に失敗します。合成クオートは
過去1年窓の全高値・安値、直近50本の出来高、基準日の終値を検証し、欠損安値を最小値から
除外しません。RS・Trend Template・出来高の欠損も「検出なし」にはしません。
使用範囲外の古い値と基準日より未来のバーは結果に影響しません。

### 2軸スコアリング

各銘柄は **品質レーティング**（パターンの強さ）と **Execution State**（エントリータイミング）の2軸で評価されます。最終レーティングは Execution State により上限が設定されます。

**Execution State（エントリー状態）:**

| 状態 | 意味 | 最大レーティング |
|------|------|----------------|
| Pre-breakout | ピボット以下（理想的なエントリーゾーン） | 制限なし |
| Breakout | ピボット上0-3% + 出来高確認 | 制限なし |
| Early-post-breakout | ピボット上3-5%、または0-3%で出来高未確認 | Strong VCP |
| Extended | ピボット上5-10% | Developing VCP |
| Overextended | ピボット上10%超 or SMA200上50%超 | Weak VCP |
| Damaged | SMA50以下 or ストップ割れ | No VCP |
| Invalid | 株価 < SMA50 < SMA200 | No VCP |

**品質レーティング（State Cap前）:**

| レーティング | スコア | 意味 | 推奨アクション |
|-------------|--------|------|---------------|
| **Textbook VCP** | 90+ | 教科書的な完璧パターン | ピボットで積極的買い |
| **Strong VCP** | 80-89 | 強力なパターン | ピボットで標準買い |
| **Good VCP** | 70-79 | 良好なパターン | 出来高確認後に買い |
| **Developing** | 60-69 | 発展途上 | ウォッチリスト、さらなる収縮を待つ |
| **Weak / No VCP** | <60 | パターン不完全 | 見送り |

### レポートの主要フィールド

| フィールド | 説明 |
|----------|------|
| Quality Score | 品質スコア（0-100） |
| Quality Rating | State Cap前のレーティング |
| Rating | State Cap後の最終レーティング |
| Execution State | エントリー状態（7段階） |
| Pattern Type | パターン分類（Textbook VCP / VCP-adjacent / Extended Leader 等） |
| Contractions | 検出された収縮の数（T1, T2, T3...） |
| Volume Dry-up | 収縮中の出来高減少率 |
| Pivot Price | ブレイクアウトのエントリーポイント |
| Stop Loss | 推奨ストップロス水準 |
| Risk % | ピボットからストップまでの距離（%） |

---

### セットアップ候補（広い候補）

各分析には `setup_candidate` が付き、Markdown のレポートには「Setup Candidates (broader tier)」の表が出ます。これは `valid_vcp` より広い候補です。条件をゆるめた VCP か、カップ・ウィズ・ハンドルやチートの一休みがあり、終値がピボットの -8%〜+3% にある銘柄を拾います。ミネルヴィニ氏は値幅の収縮を、いろいろな形のベースに共通する性質として扱っています。そのため、厳しい VCP では拾えない、本人が実際に買ったベースも候補に出ます。2021 年の US Investing Championship のエントリーでは、判定できる 20 件のうち 15 件を拾います（厳しい VCP は 17 件中 0 件）。買いの合図ではなく、監視用の一覧です。`valid_vcp`、総合点、執行の状態は変えません。

3 つ目の型 `short_base` は、急騰の後の 2〜4 週の短いベースを拾います。条件は、+20% 以上の上昇の後で、高値からの下げが 20% 以内、出来高が細っていることです。VCP とカップがピボットにないときだけ試します。ミネルヴィニ氏のエントリー 132 件のうち、ほかの型で拾えなかった 21 件を拾いました。2026-11-24 の TGTX もその 1 件です。

上場から 30〜199 日の銘柄は、200 日線のトレンドテンプレートを満たせません。終値が上場来高値から 25% 以内のときだけ分析し、`young_stock: true` を付けます。定義は `references/minervini_setup_taxonomy.md` を参照してください。

表は `setup_candidate.rank` の順に並びます。その日の候補の中での 3 つの順位の平均です。12 か月の値上がり率から SPY の値上がり率を引いた値、直近 50 日の平均売買代金、出来高の細り（10 日 ÷ 50 日、小さいほど上）です。12 か月の強さが候補の上位半分にあり、終値がピボットの -5%〜+3% にあり、ベースの深さが 8% 以内の銘柄には `focus` の印が付き、「Focus List」として先に出ます。並べ方を決めるのに使っていない期間では、候補の約 3 分の 1 を残して、ミネルヴィニ氏のエントリー 17 件のうち 13 件を残しました（偶然なら約 6 件）。先に読む一覧で、買いの合図ではありません。

**今日の上抜け。** `early_entry` は、前日までの 3〜10 日でいちばん短い狭い一休み（値幅 8% 以内、出来高は平均以下）の高値を、50 日平均の 1.4 倍以上の出来高で終値が上回ったかを示します。`breakout_today` は、前日の候補の層のピボットを、同じ出来高の条件で上回ったかを示します。上抜けた日は候補の帯の外に出て候補の表から消えやすいため、「Breakouts Today」の表に別に出します。ミネルヴィニ氏のエントリー 132 件のうち 52 件の前後 1 日でこの条件が成り立ちました。偶然なら約 9.6 件です。上抜けた後の値動きは測っていません。

レポートには Finviz のチャートの URL も出ます。JSON の `finviz_urls`、Markdown の「Finviz Charts」、コンソールの 3 か所です。厳しい VCP の銘柄と、候補の層の銘柄を順位の順に並べ、1 つの URL に 50 銘柄までとします。

## 7. Tips & ベストプラクティス

### パラメータチューニング

| 目的 | 推奨設定 |
|------|---------|
| 高品質パターンのみ | `--min-contractions 3 --t1-depth-min 12.0` |
| より多くの候補 | `--min-contractions 2 --trend-min-score 80` |
| タイトなパターン | `--contraction-ratio 0.6` |
| 長期パターン | `--lookback-days 180 --min-contraction-days 10` |
| 短期パターン | `--lookback-days 60 --min-contraction-days 3` |

### エントリーのベストプラクティス

1. **ピボットを出来高で確認:** ブレイクアウト当日の出来高が50日平均の1.5倍以上を確認
2. **買いタイミング:** ピボットポイントを上抜けた日（または翌日寄付）
3. **ストップロス:** レポートの推奨ストップまたはVCPベースの底
4. **リスク管理:** 1トレードあたりのリスクをポートフォリオの1-2%に制限

### 候補の層の使い方

- **短い一覧から読む:** Focus List と Breakouts Today から見ます。候補の表全体は監視リストで、買いの一覧ではありません。
- **検証の限界を踏まえる:** 候補、注目、今日の上抜けの条件は、名人の過去の買いの日と偶然よりずっと多く重なることを確かめました。ただし、上抜けた後の値動きは測っていません。予測ではなく、読む順番として使います。

### よくある間違い

- ピボットから5%以上離れた銘柄を追いかけない（拡張リスク）
- 出来高なしのブレイクアウトは偽シグナルの可能性が高い
- ベアマーケットでのVCPエントリーは成功率が大幅に低下

---

## 8. 他スキルとの連携

### CANSLIM → VCP パイプライン

ファンダメンタル（CANSLIM）とテクニカル（VCP）の両方で高評価の銘柄を特定：

```
1. CANSLIM: 成長ファンダメンタルが強い上位銘柄を特定
2. VCP: --universe で候補を渡し、テクニカルエントリータイミングを評価
```

### VCP → Position Sizer

VCPのピボットとストップから最適なポジションサイズを計算：

```
1. VCP: ピボット$155、ストップ$148のセットアップを発見
2. Position Sizer: --entry 155 --stop 148 --account-size 100000 --risk-pct 1.0
```

### VCP → Technical Analyst

VCP候補の週足チャートを視覚的に確認：

```
1. VCP: スコア80以上の候補を特定
2. Technical Analyst: チャートパターン、サポート/レジスタンスの視覚的確認
```

### FinViz → VCP（プレスクリーニング）

FinVizのトレンドテンプレート条件で粗い絞り込みを行い、VCPの分析対象を絞る：

```
1. FinViz: ta_sma20_pa,ta_sma50_pa,ta_sma200_pa,ta_highlow52w_b0to25h
2. VCP: 候補銘柄のVCPパターン詳細分析
```

---

## 9. トラブルシューティング

### VCPパターンが検出されない

**原因:**
- マーケット全体がボラタイルで収縮パターンが少ない
- フィルター条件が厳しすぎる

**対処:**
1. `--min-contractions 2`（デフォルト）に戻す
2. `--trend-min-score` を80に下げる
3. `--lookback-days` を180に拡大
4. `--contraction-ratio` を0.80に緩和

### APIレートリミット

```
ERROR: 429 Too Many Requests
```

**対処:**
1. スクリプトは自動リトライ
2. `--max-candidates` を小さくしてAPIコールを削減
3. 全S&P 500（`--full-sp500`）は有料ティアが必要。米国の上場株全体（`--universe-us`）は API 約 2,300 回かかる

### スコアが全体的に低い

**原因:** ベアマーケットまたは横ばい相場ではVCPパターンが形成されにくい

**対処:**
1. VCPはStage 2上昇トレンド銘柄のパターンなので、弱気相場では候補が少ないのは正常
2. Breadth Chart AnalystやMarket Top Detectorで市場環境を確認
3. 市場回復を待つか、個別の強いセクターに集中

### entry_ready銘柄がない

**原因:** 候補銘柄がピボットから離れすぎ、または既にブレイクアウト済み

**対処:**
1. `--max-above-pivot` を5.0%に拡大（ただしリスク増大に注意）
2. ウォッチリストとして保存し、プルバックを待つ
3. `--mode all` で全候補を確認し、Developing（60-69）を監視

---

## 10. リファレンス

### CLIオプション一覧

```bash
python3 skills/vcp-screener/scripts/screen_vcp.py [OPTIONS]
```

| オプション | 説明 | デフォルト |
|-----------|------|-----------|
| `--api-key` | FMP APIキー | `$FMP_API_KEY` 環境変数 |
| `--max-candidates` | プレフィルタ後の最大候補数 | 100 |
| `--top` | レポート上位件数 | 20 |
| `--output-dir` | 出力ディレクトリ | カレントディレクトリ |
| `--universe` | カスタム銘柄リスト | S&P 500 |
| `--full-sp500` | 全S&P 500をスクリーニング | false |
| `--universe-us` | 米国の上場株と ADR をスクリーニングする。NYSE、NASDAQ、AMEX で、株価 10 ドル超、出来高 20 万株超。FMP の銘柄スクリーナーから作り、API 約 2,300 回、10〜15 分かかる。`--universe` とは併用できない | false |
| `--mode` | 出力モード: `all` / `prebreakout` | all |
| `--max-above-pivot` | entry_readyの最大ピボット超過% | 3.0 |
| `--max-risk` | entry_readyの最大リスク% | 15.0 |
| `--min-atr-pct` | 最低ATR%（低ボラ銘柄除外） | 1.0 |
| `--ext-threshold` | SMA50超過ペナルティ開始% | 8.0 |

### VCPチューニングパラメータ

| パラメータ | デフォルト | 範囲 | 効果 |
|-----------|-----------|------|------|
| `--min-contractions` | 2 | 2-4 | 高いほど厳格（少数の高品質パターン） |
| `--t1-depth-min` | 8.0% | 1-50 | 高いほど浅い第1収縮を除外 |
| `--breakout-volume-ratio` | 1.5x | 0.5-10 | 高いほど厳格な出来高確認 |
| `--trend-min-score` | 85 | 0-100 | 高いほど厳格なStage 2フィルター |
| `--atr-multiplier` | 1.5 | 0.5-5 | 低いほど敏感なスイング検出 |
| `--contraction-ratio` | 0.75 | 0.1-1 | 低いほど厳しい収縮要件 |
| `--min-contraction-days` | 5 | 1-30 | 高いほど長期の収縮を要求 |
| `--lookback-days` | 120 | 30-365 | 長いほど古いパターンも検出 |
| `--max-sma200-extension` | 50.0 | - | SMA200超過でOverextended判定の閾値% |
| `--wide-and-loose-threshold` | 15.0 | - | wide-and-loose判定の最終収縮深度% |
| `--strict` | false | - | 厳格モード（収縮3回以上、各7日以上、比率0.60） |

### 出力ファイル

| ファイル | 形式 | 用途 |
|----------|------|------|
| `vcp_screener_YYYY-MM-DD_HHMMSS.json` | JSON | プログラマティック利用 |
| `vcp_screener_YYYY-MM-DD_HHMMSS.md` | Markdown | 人間向けレポート |

### 関連ファイル

| ファイル | 説明 |
|----------|------|
| `skills/vcp-screener/SKILL.md` | スキル定義 |
| `skills/vcp-screener/references/vcp_methodology.md` | VCP理論とトレンドテンプレート解説 |
| `skills/vcp-screener/references/scoring_system.md` | スコアリング閾値とコンポーネントウェイト |
| `skills/vcp-screener/references/fmp_api_endpoints.md` | APIエンドポイントとレートリミット |
| `skills/vcp-screener/scripts/screen_vcp.py` | メインスクリプト |
| `skills/vcp-screener/scripts/calculators/` | パターン検出・スコアリングモジュール |
