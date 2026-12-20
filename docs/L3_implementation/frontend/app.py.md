# frontend/app.py

FastAPI アプリケーションの生成とルート定義を行う。`lifespan` で `RetrievalExecutor` の起動・停止を管理し、HTML 画面（`/`、`/skipped`、`/admin`、`/feeds` リダイレクト）と JSON API（`/api/*`）を共通の `frontend/services.py` 経由で提供する（`frontend/app.py:1-295`）。

- `GET /api/articles` は `sort` クエリパラメータ（デフォルト `newest`）を受け取って `services.articles()` へ渡し、`GET /` の 503 フォールバックコンテキストにも `sort` を含める。`POST /articles/{article_id}/read` はフォームの `sort` を正規化してリダイレクト先クエリへ引き継ぐ（`frontend/app.py:90-119, 268-275`）。
- スキップ済み記事向けに HTML 画面（`GET /skipped`、DB 欠損時 503 フォールバック）、フォームアダプタ（`POST /skipped/{article_id}/state`）、JSON API（`GET /api/skipped-articles`、`PUT /api/skipped-articles/{article_id}/state`）を提供する（`frontend/app.py:53-54, 99-106, 125-131, 277-289`）。
- 興味フィルタリング設定およびプロファイル再生成用に JSON API（`PUT /api/settings/interest`、`POST /api/settings/interest/profile/regenerate`）と管理画面フォームアダプタ（`POST /admin/settings/interest`、`POST /admin/settings/interest/regenerate`）を提供する（`frontend/app.py:43-46, 164-171, 218-232`）。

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
