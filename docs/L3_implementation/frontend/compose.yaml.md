# frontend/compose.yaml

単一ワーカー構成の FastAPI コンテナ（`rss-news-ollama`）を定義する。ホスト公開アドレスは `frontend/.env` の `BIND_IP`（既定 `127.0.0.1`、ポート `8800`）で指定し、外部ネットワーク `ollama-net` 経由で Ollama に接続する。診断ログは `local` ドライバで 10MB×3 に制限する（`frontend/compose.yaml`、`frontend/.env.example`）。
