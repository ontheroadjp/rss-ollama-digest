# 実装仕様

## 処理

`summarize.py` の `retrieve()` は DB のフィードを走査し、URL のない記事と、URL または同一フィードの GUID が保存済みの記事を除外します。本文を抽出して 200 文字未満をスキップし、先頭 4000 文字を Ollama に送って要約し、要約から最大3件のタグを生成します。抽出本文全体と要約、タグ、GUID、出典を保存します（`summarize.py`）。処理中の進捗は `Progress` オブジェクト（インメモリ）へ通知し、停止要求は処理の区切りで `cancelled()` コールバックにより確認します。

取得の実行は FastAPI プロセス起動時に開始する `RetrievalExecutor`（`worker.py`）が一元的に担います。DB と同じディレクトリの `.worker.lock` を排他ロックして多重起動を防ぎ、起動時に実行途中だったジョブを `interrupted` として記録したうえで、スケジュール確認（`scheduler.check_schedule`）と待機ジョブ実行（`process_next`）をループします。

## インターフェース

CLI（`python summarize.py`）は稼働中の API へ `POST /api/retrievals` を送信して取得を予約します。`-n` はフィードごとの設定を上書きし、`--ignore-history` は保存済み記事を再処理します（`summarize.py`）。

Web（FastAPI + Jinja2）は閲覧画面 `/`、管理画面 `/admin`（基本設定・フィード設定・ログタブ、`/feeds` は `/admin` へリダイレクト）、および共通サービス層（`frontend/services.py`）を使う JSON API `/api/*` を提供します。進捗表示は `frontend/static/progress.js` が 3 秒ごとに `/api/retrievals/progress` を取得し、ワーカー停止時は接続不能を表示します。表示タイムゾーンの既定は `Asia/Tokyo` です。

## 未確認

RSS の可用性と本文の抽出、Ollama（`ollama-net`）および Docker 実環境での接続はコードから確定できません。実機で確認してください（`frontend/compose.yaml`、`summarize.py`）。
