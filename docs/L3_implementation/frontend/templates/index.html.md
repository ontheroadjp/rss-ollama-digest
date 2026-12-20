# frontend/templates/index.html

検索・フィード・状態・並び順（`newest` / `score` / `newest_score`）の変更を非同期に反映し、フィード変更でタグ選択を解除する。件数順のタグと記事ごとのタグから絞り込み、記事の興味状態を非同期に変更する。スコアがある記事には `.score-badge` で `おすすめ度 <score>` を表示し、タグ一覧・記事タグ・ページネーション・状態変更フォームを通じて `sort` を保持する。JavaScript がない場合はフォーム送信で操作できる（`frontend/templates/index.html:1-132`）。
