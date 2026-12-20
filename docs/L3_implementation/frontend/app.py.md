# frontend/app.py

FastAPI アプリケーションの生成とルート定義を行う。`lifespan` で `RetrievalExecutor` の起動・停止を管理し、HTML 画面（`/`、`/admin`、`/feeds` リダイレクト）と JSON API（`/api/*`）を共通の `frontend/services.py` 経由で提供する（`frontend/app.py:1-260`）。

- 興味フィルタリング設定およびプロファイル再生成用に JSON API（`PUT /api/settings/interest`、`POST /api/settings/interest/profile/regenerate`）と管理画面フォームアダプタ（`POST /admin/settings/interest`、`POST /admin/settings/interest/regenerate`）を提供する（`frontend/app.py:42-46, 144-152, 198-213`）。
