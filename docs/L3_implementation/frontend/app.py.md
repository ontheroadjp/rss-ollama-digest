# frontend/app.py

FastAPI アプリケーションの生成とルート定義を行う。`lifespan` で `RetrievalExecutor` の起動・停止を管理し、HTML 画面（`/` の記事一覧・スキップ済みタブ、`/skipped` → `/?tab=skipped` リダイレクト、`/admin`、`/feeds` → `/admin` リダイレクト）と JSON API（`/api/*`）を共通の `frontend/services.py` 経由で提供する（`frontend/app.py:1-301`）。

- `GET /` は `tab` クエリパラメータ（既定 `articles`、`skipped` でスキップ済み記事一覧）に応じて `services.articles()` または `services.skipped_articles()` の結果で `index.html` を描画する（DB 欠損時は 503 フォールバック）。`GET /api/articles` は `sort` クエリパラメータ（デフォルト `newest`）を受け取って `services.articles()` へ渡し、`POST /articles/{article_id}/read` はフォームの `sort` を正規化してリダイレクト先クエリへ引き継ぐ（`frontend/app.py:90-125, 274-281`）。
- スキップ済み記事向けに旧 URL 互換の `GET /skipped`（`/?tab=skipped` への 307 リダイレクト、クエリ引き継ぎ）、フォームアダプタ（`POST /skipped/{article_id}/state`、処理後は `/?tab=skipped` へ 303 リダイレクト）、JSON API（`GET /api/skipped-articles`、`PUT /api/skipped-articles/{article_id}/state`）を提供する（`frontend/app.py:53-54, 108-112, 131-137, 285-296`）。
- 興味フィルタリング設定およびプロファイル再生成用に JSON API（`PUT /api/settings/interest`、`POST /api/settings/interest/profile/regenerate`）と管理画面フォームアダプタ（`POST /admin/settings/interest`、`POST /admin/settings/interest/regenerate`）を提供する（`frontend/app.py:43-46, 170-177, 224-238`）。

## 変更履歴（git log より自動生成）

- bf8527e feat(#25): integrate skipped tab, unscored badge, and interest form layout
- 1824ae7 feat(#18): add skipped articles page with feedback controls and on-demand promotion (#22)
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 158696b feat(#12): schedule automatic RSS retrieval (#13)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
