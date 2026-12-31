---
layout: default
title: "Portfolio Ledger Reconciler"
grand_parent: 日本語
parent: スキルガイド
nav_order: 116
lang_peer: /en/skills/portfolio-ledger-reconciler/
permalink: /ja/skills/portfolio-ledger-reconciler/
generated: false
---

# Portfolio Ledger Reconciler
{: .no_toc }

約定記録から日々の口座残高を再計算し、現金、株数、純資産額（NAV）が最初に食い違った日を特定します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/portfolio-ledger-reconciler.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-ledger-reconciler){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

架空の口座で、当初500ドルだった純資産が596ドルに増えました。96ドルの利益が出たのでしょうか。途中で100ドルの入金があったため、実際の運用損益は手数料分の **4ドルのマイナス** です。毎日の残高を再計算すると、その日に使えた現金や配当の二重計上の有無も確認できます。

## 2. 前提条件

Python 3.9 以降の標準ライブラリだけで動きます。単一通貨の口座について、銘柄と取引などを一意に識別するID、開始時残高、約定明細、受渡日、調整前の終値、別途記録した日次の残高明細を用意します。実際の記録やレポートは手元で管理してください。調査専用で、証券会社への接続や発注は行いません。

## 3. クイックスタート

「この口座の残高を再計算して、最初にずれた日と照合した双方の値、確認すべき取引を教えて」と依頼できます。コマンドを使う場合は、リポジトリのルートから新しい出力先を指定します。

<!-- exec: offline -->
```bash
python3 skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py \
  --manifest skills/portfolio-ledger-reconciler/assets/demo.json \
  --output-dir reports/ledger-demo
```

## 4. 仕組み

1. 開始時残高から、その日に受渡日を迎えた取引を処理します。続いて株式分割・併合を反映し、配当を受け取る権利を確定します。
2. 配当や端株代金の支払い、外部との入出金、手数料を反映し、指定順に約定を処理します。買付代金は約定時に拘束します。受渡前の売却代金は次の買付には使えません。
3. 保有株と未精算の端株を調整前の終値で評価します。評価額に受渡済み現金、未受渡の売却代金、未収配当を足し、未払いの買付代金を引くと純資産額が求まります。各項目を別途記録した残高明細と照合します。

## 5. 入力例を手計算で確かめる

金額はすべて米ドルです。現金400ドルと時価100ドルの DEMO 1株から始めます。売買の受渡日は翌営業日です。

| 2025年2月 | 口座の動き | 使える現金 | 純資産額 |
|---|---|---:|---:|
| 3日 | 開始時点 | 400 | 500 |
| 4日 | 100ドルで2株買い、手数料1ドルが発生 | 199 | 499 |
| 5日 | 201ドルを支払い。1株を2株に分割し、100ドルの3株が50ドルの6株に | 199 | 499 |
| 6日 | 終値49ドル。6株分の配当6ドルを未収計上 | 199 | 499 |
| 7日 | 49ドルで4株売却。手数料控除後の195ドルは受渡待ち | 199 | 498 |
| 10日 | 売却代金195ドルを受け取り。保有は2株でも配当は権利確定時の6株分で6ドル | 400 | 498 |
| 11日 | 100ドルを入金。この日の運用損益はゼロ | 500 | 598 |
| 12日 | 4株を1株に併合。整数株はゼロになり、0.5株分の権利98ドルが残る | 500 | 598 |
| 13日 | 端株の精算金98ドルを受け取り | 598 | 598 |
| 14日 | サービス手数料2ドルを支払い | 596 | 596 |

## 6. 出力の読み方

`report.md` に照合結果、`report.json` に機械処理用の比較結果、`ledger.json` に再計算した日次台帳が入ります。金額は小数の文字列です。初日を除き、`investment_pnl` は前日からの純資産額の変化から当日の純入金額を差し引いた運用損益です。

| 結果 | 確認すること |
|---|---|
| `MATCH`（終了コード0） | 指定の条件で記録が一致しました。比較元の記録に漏れがなく、独立に作られたことも確認します。 |
| `MISMATCH`（終了コード1） | 後日の差額を調べる前に、最初のずれと関連するイベントIDを確認します。 |
| `UNVERIFIED`（終了コード1） | 記録の不足や未対応の処理を解消するまで、照合の判断を保留します。 |
| 終了コード2 | 入力形式、ファイル、出力先を確認します。 |

## 7. 差額を再現する

入力例を**コピー**し、最後の `service` イベントを削除します。日次の残高明細はそのままにして新しい出力先で再実行します。2月14日の現金と純資産額はどちらも再計算で598ドル、記録では596ドルとなります。照合用の明細は書き換えず、原資料に戻って差額の原因を調べます。

## 8. 他スキルとの連携

もう一つの例では、[Execution Feasibility Analyzer]({{ '/ja/skills/execution-feasibility-analyzer/' | relative_url }}) の架空データから出力した `fills.csv` をそのまま読み込みます。元のシミュレーションでは買付時に現金を引き落とすため、`execution.json` でも1月7日の買付代金を同日に支払います。100ドルで買った2株が終値101ドルになり、現金800ドルと株式202ドルが残ります。純資産額は1,000、1,002、1,004、1,006、1,008ドルと推移します。

<!-- exec: offline -->
```bash
python3 skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py \
  --manifest skills/portfolio-ledger-reconciler/assets/execution.json \
  --output-dir reports/ledger-execution
```

CSVはマニフェストと同じフォルダに置き、SHA-256を照合します。各行に対応するID、銘柄、処理順、受渡日をファイルの行順に指定します。同じ約定を `events` に重ねて登録すると二重計上になります。保有株だけを照合する場合は [Portfolio Manager]({{ '/ja/skills/portfolio-manager/' | relative_url }}) を使えます。

## 9. トラブルシューティング

- 分割や配当で純資産額が急変した場合は、価格が調整済みかを確認します。配当と端株にはそれぞれ支払予定日を指定し、実際の入金記録を別途ひも付けます。
- 端株の権利しか残らなくても評価用の価格が必要です。価格から入金の有無や金額を推測しないでください。
- 買付資金が足りない場合は、すでに拘束された資金と受渡日を確認します。当日分の台帳を確定する前に処理が止まることがあります。

## 10. リファレンス

`--manifest` でローカルの入力JSONを、`--output-dir` で新しい出力先を指定します。両方とも必須です。

[入力形式と手順](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-ledger-reconciler/references/contract.md) · [架空の入力例](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-ledger-reconciler/assets) · [期待値](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-ledger-reconciler/assets/expected.json)
