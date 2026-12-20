# worker.py

単一プロセス内のライフサイクル管理された取得ワーカー `RetrievalExecutor` と待機ジョブ処理 `process_next` を提供する。DB と同じディレクトリの `.worker.lock` を `fcntl.flock` で排他ロックして多重起動を防ぎ、起動時に中断リカバリを実行したうえでスケジュール確認とジョブ実行を継続する（`worker.py:1-99`）。

- `process_next` は `retrieve()` の返却結果に `skipped` 件数が含まれる場合、完了メッセージにスキップ件数を含めて `jobs.finish` へ記録する（`worker.py:37-49`）。
