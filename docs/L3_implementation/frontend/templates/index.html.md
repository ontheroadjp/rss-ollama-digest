# frontend/templates/index.html

検索・フィード・状態・並び順（`newest` / `score` / `newest_score`）の変更を非同期に反映し、フィード変更でタグ選択を解除する。ヘッダーからスキップ済み記事（`/skipped`）および管理画面（`/admin`）へ遷移できる。件数順のタグと記事ごとのタグから絞り込み、記事の興味状態を非同期に変更する。スコアがある記事には `.score-badge` で `おすすめ度 <score>` を表示し、タグ一覧・記事タグ・ページネーション・状態変更フォームを通じて `sort` を保持する。JavaScript がない場合はフォーム送信で操作できる（`frontend/templates/index.html:1-132`）。

## 変更履歴（git log より自動生成）

- 831c9d4 feat(#18): add skipped articles page with feedback controls and on-demand promotion
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
- 833173f feat(#2): add Docker-based article browser (#3)
