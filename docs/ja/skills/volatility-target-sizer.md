---
layout: default
title: "Volatility Target Sizer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 75
lang_peer: /en/skills/volatility-target-sizer/
permalink: /ja/skills/volatility-target-sizer/
generated: false
---

# Volatility Target Sizer
{: .no_toc }

利用者の価格 CSV から、単一資産や固定ウェイトのポートフォリオの保有比率と売買数量を計算します。研究用に、比率を上げるときはベンチマーク、下げるときは戦略のボラティリティを使うルールも比較できます。目標ボラティリティ、計算期間、上限、バンドは利用者が決めます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/volatility-target-sizer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/volatility-target-sizer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

Volatility Target Sizer は、価格の履歴から、利用者が選んだ年率ボラティリティを目指す保有比率を計算し、その比率と現在の保有との差を株数に直します。すべて利用者の CSV に対する算術です。直近 N 本のリターンから実現ボラティリティを出し、`target_vol / realized_vol` で生の目標比率を求め、上限で頭打ちにし、小さな変化を無視するバンドを通し、任意のトレンド倍率を掛け、売買数量を出します。

> **保有比率の算術だけを行います。** 売買の推奨はしません。このスキルを使った結果としてのリターンやドローダウンなどについて、何も主張しません。ステータスは `experimental` です。このガイドの数値は、すべて例示の入力か、合成データから計算した出力です。推奨値ではなく、検証もされていません。取引コスト、スリッページ、税、借入金利は含まれません。
{: .warning }

**解決する問題:**
- 「このくらいのボラティリティにしたい」を、比率と株数に変換し、途中の段階をすべてレポートに残す
- 売買不要バンドで、小さな再計算が売買につながるのを防ぐ
- 単一資産、2 倍 ETF、365 日で年率換算する暗号資産、固定ウェイトの複数資産を同じ道具で扱う
- 各パラメータの出どころを記録し、ツールの既定値と取り違えないようにする

**主な機能:**
- `single` は単一資産の保有比率を計算し、`portfolio` はポートフォリオの実現ボラティリティに応じて固定ウェイトを調整します。どちらも `--target-vol`、`--cap`、`--band`、`--lookback`、`--periods-per-year`、`--band-mode` が必須です。
- 研究専用の `asymmetric` では 2 系列のボラティリティを使います。専用の入力と判定手順は例 10 に示します。
- 任意のトレンド倍率は `--trend-sma`、`--trend-multiplier`、`--trend-delay-sessions`、バンド後の倍率もある
- 数量はゼロ方向に丸める。既定は整数株で、`--fractional --share-precision N` は Position Sizer と同じ意味
- シグナルは終値で確定し、執行は翌営業日の寄り付き。`--as-of` より後の行は読まない
- 入力検証は fail-closed。エラーが出たら何も書かず、終了コードは 1

---

## 2. 前提条件

- **API キー:** 不要です。ネットワークは使いません。
- **Python 3.9 以上:** 標準ライブラリだけで動きます。追加パッケージは不要です。
- **単一資産の価格 CSV** にはヘッダー行、日付列、価格列が必要です。日付は ISO 形式の `YYYY-MM-DD` で、昇順、重複なしにします。株式分割と配当を調整した終値を使ってください。調整の有無はツールには分からないため、`--price-adjustment` で申告します。申告しない場合は `unknown` として警告が出ます。
- **ポートフォリオモード用の横長 CSV:** 日付列と、資産ごとの価格列です。列名は `--weights` に渡すシンボルと一致させます。
- **非対称ルールの研究** には、ベンチマークの終値と戦略の純資産価値（NAV）を、日付をそろえた別々の CSV で用意します。
- **利用者が決めるパラメータ** は目標ボラティリティ、上限、バンド、計算期間、年換算の本数です。`single` と `portfolio` ではバンドモードも選びます。各項目の考え方はスキル内の `references/parameter_guidance.md` にあります。

