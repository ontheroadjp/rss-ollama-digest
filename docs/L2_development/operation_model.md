# 運用モデル

`python summarize.py` は稼働中の Web API（既定 `API_URL=http://127.0.0.1:8000`）へ `POST /api/retrievals` を送信して取得を予約します。`-n` は各フィードの設定を一時的に上書きし、`--ignore-history` は既存記事を再要約します（`summarize.py`）。新規 DB のフィードは空です（`database.py`）。

Web 画面およびワーカーは、外部ネットワーク `ollama-net` と必要に応じて `frontend/.env`（`frontend/.env.example` を参照）を用意したうえで `docker compose -f frontend/compose.yaml up --build` で起動し、`docker compose -f frontend/compose.yaml down` で停止します。ホスト側の公開アドレスは `BIND_IP`（既定 `127.0.0.1`）、ポートは `8800` です（`frontend/compose.yaml`、`frontend/Dockerfile`）。FastAPI は必ず Uvicorn 1 ワーカー（`--workers 1`）で起動し、起動時に `RetrievalExecutor` スレッドを開始して手動・自動取得を一元実行します。多重起動は DB と同じディレクトリの `.worker.lock` で防止します（`worker.py`）。手動実行は自動取得の予定を変更しません。認証はありません（`frontend/app.py`）。

テストは `PYTHONPATH=.:frontend python -m pytest -q frontend/tests` です（`frontend/tests/`）。CI 定義は確認されていません。
