# jobs.py

取得ジョブの予約（`enqueue`）、中止要求（`request_stop`）、終了状態の記録（`finish`）、およびワーカー再起動時の実行中ジョブの中断リカバリ（`recover`）をトランザクション内で実行する（`jobs.py`）。