> 同梱の `assets/sample_prices_synthetic.csv` は合成データです。実在する銘柄や指数の価格ではなく、例とテストのためだけに使います。
{: .tip }

---

## 3. クイックスタート

Claude にこう伝えます。

```
1 つのファンドに口座の 80% を入れていて、価格 CSV があります。窓 20 本、年 252 本、目標ボラティリティ 0.20、上限 1.5、バンド 0.10 のとき、算術上の比率と数量はいくつですか。この数値は例にすぎません。
```

指定のないパラメータは、Claude が利用者に尋ねます。代わりに値を決めることはありません。同梱の合成サンプルでスクリプトを直接実行するには、次のようにします。数値は例示であり、推奨値ではなく、検証もされていません。

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --price-adjustment declared-adjusted \
  --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

合成サンプルのシグナル日 2025-03-21 では、実現年率ボラティリティが約 0.1666、生の目標が約 1.2005、最終目標比率が約 1.2005、数量は参照価格 109.079 で 367 の BUY になります。これらは合成ファイルと例示の入力に対する値です。上限が 1.0 を超えるため、レポートには借入の警告も付きます。

---

## 4. 仕組み

ここでは単一資産の計算手順を説明します。ポートフォリオの調整は例 7、研究用の非対称ルールは例 10 を参照してください。

1. **CSV を読み込んで検証する。** 日付は ISO 形式で、昇順、重複なしとします。価格は有限で、0 より大きくします。問題があればファイルを書く前に停止します。
2. **`--as-of` で切る。** その日付より後の行は計算に使いません。指定しなければ最終行がシグナル日です。
3. **ボラティリティを測る。** 単純リターンを作り、直近 `lookback` 本の標本標準偏差 (ddof=1) に `sqrt(periods_per_year)` を掛けます。
4. **生の目標を出し、上限をかける。** `raw = target_vol / realized_vol`、続いて `capped = min(raw, cap)`。上限が先です。
5. **バンドを適用する。** `posted-target` モードでは、上限後の値が掲示済み目標から `band + 1e-9` を超えて動いたときだけ、掲示済み目標を更新します。最初の有効な値で初期化します。
6. **任意の倍率をバンドの後に掛ける。** `final = posted x (終値が SMA 以下なら M) x M2`。
7. **要リバランスかを判定し、数量を出す。** `(final - current_weight) x account_equity / reference_price` をゼロ方向に丸めます。
8. **JSON と Markdown のレポートを書く。** 免責、利用者入力と明記したパラメータ、段階表、警告、入力の出どころが入ります。

| 段階 | 内容 |
|------|------|
| raw | `target_vol / realized_vol` |
| capped | `min(raw, cap)` |
| posted | バンドを超えない限り、前回の掲示済み目標を維持 |
| trend | 終値が SMA 以下のときだけ倍率 `M` |
| final | `posted x trend x バンド後の倍率` |

**バンドモード**

| モード | 要リバランスとなる条件 | 必要なもの |
|--------|----------------------|------------|
| `posted-target` | 掲示済み目標が更新された、またはトレンド状態で最終目標が変わった | 追加は不要。記録があれば `--posted-target` |
| `holdings` | 最終目標と `--current-weight` の差がバンドを超えた | `--current-weight` |

---

## 5. 使用例

以下のパラメータはすべて例示です。推奨値ではなく、検証もされていません。

### 例 1: 合成サンプルでの単一資産

**プロンプト:**
```
サンプルファイルで、目標 0.20、上限 1.5、バンド 0.10、窓 20 本のボラティリティ計算を実行してください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --price-adjustment declared-adjusted \
  --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

レポートには、ボラティリティ、目標の各段階、リバランス判定、警告が並びます。この実行の掲示済み目標は CSV の履歴リプレイで作ったため、CSV の開始日に依存するという警告が付きます。

### 例 2: 自分の掲示済み目標を渡す

**プロンプト:**
```
前回の掲示済み目標は 1.30 でした。ファイルのリプレイではなく、この値を使ってください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --posted-target 1.30 --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

