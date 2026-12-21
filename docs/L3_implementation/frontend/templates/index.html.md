# frontend/templates/index.html

閲覧画面 `/` のテンプレート。タブナビゲーション（`.settings-tabs`）で通常の「記事一覧」タブと「スキップ済み記事」タブ（`/?tab=skipped`）を切り替え、ヘッダーから管理画面（`/admin`）へ遷移できる（`frontend/templates/index.html:1-244`）。

- **記事一覧タブ（既定）**: 検索・フィード・状態・並び順（`newest` / `score` / `newest_score`）の変更を非同期に反映し、フィード変更でタグ選択を解除する。件数順のタグと記事ごとのタグから絞り込み、記事の興味状態を非同期に変更する。採点済み記事には `.score-badge` で `おすすめ度 <score>`、未採点記事（`relevance_score is none`）には `.score-badge.score-badge-unscored` で `おすすめ度 未採点` を表示する。タグ一覧・記事タグ・ページネーション・状態変更フォームを通じて `sort` を保持し、JavaScript 無効時はフォーム送信で操作できる。
- **スキップ済み記事タブ（`tab == 'skipped'`）**: フィード・状態（未確認 `0` / すべて `all` / 興味なし `1` / 既読 `3`）の絞り込みとページネーションを提供し、各カードに公開日時・おすすめ度バッジ・安全な外部リンク（`safe_url`）・配信元・スキップ日時を表示する。`.skipped-form` は `興味なし`（`1`）・`既読`（`3`）・`興味あり（要約する）`（`2`）のボタンを持ち、JavaScript 有効時は `PUT /api/skipped-articles/{id}/state` を非同期送信して昇格中の進捗（`.promote-status`）を表示・完了後にカード除去と件数更新を行う。JavaScript 無効時は `POST /skipped/{id}/state` へフォールバックする。

## 変更履歴（git log より自動生成）

- bf8527e feat(#25): integrate skipped tab, unscored badge, and interest form layout
- 1824ae7 feat(#18): add skipped articles page with feedback controls and on-demand promotion (#22)
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
- 833173f feat(#2): add Docker-based article browser (#3)
