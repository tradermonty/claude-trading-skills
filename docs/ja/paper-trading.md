---
layout: default
title: ペーパートレード
parent: 日本語
nav_order: 11
lang_peer: /en/paper-trading/
permalink: /ja/paper-trading/
---

# 資金を使わずに判断を練習する

損失が出たときも、決めた手順を守れたでしょうか。
架空の銘柄 **ZZPAP** を使って
[Trader Memory Core]({{ '/ja/skills/trader-memory-core/' | relative_url }})
に練習用の日誌をつけてみましょう。証券口座や API キーは不要です。
発注は行いません。売買を推奨するものではありません。

[オフライン・クイックスタート]({{ '/ja/offline-quickstart/' | relative_url }})
に従って環境を準備し、仮想環境を有効にします。リポジトリのルートで、同じ Bash または
Zsh の画面を開いたまま、以下の3つのブロックを順に実行します。準備後はオフラインで
練習できます。エラーが出たら、先へ進まずに止めてください。

## 1. 計画する

3月2日の終値が99を超えた場合に限り、翌日に100で1株の模擬取引を始めます。
上抜けに失敗したときの撤退価格は98です。終値がちょうど99ならどうしますか。

最初のブロックで新しい一時フォルダを作り、計画を登録します。以降のコマンドも
この練習用フォルダを使うので、普段の取引記録と分けて管理できます。

```bash
paper_dir=$(mktemp -d "${TMPDIR:-/tmp}/paper-trading.XXXXXXXX")
paper_memory() {
  local action="$1"
  shift
  UV_NO_SYNC=1 UV_OFFLINE=1 CLAUDE_TRADING_SKILLS_REPO="$PWD" \
    python skills/trader-memory-core/scripts/trader_memory_cli.py \
    "$action" --state-dir "${paper_dir:?}/theses" "$@"
}
cat > "${paper_dir:?}/plan.json" <<'JSON'
{
  "ticker": "ZZPAP",
  "as_of": "2026-03-02",
  "thesis_type": "pivot_breakout",
  "thesis_statement": "Paper only. Simulate one share at 100 if the close exceeds 99. Exit at 98 if the breakout fails.",
  "stop_price": 98
}
JSON
receipt=$(paper_memory ingest --source manual --input "$paper_dir/plan.json")
paper_id=${receipt##* }
printf '%s\n' "$paper_dir" "$receipt"
```

フォルダ名と `Registered 1 thesis(es)` が表示されることを確認します。
生成された ID は `paper_id` に入ります。この時点での状態は `IDEA` です。
終値がちょうど99なら見送ります。その場合は `IDEA` のままにして、模擬約定を記録しません。

## 2. 架空の取引を記録する

今回の例では3月2日の終値が100でした。3月3日に100で入り、3月4日に98で損切りしたと
仮定します。ここでは `--actual-price` に練習用の約定価格を入力します。
手数料や想定価格と約定価格のずれは考慮しません。

```bash
paper_memory store transition "$paper_id" ENTRY_READY \
  --reason "Paper close above 99" --event-date 2026-03-02
paper_memory store open-position "$paper_id" \
  --actual-price 100 --shares 1 --actual-date 2026-03-03 --event-date 2026-03-03
paper_memory store close "$paper_id" --exit-reason stop_hit \
  --actual-price 98 --actual-date 2026-03-04 --event-date 2026-03-04
```

状態は `CLOSED` になります。先を読む前に、1株分の損益を計算し、
計画を守れたかどうかを考えてみてください。

## 3. 手順を振り返る

終値の条件を満たしていましたか。決めた価格で撤退できましたか。
`--text` に学びを1つ書くか、例文のまま実行してレポートを読みます。
例文では「予定どおり損切りできた。次回も取引開始を記録する前に撤退条件を書いておく」
と記録します。

```bash
paper_memory store record-lessons "$paper_id" \
  --text "I kept the planned stop. Next time I will write the exit before recording the entry."
paper_memory review postmortem "$paper_id" --journal-dir "$paper_dir/journal"
cat "$paper_dir/journal/pm_$paper_id.md"
```

`stop_hit`、模擬取引の **2ドルの損失**、**Lessons Learned** 欄の学びを確認します。
今回は2つの条件をどちらも守れました。MAE と MFE の横線は、保有中の最大逆行幅と
最大順行幅を測るための価格履歴を渡していないことを示します。

練習を繰り返すときは手順1から始めます。一時ファイルは消えることがあるため、
学びを残したい場合はレポートを実取引の成績とは別に非公開で保管してください。
日誌の YAML ファイルは手で編集せず、CLI で管理します。

## 次の練習は VCP の判断を再現する

[セットアップ練習ツール]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }})
のステップ5では、別途用意した VCP スクリーナーの引け後レポートを使います。
その日の夜に、入る・待つ・見送るの判断を `capture` で記録します。
その後の5営業日が終わったら、結果を見ずに `replay` でもう一度判断します。
回答後に初めて、手元の価格・出来高データを使って `reveal` で答え合わせをします。
ルールを守れたかと、その後の値動きは分けて振り返りましょう。
