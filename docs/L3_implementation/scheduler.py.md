# scheduler.py

次回自動取得時刻の計算（`next_occurrence`）と、期限到来時に `jobs.enqueue` で自動取得ジョブを予約する `check_schedule` を提供する。ワーカーのループから呼び出され、設定変更と実行予約は SQLite のトランザクションで直列化する（`scheduler.py`）。
