# AI エージェントのミス記録

## 目的

AI エージェント（親・サブエージェント・レビュアー）が作業中に犯したミスを記録する。ある程度溜まった時点で内容を分析し、ミスが起きないように skill / command / hook を改善するための一次データとして使う。

## 運用ルール

- 配置先はリポジトリルート直下の `logs/log_ai_mistakes.md` とする（`docs/` 配下には置かない）。
- 末尾に追記するだけにする。既存エントリは編集も削除もしない。例外として、改善後に `status` だけは更新してよい。
- ファイルを増やさない。このファイル 1 つに追記し続ける。
- 観測した事実だけを書く。憶測は書かない。原因が分からない場合は `root_cause: 不明` とする。
- 個人情報、秘密情報、ユーザー固有の絶対パス・ホームディレクトリ名は書かない。
- 書き込むのは AI だけで、人間は読むだけにする。AI は `/work` の実行中に、承認済みプランの最終項目に従って自動で追記する。追記の契約の正本は `commands/work.md` の「ミス・停止ログへの自動追記（共有契約）」。
- 雛形の「（まだありません…）」行は、最初の追記時に限り削除してよい。

## 記録対象

- 記録する: AI のミス。ユーザーやレビュアー、CI、hook の指摘で発覚したものを含む。
- 記録しない: 設計どおりの承認待ち、正常な完了、ユーザーの方針変更。
- ワークフローが完了せず停止した事例は `logs/log_workflow_stops.md` に記録する。

## エントリ形式

1 エントリは 1 つの `###` 見出しとし、下のキーを固定の順序で書く。見出しは `YYYY-MM-DD-NN <一行要約>`（NN は同日内の連番）。

```text
### YYYY-MM-DD-NN <一行要約>
date:
agent:            # 親 / サブエージェント名 / レビュアー
workflow:         # work / task / task-manager / docs-sync / git-pr / review-merge など
step:             # command 仕様上の位置。例: task Phase 1 Step 2
issue_pr:         # 例: #123 / PR #124 / none
category:         # 下記の語彙から 1 つ
detected_by:      # self | user | reviewer | ci | hook
what_happened:    # 事実のみ
root_cause:       # 仕様の曖昧さ | 仕様の欠落 | 仕様に従わなかった | 文脈不足 | ツール制約 | 不明
impact:           # 手戻り規模。例: 再作業、誤 commit、報告漏れ
preventable_by:   # skill_change | hook | doc | none | unknown
improvement:      # 具体的な改善案。対象ファイルと変更内容
status:           # open | addressed(#issue) | wontfix
```

### category の語彙

- `plan_deviation`: 承認済みプランからの逸脱
- `scope_creep`: 範囲を超えた変更
- `wrong_branch_or_git_state`: 誤ったブランチや git 状態での操作
- `ownership_violation`: 委譲境界の越境（親が行うべきことを他が行った、またはその逆）
- `misreport`: 誤報告・報告漏れ
- `wrong_assumption`: 確認せずに置いた誤った前提
- `language_policy`: 言語指示（日本語対応など）の違反
- `tool_misuse`: ツールの誤用
- `other`: 上記以外

## エントリ

### 2026-12-24-01 基本設定の項目名が重複
date: 2026-12-24
agent: 親
workflow: task
step: Phase 1 Step 3
issue_pr: #30
category: wrong_assumption
detected_by: self
what_happened: 興味設定のテストが要約設定のチェック状態も検出した。
root_cause: 文脈不足
impact: フォーム項目名を変更して再検証
preventable_by: none
improvement: feeds.html の要約設定に専用の項目名を使用した。
status: addressed(#30)

### 2026-12-24-02 履歴無視取得時の既存要約保護
date: 2026-12-24
agent: 親
workflow: task
step: Phase 3
issue_pr: #30 / PR #31
category: wrong_assumption
detected_by: reviewer
what_happened: オフ時の履歴無視取得で既存要約とタグを上書きする処理が残った。
root_cause: 文脈不足
impact: 履歴判定とテストを修正
preventable_by: none
improvement: summarize.py で要約オフ時は履歴無視を無効化し、混在データで検証する。
status: addressed(#30)
