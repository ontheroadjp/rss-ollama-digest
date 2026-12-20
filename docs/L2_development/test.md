# テスト

- `frontend/tests/test_app.py`: 一時 SQLite DB と FastAPI `TestClient` を使い、記事一覧・検索・フィルター・タグ移行・記事状態・ページ送り・管理画面（基本設定・フィード設定・ログタブ）・進捗表示・タイムゾーン設定を確認します。
- `frontend/tests/test_api.py`: JSON API（`/api/articles`、`/api/feeds`、`/api/settings`、`/api/retrievals`、`/api/logs`）の入出力とエラー応答を確認します。
- `frontend/tests/test_jobs.py`: 旧テーブルからの冪等な移行、追記専用ログの制約、ジョブの排他制御・中止・中断リカバリを検証します。
- `frontend/tests/test_worker.py`: ワーカーのファイルロック、ジョブ実行、進捗共有、キャンセルとライフサイクルを検証します。
- `frontend/tests/test_summarize.py`: DB 移行、記事取得数、出典、日時の保存、進捗コールバックとキャンセルを検証します（外部取得と要約はテスト内で模擬）。
- `frontend/tests/test_scheduler.py`: 時間間隔・定時刻の計算と重複実行の抑止を検証します。

pytest、httpx と `frontend/requirements.txt` の依存を用意し、`PYTHONPATH=.:frontend python -m pytest -q frontend/tests` を実行します。CI とカバレッジ方針は確認されていません。
