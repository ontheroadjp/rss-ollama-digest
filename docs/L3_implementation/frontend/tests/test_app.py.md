# frontend/tests/test_app.py

FastAPI `TestClient` でフィード、記事検索、並び替えセレクタ・スコア表示・`sort` パラメータ保持、状態変更、スキップ済み記事ページのナビゲーション・一覧・フォーム操作（状態更新・昇格・不正 URL 除外・DB 欠損時 503）、タイムゾーン、自動取得設定、興味フィルタリング設定、履歴表示を検証する（`frontend/tests/test_app.py:1-445`）。

## 変更履歴（git log より自動生成）

- 831c9d4 feat(#18): add skipped articles page with feedback controls and on-demand promotion
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 158696b feat(#12): schedule automatic RSS retrieval (#13)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
- 833173f feat(#2): add Docker-based article browser (#3)
