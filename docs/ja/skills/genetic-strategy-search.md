---
layout: default
title: "Genetic Strategy Search"
grand_parent: 日本語
parent: スキルガイド
nav_order: 120
lang_peer: /en/skills/genetic-strategy-search/
permalink: /ja/skills/genetic-strategy-search/
generated: false
---

# Genetic Strategy Search
{: .no_toc }

100通りのルールを試せるとしたら、好成績のルールを組み合わせて改良する方が、無作為に選ぶより有利でしょうか。架空の日足データで両者を比較し、首位のルールが最初にどの価格で約定したかまでたどります。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/genetic-strategy-search.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/genetic-strategy-search){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 架空のデータで試す

Python 3.9以上と、`America/New_York` を含むIANAタイムゾーンデータベースを使います。計画を作るときに [Strategy Signal Library]({{ '/ja/skills/strategy-signal-library/' | relative_url }}) が必要です。両スキルを同じ親ディレクトリに配置します。リポジトリには両方そろっているので、ルートから未使用の出力先を指定して実行できます。通信やAPIキーは不要です。

<!-- exec: offline -->
```bash
python3 skills/genetic-strategy-search/scripts/search.py plan --config skills/genetic-strategy-search/assets/example/search.json --output-dir reports/genetic
python3 skills/genetic-strategy-search/scripts/search.py run --work-dir reports/genetic
```

`plan` は入力のハッシュ値を照合し、架空の銘柄 `DEMO` で試せるルールを315通りに絞ります。各ルールは条件1〜3個と、1・2・4営業日のいずれかの保有期間を組み合わせたものです。`run` は探索を最後まで進め、上位候補を固定して別の期間で検証します。最終判定用に取っておく期間のデータは、入力ファイルから完全に除外します。

## 2. 同じ試行回数で比べる

`reports/genetic/shortlist.json` を開きます。`matched` の中で、まず `slots_per_arm` で両手法の試行回数を確認し、次に `best_median_sharpe` で最高点を比べます。サンプルの乱数シードでは**両者は同点**で、首位のルールも同じでした。遺伝的探索の方が採点できたルールは多いものの、この例の最高点ではランダム探索に対する優位性は見られません。

| 開発期間の集計 | 遺伝的探索 | ランダム探索 |
|---|---:|---:|
| 提案数 | 249 | 100 |
| 同じ手法内での重複 | 122 | 0 |
| 評価前に却下した提案 | 27 | 0 |
| 実際に試したルール数 | 100 | 100 |
| 順位付けの条件を満たしたルール数 | 35 | 23 |
| 首位のシャープレシオ（コスト控除後、2区間の中央値） | 3.3732 | 3.3732 |

遺伝的探索は最初の候補を無作為に選び、成績をもとに親となるルールを選びます。親の条件を組み合わせたり、一部を変えたりして次の候補を作ります。ランダム探索は毎回、まだ試していないルールを無作為に選びます。どちらも同じ[ルールの範囲](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/grammar.md)で探索します。

両手法が共通して試したルールは28通りです。それぞれで評価するため、延べ200回の試行から重複を除くと172通りです。各試行で開発期間の2区間を評価すると延べ400回。さらに各手法の上位2件を検証期間で評価し、合計**404回**になります。評価に失敗しても試行回数に含めます。同じ手法内での重複や却下は提案回数だけに含めます。

## 3. 最初の取引を追う

`arms.genetic.finalists[0]` のルールは、`quiet` と `recent_decline` の両方が成立することを求めます。直近2本の日次リターンから計算した年率ボラティリティが40%未満で、かつ直近2営業日のリターンがマイナスという条件です。翌営業日の寄り付きから次の寄り付きまで保有します。架空の取引日カレンダーに沿って `development_folds[0].ledger[0]` を見てみます。

| 日時 | シミュレーションの内容 |
|---|---|
| 2025年1月20日 米国東部時間16時05分 | 判断時点で両条件が成立 |
| 1月21日 寄り付き | 108で買い付け |
| 1月22日 寄り付き | 109で決済 |

手数料2ベーシスポイントとスリッページ3ベーシスポイントを合わせて、片道の費用は0.05%です。往復の費用を引くと `(109 / 108) × (0.9995 / 1.0005) − 1` で、リターンは **0.8251%** です。[約定記録と計算式](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/evaluation.md) で日ごとの評価額を確認できます。

ポジションを持っておらず、すべての条件が成立したときだけ新規に買い付けます。判定不能の件数は `unknown`、予定どおりに決済すると区間をまたぐため見送った件数は `purged` で確認できます。日足が欠けていると、その区間の評価は失敗します。

## 4. 検証結果を読む

この例では、開発期間の各区間でシャープレシオが計算でき、往復取引が2回以上必要です。首位のルールは2区間でそれぞれ2.2570と4.4894を記録し、中央値は3.3732です。同点なら、最も悪い区間の最大ドローダウンが浅い順、条件数が少ない順、ルールIDの昇順で決めます。基準を満たすルールがなければ候補リストは空になります。

検証前に両手法の候補を固定します。共通の首位ルールは検証期間でシャープレシオ3.7468でしたが、往復取引はわずか2回でした。`sharpe_deterioration` は開発期間の中央値から検証期間の値を引くので、約−0.3736です。マイナスなら成績が改善したことを示します。この短い架空例で統計的な有意性は判断できません。

検証の依頼を出した時点で、その期間を**閲覧済み**として扱います。結果を受け取る前に打ち切った場合は、研究日誌に閲覧の記録を残します。ルールを設計する途中で検証用データを見た場合も同じです。設計を変更するなら、元の順位を残し、別の未使用期間を検証に充てます。

## 5. 手元のデータで計画を立てる

[サンプル設定](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/assets/example/search.json) と同じ場所にあるシグナルの設定ファイルをコピーします。独立した探索には毎回異なる `execution_id` を付けます。中断後は元の作業ディレクトリから再開してください。ローカルで評価中に中断した区間は失敗として数えます。研究対象の戦略群、仮説、改訂版、経済的な根拠、どんな結果なら棄却するかを記録します。対象は1銘柄、カレンダーは1種類です。Signal Library の `coverage.json` からカタログ・判定結果・データの各ハッシュ値を、`signal-catalog.json` から利用する条件のルールIDを転記します。不足や不一致があれば元データを確認してから進めます。

成績を見る前に、取引コスト、乱数シード、順位の決め方、最低取引回数、探索の上限を設定します。指標計算に必要な過去データがそろった後に最初の区間を置き、各区間の間には指定した営業日数の空白を設けます。サンプルでは2営業日ずつ空けています。独自のデータを使った計画と出力は手元で保管してください。

## 6. 中断後に再開し、検証の記録を残す

同じ `run` コマンドで再開できます。1回分ずつ確認するときは、同じ `--work-dir` で `propose`、`evaluate`、`ingest` の順に実行します。結果の照合方法と復旧手順は[ファイル仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/contract.md)に従います。

- `search-plan.json`、`checkpoint.json`、各回のディレクトリをまとめて保管します。古いチェックポイントや変更された依頼が見つかったら原因を調べてから再開します。
- `proposals.jsonl` と `trials.jsonl` を照合し、重複した提案と実際の試行を区別します。`series_ref` から日別リターンをたどれます。失敗した試行と `journal-events.jsonl` も [Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }}) の該当する改訂版と一緒に保管します。乱数シードを変えて選び直す場合は新しい試行として数えます。
- 候補ごとの `handoff` に、条件を固定した [Strategy Robustness Tester]({{ '/ja/skills/strategy-robustness-tester/' | relative_url }}) 用の設定と、[Portfolio Complement Search]({{ '/ja/skills/portfolio-complement-search/' | relative_url }}) に使える日別のコスト控除後リターンCSVがあります。この期間は閲覧済みです。監査項目A6のために探索履歴をすべて残してください。試行件数だけでは、統計的に独立した試行がいくつあったかは分かりません。

この試験版が出力するのは研究候補の一覧です。監査判定は [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }}) が担当します。探索結果は発注を許可するものではありません。
