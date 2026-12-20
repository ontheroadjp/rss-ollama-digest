# frontend/app.py

FastAPI アプリケーションの生成とルート定義を行う。`lifespan` で `RetrievalExecutor` の起動・停止を管理し、HTML 画面（`/`、`/admin`、`/feeds` リダイレクト）と JSON API（`/api/*`）を共通の `frontend/services.py` 経由で提供する（`frontend/app.py`）。