`band_state.origin` は `user_supplied` になり、CSV の開始日は結果に影響しなくなります。次回のために、新しいレポートの `target.posted_after` を控えておきます。

### 例 3: 実際の保有と比べる

**プロンプト:**
```
掲示済み目標の履歴は使わず、保有が目標からバンド 1 本分以上離れているかだけ教えてください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode holdings \
  --current-weight 0.5 --account-equity 50000 \
  --output-dir reports/
```

掲示済み目標は使いません。`|final - current_weight|` がバンドを超えたときに要リバランスとなります。

### 例 4: トレンド倍率とバンド後の倍率

**プロンプト:**
```
終値が 200 本平均以下のときは 0.5 を掛け、さらに 0.9 を掛けてください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --trend-sma 200 --trend-multiplier 0.5 --post-band-multiplier 0.9 \
  --output-dir reports/
```

どちらの倍率もバンドの後に掛けるため、掲示済み目標の状態には入りません。行数が 201 本 (SMA の窓 + 遅延 + 1) に満たないときは失敗します。トレンド判定を黙って省くことはありません。

### 例 5: 2 倍 ETF

**プロンプト:**
```
日次リセットの 2 倍ファンドです。そのファンド自身の価格で、上限 1.0 として計算してください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv etf_prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode posted-target \
  --leverage-factor 2 --output-dir reports/
```

ボラティリティは ETF 自身の価格で測り、上限は利用者が決めます。`--leverage-factor` は計算を変えず、参考として `implied_underlying_exposure = final x 2` を出すだけです。日次リセットの商品は、数日にわたって原資産の固定倍率には一致しないため、この値はエクスポージャーの保証ではありません。指数のボラティリティから ETF の比率を逆算するモードはありません。

### 例 6: 365 日で年率換算する暗号資産

**プロンプト:**
```
BTC の日次終値で、年 365 本、窓 30 本です。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv btc_prices.csv --lookback 30 --periods-per-year 365 \
  --asset-class crypto --target-vol 0.40 --cap 1.0 --band 0.10 \
  --band-mode holdings --current-weight 0.5 --account-equity 50000 \
  --output-dir reports/
```

`--asset-class crypto` では、暦日が連続している必要があります。欠けた日があればエラーです。日次終値の区切りと取引所は利用者の責任で、レポートでも利用者提供の系列として扱います。

### 例 7: 固定ウェイトのポートフォリオ

**プロンプト:**
```
SPY と TLT を 60 対 40 で持ちます。この 2 つを目標ボラティリティ 0.10 にスケールしてください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py portfolio \
  --prices-csv wide_prices.csv --weights SPY=0.6,TLT=0.4 \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.10 --cap 1.0 --band 0.05 --band-mode posted-target \
  --holdings SPY=0.55,TLT=0.30 --account-equity 100000 \
  --output-dir reports/
```

利用者のウェイトは、窓のリターンに固定で当てはめます。スケール `k = min(target_vol / portfolio_vol, cap)` を全ウェイトに掛け、残りが現金です。現金がマイナスなら借入を意味します。選んだ全資産の価格がそろわない行は落とし、その本数を報告します。

### 例 8: 過去の日付で見る

**プロンプト:**
```
2025-01-31 時点なら、算術上はどうなっていましたか。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --as-of 2025-01-31 --output-dir reports/
```

それより後の行は読みません。as-of より後に行を足しても、出力は変わりません。

### 例 9: 端数株

**プロンプト:**
```
証券会社が端数株に対応しています。数量を小数 3 桁で出してください。
```

**コマンド:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode holdings \
  --current-weight 0.1 --account-equity 1000 --fractional --share-precision 3 \
  --output-dir reports/
