---
layout: default
title: "Strategy Research Journal"
grand_parent: 日本語
parent: スキルガイド
nav_order: 106
lang_peer: /en/skills/strategy-research-journal/
permalink: /ja/skills/strategy-research-journal/
generated: false
---

# Strategy Research Journal
{: .no_toc }

戦略ファミリーのリサーチ記録を、オフラインの追記専用ログとして保持します。仮説の改訂、試行と実行、ホールドアウトの閲覧、選択、理由つきの却下をすべて残すため、再起動やアシスタントの交代の後でも「何を試したか、結果を見た後に何を変えたか、未使用の検証データはどれか」に答えられます。取引の承認は一切行いません。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-research-journal.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-research-journal){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

バックテストを何度か繰り返した後に本当に難しいのは、最後の結果ではなく経緯に関する問いです。何個のバリアントを測定したか、どれを捨てたか、ホールドアウトを見た後にどの目的が変わったか、検証期間はまだきれいか、といった問いです。このジャーナルは、その経緯を、ファミリー、仮説、改訂、試行、実行に安定した ID を付けた、バージョン付きの追記専用ローカルログとして保持します。

戦略名を変えても履歴はリセットされません。新しい名前は同じファミリーの別名として扱い、閲覧済みの検証期間は改訂、別名、親仮説、ピボットをたどって引き継がれます。

ジャーナルは記録と集計だけを行います。有効試行数の推定も、有意性の計算も、勝者の選択もしません。推論と処分は `trading-strategy-auditor` の役割で、取引や建玉のジャーナルは `trader-memory-core` に残します。

**このバージョン（1.0.0、最初の増分）の制約。** 現時点で使えるのは、記録、取り込み、検証、修復、照会、差分、スナップショット、そして監査スキルのチェック A6 向けの `strategy_trial_ledger` ファイルを書き出す `export-ledger` です。次の増分で追加予定なのは、`quant-method-selector` の計画との紐付けと、株式ディスカバリー台帳へのマッピングです。生の件数は統計的に独立な試行数ではありません。履歴が完全と宣言されていない場合、すべての件数は総数不明の下限値として表示されます。

## 2. 前提条件

- Python 3.9 以降。CLI は標準ライブラリのみを使用します。
- API キーもネットワークも不要です。
- ジャーナルのディレクトリはローカルディスクに置きます。ネットワークファイルシステムではファイルロックが効かない場合があります。

## 3. クイックスタート

同梱の ten-variant 例を読みます。測定した 10 個のバリアント、検証済みの再実行 1 件、理由つきの却下 9 件、ホールドアウト閲覧後の目的の変更が入っています。

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --family trend-tilt
```

自分のジャーナルを作成してスナップショットを取ります。

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py init \
  --journal state/research-journal/demo --journal-id jr-demo --title "Demo research journal"
```

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py snapshot \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --output-dir reports/
```

実際のジャーナルは git 管理外の `state/research-journal/` に置きます。終了コード 0 は成功、1 は I/O、ロック、整合性、内部エラー、2 は使い方の誤りまたは入力の拒否で、この場合は何も書き込まれません。

## 4. 動作の仕組み

1. 各レコードは、内容ハッシュ、直前行のハッシュ、行ハッシュを持つ正規化 JSON の 1 行です。書き込みでは、排他ロックを取り、ログ全体を検証し、バッチ全体を検証してから、1 行ずつ追記して fsync します。
2. クラッシュで残りうるのは検出可能な末尾だけです。途中で切れた行か、未完了の取り込みバッチです。`repair --truncate-torn-tail` でそのバイト列を退避するまで、書き込みは拒否されます。それ以外の場所の破損は `integrity_broken` で、自動修復はしません。
3. `append` は同時記録で、書き込み側の UTC 時刻が付きます。`import` は後付けの記録です。後付けの記録が事前宣言として数えられることはありません。同じイベントの再取り込みは何も起こさず、イベント ID が衝突して内容が違う場合は拒否されます。
4. 訂正は、理由つきで古いイベントを置き換える新しいイベントです。元の行はログに残ります。過去の時点を `--as-of` に指定したスナップショットは元の値を示し、日付を遡って後から書かれた記録は含まれません。
5. ビューは検証済みのログの接頭部だけから計算し、実時刻は使いません。同じ接頭部なら再起動しても同じバイト列になります。

## 5. 使用例

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --rejected --category costs
```

コストを理由に却下したバリアントを、理由と再検討の条件つきで一覧します。

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py diff \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --from r1 --to r2 --output-dir reports/
```

2 つの改訂の間で何が変わったかを示します。この例では、ホールドアウト閲覧の後に目的がリターンからドローダウンへ移り、その理由、きっかけの閲覧、影響を受けた 10 個の試行が表示されます。

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --tried-params params.json
```

「これは試したことがあるか」に、すべての別名とブランチをまたいで答えます。ファイルにはパラメータのオブジェクトを 1 つ入れます。

自分の履歴を記録するには、イベントファイル（`assets/event-template.json` を参照）を書いて `append` を実行します。過去のイベントは JSON 配列か JSONL にまとめ、`import --dry-run` で確認してから本取り込みします。

### 監査スキル向けに試行台帳を書き出す

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py export-ledger \
  --journal skills/strategy-research-journal/assets/examples/ten-variant \
  --run-id demo-run --strategy-version 1.0.0 --holdout-id ho-2022 --output-dir reports/
```

`trading-strategy-auditor` の `trial_ledger` ロール向けに、`strategy_trial_ledger_<journal_id>_<family>_<asof8>_<digest>.json` を書き出します。末尾のダイジェストにより、別の指定で書き出したファイルが、マニフェストで固定済みのファイルを置き換えることはありません。`--run-id` と `--strategy-version` は、監査マニフェストの値と同じにします。台帳にはファミリーの全試行が載ります。無効な結果や未検証の再実行など、使えるシャープレシオがない試行は、null にして警告を出します。ホールドアウトは、選ばれた試行の評価プロトコルにあるものを使います。ピボットの系譜が他のファミリーに及ぶ場合は、台帳を partial として書き出します。シャープレシオの単位は記録済みの実行から取り、推測はしません。ログの末尾が切れている場合、ルール違反がある場合、選択された実行が未検証の再実行である場合、`--strategy-version` が選択された実行の記録と違う場合、選択がない場合、選ばれた試行が複数ある場合、ホールドアウトが特定できない場合、単位や年間期間数が混在している場合は、書き出さずに拒否します。検出しない項目は、`references/ledger-export.md` の「Known limits」にまとめています。ホールドアウトへのアクセスが不明な場合は、警告を出したうえで `reused: true` として書き出します。対応表の全体は `references/ledger-export.md` にあります。

## 6. 出力の読み方

スナップショットは次の順に読みます。

- **件数。** 試行された実行、有効な採点済み試行、捨てたバリアント、完全再実行、失敗した試行、残りの宣言予算、ホールドアウトのアクセスは別々の数字です。検証済みの完全再実行は同じ試行の別の実行なので、ten-variant の例では 10 試行に対し実行が 11 件になります。採点前に失敗した試行は、試行数と失敗数だけを変えます。
- **履歴の完全性。** `complete` でない場合、各件数は `{"observed_lower_bound": n, "total": "unknown"}` の形になります。
- **ホールドアウトの保護。** ホールドアウトごとに、アクセス回数、アクセスが判明しているか、新鮮度（`fresh`、`used`、`unknown`）、重なった区間つきの `holdout_overlaps_seen_period` などの所見を示します。履歴が欠けている場合は `fresh` になりません。
- **改訂の差分。** 変更は、経済的仮説、目的、評価プロトコル、データ、探索のどれかに分類され、事前宣言のラベルが付きます。`before_results` と `after_results` はログが裏付けるものだけです。後付けの記録は `claimed_before_results`、`claimed_after_results`、`unknown` のいずれかになります。
- **却下。** 無効データ、結論不能、効果なし、コスト、リスク、冗長、運用の区分で集計します。理由が記録されていない過去の却下は別に表示します。
- **ブロッカーと次の問い。** 未解決のブロッカーと、次に答えるべき問いを 1 つ示します。

## 7. ヒントとベストプラクティス

- 件数を信頼する前に、`history_scope_declared` で履歴の範囲を宣言します。宣言がなければ、すべての件数は下限値です。
- グリッドの 1 セルごとに試行と実行を記録します。手動や AI の補助による変更、ポートフォリオ重みの探索、失敗した試行も記録します。
- 繰り返しの閲覧や、戦略の再設計のための閲覧を含め、ホールドアウトの閲覧をすべて記録します。
- 却下には区分、理由、再検討の条件を付けます。過去の取り込みでは `legacy_unrecorded` を使えますが、理由を作ってはいけません。
- 生データの行、秘密情報、個人のパスをイベントに入れません。指標は数値だけを受け付け、証拠は相対パスと SHA-256 で保持します。
- 実際のジャーナルをコミットしません。同梱の例は合成データです。

## 8. 他のスキルとの組み合わせ

- `strategy-research-pipeline` ワークフローのステップ 3 と 4 に付随して使います。ワークフローのマニフェストは変更していません。
- 実行は `backtest-expert` などのバックテスターが供給します。その結果とチケット ID を実行として記録します。
- `trading-strategy-auditor` は、`export-ledger` が書き出したファイルを `trial_ledger` として読み込みます。これがチェック A6 の入力です。
- `quant-method-selector` の計画と `trade-hypothesis-ideator` のディスカバリー台帳は次の増分です。
- 取引と建玉のジャーナルは `trader-memory-core` に残します。

## 9. トラブルシューティング

| 症状 | 原因と対処 |
|---|---|
| 終了コード 2 と `schema_invalid` | イベントに未知のキー、型の誤り、必須項目の欠落があります。`assets/event-template.json` と見比べてください。 |
| `id_conflict` | 正規化後に ID が衝突しています。`t_01` と `t-01` は同じ ID です。別の ID を選んでください。 |
| `conflicting_event_id` | 同じイベント ID で内容が違います。新しいイベント ID にするか、`supersedes` で訂正してください。 |
| `second_score_without_replay` | 試行にはすでに採点済みの実行があります。`replay_of_run_id` を指定するか、`variation_kind` を付けて新しい試行を登録してください。 |
| `unclassified_variation` | シード、データ、ルール、期間のいずれかが変わっています。`variation_kind` を設定してください。 |
| `retraction_has_dependents` | 他のイベントがそのエンティティを参照しています。先にそちらを取り消すか訂正してください。 |
| `torn_tail` | 書き込みが中断されました。`repair --truncate-torn-tail` を実行してから書き込みをやり直してください。 |
| `integrity_broken` | ログが編集または破損しています。バックアップから復元してください。 |
| `lock_timeout` | 別の書き込みがロックを保持しています。待つか、`--lock-timeout` を延ばしてください。 |

## 10. リファレンス

- `skills/strategy-research-journal/SKILL.md`
- `references/event-schema.md`、`references/counting-rules.md`、`references/holdout-protection.md`、`references/rejection-taxonomy.md`、`references/views-schema.md`
- `assets/event-template.json`
- `assets/examples/ten-variant/`
