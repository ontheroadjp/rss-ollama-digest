# データベース

SQLite の `articles` は記事 URL を一意にし、抽出本文、フィード内 GUID、状態、要約、モデル、日時、フィード URL とタイトルに加え、事前スコアリング用の `relevance_score INTEGER`（NULL 許容）、スキップ状態 `is_skipped INTEGER NOT NULL DEFAULT 0`、および評価日時 `evaluated_at TEXT`（NULL 許容）を保存します。`feeds` は URL、タイトル、任意の取得数を保持し、`settings` は表示タイムゾーン、自動取得設定・次回予定、および興味フィルタリング設定（`interest_filter_enabled`, `interest_score_threshold`, `interest_profile`, `interest_profile_updated_at`, `interest_profile_feedback_hash`, `interest_profile_feedback_count`）を保持します。また `interest_period_cache` テーブルで確定済み過去月（`YYYY-MM`）の評価集計とハッシュをキャッシュします（`database.py`、`interest.py`）。

`retrieval_jobs` は手動・自動取得の実行制御（`queued` / `running` / `stopping` / `completed` / `failed` / `stopped` / `interrupted` と `options`）を保持し、部分一意インデックス `one_active_job` で同時実行を1件に制限します。`activity_logs` は設定変更（`settings`）・手動取得（`manual`）・自動取得（`automatic`）の受付・開始・終了・中止要求・中断および処理時間（`duration_ms`）を記録する追記専用テーブルです（`UPDATE` をトリガーで禁止）。進捗の途中状態は DB に保存せずワーカーのメモリのみで保持します（`activity.py`、`jobs.py`、`progress.py`）。

初回初期化時（`schema_migrations` の `activity-v1` 未適用時）に旧 `runs`・`schedule_events` から `activity_logs` へ冪等に履歴を移行し、旧 `runs`・`schedule_events`・`run_logs` テーブルを廃止します（`activity.py`）。

タグは `tags` と `article_tags` に保存し、記事の状態は `is_read` の 0（未読）、1（興味なし）、2（興味あり）、3（読んだ）で保持します。公開日時は RSS の値を保持し、新しい保存日時は UTC オフセットを付けます（`database.py`、`summarize.py`）。
