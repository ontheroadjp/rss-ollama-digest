# リポジトリ構造

- `database.py`: SQLite テーブルの初期化（`init_db`）と移行なし接続（`connect_db`）。
- `activity.py`: 追記専用の作業ログ（`activity_logs`）と取得ジョブ（`retrieval_jobs`）の移行・記録。
- `jobs.py`: 取得ジョブの予約・中止要求・終了記録・再起動時の中断リカバリ。
- `progress.py`: スレッドセーフなインメモリ進捗管理（SQLite へは書き込まない）。
- `worker.py`: ファイルロック付き単一ワーカー（`RetrievalExecutor`）とジョブ実行ループ。
- `scheduler.py`: 次回自動取得時刻の計算とスケジュール到来時のジョブ予約（`check_schedule`）。
- `interest.py`: 評価履歴（`is_read`）からの Ollama 興味プロファイル生成・更新判定および要約前の記事スコアリング（0〜100）。
- `summarize.py`: フィード取得・事前スコアリング/スキップ・本文抽出・要約・タグ保存（`retrieve`）および API 経由で取得を予約する CLI。
- `frontend/`: FastAPI アプリ（`frontend/app.py`）、サービス層（`frontend/services.py`）、テンプレート、静的ファイル（`progress.js` 等）、Docker 設定（`Dockerfile`、`compose.yaml`、`.env.example`）とテスト（`frontend/tests/`）。
- `summaries.db` / `summaries.worker.lock`: 実行時の既定 DB とワーカーロックファイル。Git 管理外（`.gitignore`）。
- `docs/`: 設計・運用・実装文書。

CI 定義とモノレポ構成は確認されていません。
