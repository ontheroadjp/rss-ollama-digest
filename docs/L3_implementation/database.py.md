# database.py

SQLite の初期化（`init_db`）と既存 DB のスキーマ移行、`activity.migrate_activity` の呼び出しを行う。移行を行わずに読み書き接続を開く `connect_db` も提供する（`database.py`）。
