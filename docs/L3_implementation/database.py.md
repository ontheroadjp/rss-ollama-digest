# database.py

SQLite の初期化（`init_db`）と既存 DB のスキーマ移行、`activity.migrate_activity` の呼び出しを行う。移行を行わずに読み書き接続を開く `connect_db` も提供する（`database.py:7-62`）。

- `articles` テーブルに対し、`feed_url`・`feed_title`・`body`・`guid`・`is_read` に加えて、事前スコアリング用の `relevance_score INTEGER`（NULL 許容）、スキップ状態用の `is_skipped INTEGER NOT NULL DEFAULT 0`、および評価日時記録用の `evaluated_at TEXT`（NULL 許容）を冪等に追加する（`database.py:14-29`）。
- 興味フィルタリング設定および興味プロファイルのメタデータは既存の `settings` key-value テーブルに保存し、確定済み過去月のフィードバック集計キャッシュは `interest_period_cache(period_month, feedback_hash, summary_json, updated_at)` テーブルに保存する（`database.py:42-48`）。

## 変更履歴（git log より自動生成）

- 5a7d6a8 feat(#27): add monthly period cache, time-decayed weighting, and calibrated scoring
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