```

### 例 10　保有比率の引き上げと引き下げに別の系列を使う（研究専用）

ベンチマークの調整済み終値（`date,close`）と戦略の NAV（`date,nav`）を使います。外部からの入出金の影響を取り除いた 1 口当たりの NAV には `--nav-basis unitized` を指定します。外部からの入出金が一切ない履歴に限り `--nav-basis no-external-flows` を使えます。

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py asymmetric \
  --benchmark-csv benchmark.csv --strategy-csv strategy.csv --nav-basis unitized \
  --as-of 2026-03-02 --next-open 2026-03-03T09:30:00-05:00 --prior-weight 0.75 \
  --benchmark-lookback 20 --strategy-lookback 60 --periods-per-year 252 \
  --benchmark-target-vol 0.12 --strategy-target-vol 0.10 \
  --cap 1 --band 0.05 --output-dir reports/
```

この例で省略できる引数は `--output-dir` だけです。両ファイルとも基準日（`--as-of`）の行が必要です。基準日までの日付を重複なく昇順でそろえます。この例ではリターン 60 本を計算するため、最低 61 行のデータが必要です。計算期間内で日付の間隔が 5 暦日を超えると処理を止めます。閾値は `--max-gap-days` で変更できます。判定は当日の引けまでのデータで行い、比率の適用時刻には次の取引日の寄り付きを UTC オフセット付きで指定します。

系列ごとに別の計算期間と目標ボラティリティを使い、`single` の `posted-target` と同じ方法で候補を計算します。どちらも前回の比率（`--prior-weight`）を基準とし、上限を適用してからバンドを判定します。倍率は使いません。変化幅が `band + 1e-9` を超えた場合だけ、その方向への変更を認めます。

1. 戦略側で引き下げの条件を満たせば、ベンチマーク側で引き上げの条件を満たしていても、戦略側の比率を採用します。
2. それ以外でベンチマーク側が引き上げの条件を満たせば、ベンチマーク側の比率を採用します。
3. どちらにも該当しなければ前回の比率を維持します。

例えば、上の設定で前回の比率が 75%、バンドが 5 ポイントのとき、ベンチマーク側の候補が 90%、戦略側が 60% なら、最終比率は 60% です。JSON と Markdown のレポートで、採用した判定とその理由、各系列を単独で使った場合の結果を確認できます。このモードでは注文を作成しません。

---

## 6. 出力の読み方

`single` と `portfolio` では、`--output-dir` に `volatility_target_sizer_<single|portfolio>_<シグナル日>.json` と `.md` が書かれます。同じ日付で再実行すると、上書きせず時刻の接尾辞が付きます。Markdown の先頭には免責と、すべてのパラメータが利用者の入力であるという一文が入ります。`asymmetric` の出力は例 10 を参照してください。

### 主な JSON フィールド

| フィールド | 説明 |
|-----------|------|
| `schema_version` | `"1.0"` |
| `parameters.source` | 常に `user_supplied`。これらの値にツールの既定値はありません |
| `execution` | `signal_at_close_execute_next_open`。シグナルは `signal_date` の終値で確定し、翌営業日の寄り付きで執行します |
| `volatility.realized_annualized` | 窓のリターンの標本標準偏差に `sqrt(periods_per_year)` を掛けた値 |
| `target.raw_uncapped`、`target.capped` | 生の目標と、上限後の値 |
| `target.cap_binding` | 生の目標が上限を超えたときに true。算術上の事実を示します |
| `target.posted_before`、`target.posted_after` | このシグナル日の前後のバンド状態。`posted_after` は次回の `--posted-target` に渡せます |
| `target.band_state.origin` | `replayed_from_csv` は CSV の開始日に依存、`user_supplied`、`holdings` モードの `not_used` |
| `target.final_target_weight`、`target.cash_weight` | 倍率適用後の比率と `1 - final`。現金がマイナスなら借入です |
| `rebalance.needed`、`rebalance.rule` | 要リバランスかと理由。`band_triggered`、`trend_state_changed`、`holdings_gap`、`none` のいずれか |
| `rebalance.side`、`rebalance.trade_quantity` | BUY、SELL、NONE のいずれかと、ゼロ方向に丸めた数量 |
| `implied_underlying_exposure` | `--leverage-factor` 指定時のみ。参考値の `final x L` |
| `input_provenance` | ファイル名、SHA-256、行数、最初と最後の日付、価格列、利用者が申告した調整の有無、`--as-of` 後に除いた行数 |
| `warnings` | 該当する警告のすべて。最後は必ず、算術のみであるという注記です |

