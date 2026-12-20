# database.py

SQLite の初期化（`init_db`）と既存 DB のスキーマ移行、`activity.migrate_activity` の呼び出しを行う。移行を行わずに読み書き接続を開く `connect_db` も提供する（`database.py:7-54`）。

- `articles` テーブルに対し、`feed_url`・`feed_title`・`body`・`guid`・`is_read` に加えて、事前スコアリング用の `relevance_score INTEGER`（NULL 許容）およびスキップ状態用の `is_skipped INTEGER NOT NULL DEFAULT 0` を冪等に追加する（`database.py:14-27`）。
- 興味フィルタリング設定および興味プロファイルのメタデータは既存の `settings` key-value テーブルに保存する（`database.py:40`）。
