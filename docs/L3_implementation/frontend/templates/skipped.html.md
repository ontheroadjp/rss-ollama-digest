# frontend/templates/skipped.html

興味フィルタリングでスキップされた記事（`is_skipped = 1`）を閲覧・評価・昇格するための専用ページテンプレート（`frontend/templates/skipped.html:1-135`）。

- ヘッダーから記事一覧（`/`）および管理画面（`/admin`）へ遷移でき、フィード・状態（未確認 `0` / すべて `all` / 興味なし `1` / 既読 `3`）の絞り込みとページネーションを提供する（`frontend/templates/skipped.html:11-56`）。
- 各記事カードに公開日時・おすすめ度スコアバッジ・元記事への安全な外部リンク（`safe_url`）・配信元フィード・スキップ日時（`created_at`）を表示する（`frontend/templates/skipped.html:36-41`）。
- 操作フォーム（`.skipped-form`）は `興味なし`（`1`）・`既読`（`3`）・`興味あり（要約する）`（`2`）のボタンを持ち、JavaScript 有効時は `PUT /api/skipped-articles/{id}/state` を非同期送信して昇格中の進捗メッセージ（`.promote-status`）を表示・完了後にカード除去と件数更新を行う。JavaScript 無効時は `POST /skipped/{id}/state` へフォールバックする（`frontend/templates/skipped.html:42-133`）。

## 変更履歴（git log より自動生成）

- 831c9d4 feat(#18): add skipped articles page with feedback controls and on-demand promotion