ポートフォリオのレポートでは、`volatility` と `target` が `portfolio_vol` と `scale_k` に置き換わり、`weights`、`target_weights`、`cash_weight`、`per_asset[]` が加わります。

### 出る可能性のある警告

- 上限が 1.0 を超える場合は、目標に借入が必要です。借入コスト、証拠金維持率、強制決済リスクは計算に含まれません。
- 掲示済み目標を CSV からリプレイしたため、CSV の開始日に依存します。
- 価格の調整が `unknown`、または未調整と申告されています。
- 日付の欠落。株式は暦日で 5 日を超える間隔です。休場日は判定しません。
- 上限が効いています。
- 要リバランスですが、`--current-weight` か `--account-equity` がないため数量を計算していません。
- 日次リセットのレバレッジ商品は、原資産の固定倍率には一致しません。

---

## 7. ヒントとベストプラクティス

- **パラメータは自分で決める。** 推奨の目標ボラティリティ、上限、バンド、窓はありません。このガイドの例は、コマンドが動くように置いた値で、勧める値ではありません。
- **掲示済み目標は自分で記録する。** 次回の `--posted-target` に `target.posted_after` を渡せば、結果が CSV の開始位置に左右されません。
- **調整済み価格を使い、申告する。** `--price-adjustment declared-adjusted` で `unknown` の警告が消えるのは、申告が事実の場合だけです。
- **上限が 1.0 を超えるのは、借入を決めること。** 借入コスト、証拠金、強制決済はツールの計算に含まれません。そのような上限を使う前に、証券会社で確認してください。
- **タイミングを意識する。** シグナルはシグナル日の終値、執行は翌営業日の寄り付きを想定します。夜間のギャップは見えません。
- **警告を読む。** 警告は意図して出力に入れています。
- **サンプルを読み込みすぎない。** 合成ファイルは動作の確認用で、実際の市場については何も示しません。
- **過去の検証は別のツールで。** このスキルはバックテストをしません。Backtest Expert を使ってください。

---

## 8. 他のスキルとの組み合わせ

| ワークフロー | 組み合わせ方 |
|-------------|-------------|
| **ストップ基準のサイズ計算** | [Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }}) は、ストップ幅から 1 回の取引の数量を決めます。このスキルは、ボラティリティから保有比率を決め、ストップは使いません。疑問に合うほうを使います |
| **日次ボラティリティの表** | `stanley-druckenmiller-investment` には、日次のポートフォリオ変動の目標 0.10% から 0.40% の表があります。場所は `skills/stanley-druckenmiller-investment/scripts/allocation_engine.py` の `daily_vol_target` です。単位も目的も別で、このスキルでは使いません |
| **過去の検証** | 手法の過去検証は [Backtest Expert]({{ '/ja/skills/backtest-expert/' | relative_url }}) の役割です。このスキルにバックテストはありません |
| **損失と退出のルール** | Drawdown Circuit Breaker と [Exit Manager]({{ '/ja/skills/exit-manager/' | relative_url }}) は、このスキルと独立しています。つなぐワークフローはありません |

---

## 9. トラブルシューティング

### 「Error: INSUFFICIENT_DATA: ...」

窓には `lookback + 1` 行、トレンド判定には `N + 遅延 + 1` 行が必要です。直前の評価にも、完全な SMA の窓が要るためです。履歴を増やすか、窓を短くしてください。ツールが窓を勝手に短くすることはありません。

### 「Error: Realized volatility is exactly zero ...」

