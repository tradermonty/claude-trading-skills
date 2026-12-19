---
layout: default
title: 判断事例を共有する
parent: 日本語
nav_order: 12
lang_peer: /en/decision-cases/
permalink: /ja/decision-cases/
---

# 判断事例を共有する

指数にフォロースルーデーが出たものの、上昇に参加した主導株はわずかです。取れるリスクが限られ、数営業日を想定している場合、どう判断しますか。

[架空の事例（英語）](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/decision-cases/few-leaders.md)で試せます。結果を開く前に選択と理由を一つ書き、次に条件を一つ変えて同じ判断になるか考えます。このリポジトリでDiscussionsが利用できるまでは、手元で練習してください。

## 週次レビューから事例を作る

1. [週次レビュー]({{ '/ja/your-first-week/' | relative_url }})から、見送りも含めて判断を一つ選びます。週報と日誌は非公開のままにし、新しいローカルフォルダに[JSONの例](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/decision-cases/few-leaders.json)をコピーします。スクリプトは日誌や証券会社に接続しません。
2. 銘柄名、口座や注文の識別子、証券会社の情報、価格、数量、金額、個人的なメモは転記しません。銘柄は例と同じく匿名の候補とし、日付は**すべて同じ日数**だけずらして架空のものにします。元の取引を推測できる出来事も省きます。
3. 判断日の引けまでに分かっていた事実だけを使います。同日中の情報も含め、実際に知った順序を手元の記録と照合してください。検証できるのは日付と選択肢です。その情報をいつ知ったかは本人が確認します。
4. 作者が実際に選んだ行動と後日の結果は `outcome` だけに記録します。選択肢だけで表せない事例は共有を見送ります。

## 形式とコマンド

`case-v1` のJSONから英語のMarkdownを生成します。HTMLコメント内の短いJSONヘッダーに続き、当時の状況、三つの選択肢、作者が重視した条件、折りたたんだ結果が並びます。ヘッダーも折りたたみ部分も公開されます。

| 項目 | 入力できる値 |
| --- | --- |
| `version`、`decided_on` | `case-v1` と判断日。日付はすべて `YYYY-MM-DD` 形式 |
| `market`、`leadership`、`setup` | それぞれ判断日以前の `as_of` と、以下の対応する `state` を一つ指定 |
| `market.state` | `follow_through`（フォロースルー）、`correction`（調整）、`uptrend`（上昇基調） |
| `leadership.state` | `narrow`（少数の主導株）、`broad`（広範囲）、`mixed`（まちまち） |
| `setup.state` | `near_pivot`（節目の直下）、`breakout`（上抜け）、`failed_breakout`（上抜け失敗） |
| `risk_budget`、`horizon` | リスク余力は `none`、`limited`、`usual`、想定期間は `days` または `weeks` |
| `priority` | 最も重視した `market`、`leadership`、`setup`、`risk_budget` のいずれか |
| `outcome` | 判断日より後の `observed_on`、`choice` は `simulate`（模擬エントリー）、`wait`（保留）、`pass`（見送り）、`result` は `broadened`（上昇が拡大）、`faded`（失速）、`mixed`（まちまち） |

リポジトリ直下でPython 3.11を使います。出力先に同名のファイルがある場合は新しいフォルダを使ってください。事例を変えるときは最初の2行で作ったコピーを編集し、最後の2行だけを再実行します。

```bash
mkdir -p reports/decision-cases
cp examples/decision-cases/few-leaders.json reports/decision-cases/case.json
python3 scripts/decision_case.py render reports/decision-cases/case.json > reports/decision-cases/post.md
python3 scripts/decision_case.py check reports/decision-cases/case.json --post reports/decision-cases/post.md
```

生成と検証がどちらも終了コード0で完了し、[個人情報が残っていないことを目視で確認]({{ '/ja/privacy/' | relative_url }})してから、`post.md` の全文だけを共有します。余分な項目、自由記述、不正な日付、生成後の追記や変更は検証に通りません。投稿にはJSON、ログ、画面の画像、元の週報を添付しないでください。

## 投稿ルールと練習教材への提案

Discussionsが使えるようになったら、中立的なタイトルを付け、プレビューで結果が折りたたまれていることを確認します。タイトルや返信で答えを明かさず、取れるリスクや想定期間によって判断がどう変わるかを話し合います。金融助言、個別銘柄の売買推奨、利益の宣伝や保証は禁止です。

[練習教材]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }})に役立つ事例は作者の許可を得て、完全に架空の入力と投稿例に作り直し、PRで提案できます。学習目標を添え、別の人が匿名性を確認し、答えを変えても設問が変わらないテストを付けてください。採否はメンテナーが判断します。VCPの再演には別途、当時のスクリーニング結果と判断記録が必要です。投稿を直接取り込む機能はありません。
