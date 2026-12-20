# frontend/app.py

FastAPI アプリケーションの生成とルート定義を行う。`lifespan` で `RetrievalExecutor` の起動・停止を管理し、HTML 画面（`/`、`/admin`、`/feeds` リダイレクト）と JSON API（`/api/*`）を共通の `frontend/services.py` 経由で提供する（`frontend/app.py:1-261`）。

- `GET /api/articles` は `sort` クエリパラメータ（デフォルト `newest`）を受け取って `services.articles()` へ渡し、`GET /` の 503 フォールバックコンテキストにも `sort` を含める。`POST /articles/{article_id}/read` はフォームの `sort` を正規化してリダイレクト先クエリへ引き継ぐ（`frontend/app.py:86-106, 249-256`）。
- 興味フィルタリング設定およびプロファイル再生成用に JSON API（`PUT /api/settings/interest`、`POST /api/settings/interest/profile/regenerate`）と管理画面フォームアダプタ（`POST /admin/settings/interest`、`POST /admin/settings/interest/regenerate`）を提供する（`frontend/app.py:43-46, 145-152, 199-213`）。