窓内のリターンがすべて同じで、価格が固着しているか、データが古い可能性が高い状態です。上限に張り付けて続行することはしません。データを確認してください。

### 「Error: --target-vol 20 is above 3: did you enter a percentage?」

小数で入力します。20% は `0.20` です。Position Sizer の `--risk-pct` はパーセント表記なので、取り違えやすい点です。

### 「Error: Dates must be ascending ...」や「Duplicate date ...」

ツールは並べ替えも重複除去もしません。ファイルを直してください。

### 「Error: ... must be finite and > 0; got ... on YYYY-MM-DD」

価格が空、`nan`、無限大、0、負のいずれかです。0 で補完はしません。指摘された行を直してください。

### 「Error: Missing calendar days in a 365-day series」

`--asset-class crypto` では暦日が連続している必要があります。欠けた日をデータで埋めてください。系列として欠落を許容できる場合に限り、`--max-gap-days` を大きくします。

### 掲示済み目標が CSV の開始日に依存するという警告が出る

`--posted-target` を渡さなかったため、ファイルから状態をリプレイしました。自分の記録の値を渡してください。

### 保有が目標から離れているのに、要リバランスにならない

`posted-target` モードでは、保有との差ではなく、掲示済み目標の更新で売買が決まります。差がバンドを超えているときは、警告が出ます。差で判断したい場合は `--band-mode holdings` を使います。

### 必須引数が足りない

`--prices-csv`、`--lookback`、`--periods-per-year`、`--target-vol`、`--cap`、`--band`、`--band-mode` に既定値はありません。スクリプトは stderr に `Error:` を出し、終了コード 1 で終わります。

---

## 10. リファレンス

### CLI 引数

この表は `single` と `portfolio` 用です。`asymmetric` には例 10 の引数を使います。

| 引数 | 必須 | 既定値 | 説明 |
|------|------|--------|------|
| `--prices-csv` | はい | -- | 価格 CSV。ポートフォリオモードでは横長 CSV。相対パスがカレントにないときは、同梱サンプルとしてだけ探します。シンボリックリンクを解決したうえで、スキルの `assets/` 内のファイルである必要があります。使った場合は `input_provenance.resolved_from` が `bundled_assets` になります |
| `--lookback` | はい | -- | ボラティリティの窓のリターン本数。2 以上 |
| `--periods-per-year` | はい | -- | 年換算の本数。252 や 365 など |
| `--target-vol` | はい | -- | 目標の年率ボラティリティ。小数で指定し、3 を超える値は拒否 |
| `--cap` | はい | -- | 比率の上限。ポートフォリオモードでは総エクスポージャーの上限。1.0 超は借入が必要 |
| `--band` | はい | -- | 売買不要バンド。比率のポイント |
| `--band-mode` | はい | -- | `posted-target` または `holdings` |
| `--date-column` | いいえ | `date` | 日付列の名前 |
| `--price-column` | いいえ | `close` | 価格列。single のみ |
| `--as-of` | いいえ | 最終行 | この ISO 日付以前の行だけを使う |
| `--asset-class` | いいえ | `equity` | `equity` か `crypto`。日付欠落の判定だけが変わる |
| `--max-gap-days` | いいえ | 株式 5、暗号資産 1 | 日付欠落の閾値。暦日 |
| `--price-adjustment` | いいえ | `unknown` | `declared-adjusted`、`declared-unadjusted`、`unknown` |
| `--account-equity` | いいえ | -- | 数量計算に使う口座の時価 |
| `--fractional` | いいえ | オフ | 端数の数量を許す |
| `--share-precision` | いいえ | `4` | `--fractional` の小数桁。0 から 8 |
| `--output-dir` | いいえ | `reports/` | 出力先 |
| `--posted-target` | いいえ | -- | 自分で記録した掲示済み目標。single |
| `--current-weight` | いいえ | -- | 現在の比率。0 以上。single。`holdings` では必須 |
| `--reference-price` | いいえ | 最終終値 | 数量計算の価格。single |
| `--trend-sma`、`--trend-multiplier` | いいえ | -- | トレンド倍率。`0 < M <= 1`。2 つ一緒に指定。single |
| `--trend-delay-sessions` | いいえ | `0` | トレンド判定を遅らせる行数。single |
| `--post-band-multiplier` | いいえ | -- | バンド後の倍率。`0 < M2 <= 1`。single |
| `--leverage-factor` | いいえ | -- | 参考表示だけの倍率。single |
| `--weights` | はい。portfolio | -- | `SYM=w,...`。ロングのみで、合計は 1 ± 1e-6 |
| `--holdings` | いいえ | -- | `SYM=w,...`。全資産の現在比率。portfolio |
| `--posted-scale` | いいえ | -- | 自分で記録した掲示済みスケール `k`。portfolio |

