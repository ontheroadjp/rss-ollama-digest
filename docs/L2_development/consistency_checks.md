# 整合性確認

`database.py`・`activity.py`・`jobs.py` のテーブル定義、`worker.py`・`scheduler.py`・`summarize.py` の実行経路、`frontend/app.py`・`frontend/services.py` のエンドポイントを README と L1・L3 に照合します。`docs/.ai/repo.profile.json` のコマンドと文書を相互に確認します。

Web、API、ジョブ制御、ワーカー、要約処理は `frontend/tests/` のテストで検証します。実際の RSS、Ollama（`ollama-net`）、Docker 接続は実環境で確認が必要です（`frontend/compose.yaml`、`summarize.py`）。CI の定義は確認されていません。