### 数式

- 単純リターンは `C_i / C_{i-1} - 1`。ボラティリティは `stdev(直近 L 本のリターン, ddof=1) x sqrt(P)`。
- `raw = target_vol / vol`、`capped = min(raw, cap)`。バンドの更新は `|capped - posted| > band + 1e-9` のときだけ。
- `final = posted x (weak なら M、そうでなければ 1) x M2`。`weak` は、シグナル日の終値を含む SMA 以下という意味。
- ポートフォリオは、固定ウェイトと標本共分散で `sigma_p = sqrt(w' Sigma w) x sqrt(P)`。`k = min(target_vol / sigma_p, cap)`、目標ウェイトは `w_i x k_posted`、現金は `1 - 合計`。
- 数量は `(final - current) x equity / price` をゼロ方向に丸める。

バンドの比較に `1e-9` の許容幅を入れているため、バンド幅ちょうどの動きでは更新しません。2 進浮動小数点では `1.10 - 1.00` が `0.10000000000000009` になりますが、それでも更新しません。算術の確認に使った研究用の参照実装 (`fwd_core.py::posted_step`。依頼元から別途提供されたもので、このリポジトリには含まれません) には許容幅がなく、両者はこの境界でだけ異なります。

### 出典

| 内容 | 出典 |
|------|------|
| 数式、ゴールデンケース、401 行のパリティ表 | `skills/volatility-target-sizer/references/methodology.md`、`skills/volatility-target-sizer/scripts/tests/fixtures/golden_cases.json` と `parity_expected.csv`。合成データです |
| ゼロ方向の切り捨てと `--fractional --share-precision` | `skills/position-sizer/scripts/position_sizer.py` の `floor_share_quantity` |
| 0.10% から 0.40% の日次の表は別の量 | `skills/stanley-druckenmiller-investment/scripts/allocation_engine.py` の `daily_vol_target` |

パリティテストが示すのは、数式を記述どおりに実装したことだけです。どのパラメータが適切かは示しません。

### 制限事項

- 取引コスト、スリッページ、税、借入金利は含まれません。
- 終値だけを使います。日中の情報はありません。
- `--price-column` は終値の列でなければならず、`open`、`high`、`low` は拒否します。日付の文字列はすべて ISO 日付として解釈できる必要があります。ただし、重複と順序の検査、価格の検証は `--as-of` 以前の行だけです。そのため、それより後の行の不正な価格や重複した日付は結果に影響しません。ヘッダーの列名が、前後の空白を除いて重複している場合はエラーです。
- ポートフォリオモードでは、選んだ資産の空でない価格をすべて、共通日付での結合の前に検証します。落とすのは、選んだ価格のどれかが空の行だけです。
- `--posted-target` と `--posted-scale` は `--cap` を超えられません。超えると失敗します。
- 過去のボラティリティは、将来のボラティリティを制限しません。ギャップは、次の終値になって初めて目標に反映されます。
- 日次リセットのレバレッジ商品は、原資産の固定倍率には一致しません。
- ロングのみです。先物、ショート、オプションは扱いません。
- 価格は調整済みである必要があります。ツールでは確認できません。
