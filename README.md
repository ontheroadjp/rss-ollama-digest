# RSS Ollama Digest

RSS の記事本文を取得し、Ollama で日本語に要約して SQLite に保存します（`summarize.py:185-324`）。

## Features

- フィードの登録・検証・タイトル変更・削除と、フィードごとの取得数設定（`frontend/app.py:43-107`）。
- 管理画面の「基本設定」で「AI要約を有効にする」を切り替え、「AI要約設定を保存」を押します。初期値はオンです。オフでも記事本文を保存し、一覧に「未要約」と表示します。興味フィルタリングは独立して動作します。
- 登録済みフィードの記事取得と要約、本文・最大3件のタグの保存、Web からの実行・中止と進捗表示（`summarize.py:264-337`、`frontend/templates/feeds.html:45-75`）。
- 記事一覧のインクリメンタル検索、フィード・タグ・状態別の絞り込み、3 モード並び替え（新着順・おすすめ順・新着＋おすすめ順）、おすすめ度スコア表示（未採点記事は「おすすめ度 未採点」）とページ送り。記事は未読・興味なし・興味あり・読んだの状態を保存（`frontend/app.py`、`frontend/services.py`、`frontend/templates/index.html`）。
- 閲覧画面 `/` の「スキップ済み記事」タブ（`/?tab=skipped`、旧 `/skipped` はリダイレクト）でフィルタリングによりスキップされた記事をスコア・元リンク付きで確認でき、「興味なし」「既読」の評価記録（興味プロファイルへ反映）および「興味あり」によるオンデマンド本文取得（AI要約がオンの場合は要約・タグ生成も実行）と通常一覧への昇格に対応（`frontend/app.py`、`frontend/services.py`、`frontend/templates/index.html`、`summarize.py`）。
- 任意の webhook 通知（`summarize.py:175-182`）。
- 管理画面の基本設定で表示タイムゾーン、RSS の自動取得（時間間隔または毎日の定時刻）、および興味フィルタリング（有効/無効・スキップ閾値 0〜100・評価履歴に基づく興味プロファイルの閲覧/編集/手動再生成）を設定でき、最終・次回時刻とDBファイル容量を確認できます。独立した「ログ」タブで設定変更・手動取得・自動取得の記録と処理時間を確認できます。タイムゾーンの既定は日本時間です（`frontend/app.py`、`frontend/services.py`、`interest.py`）。

## Installation

Python と `frontend/requirements.txt` の依存関係、pytest と httpx（テスト用）、利用可能な Ollama と `qwen3.5:4b` が必要です（`frontend/requirements.txt`、`summarize.py:16-17`）。Docker を利用する場合は依存関係がイメージにインストールされます（`frontend/Dockerfile`）。

## Usage

Linux で事前に外部ネットワーク `ollama-net` を作成し、必要に応じて `frontend/.env.example` を `frontend/.env` にコピーして設定したうえで `docker compose -f frontend/compose.yaml up --build` を実行し、`http://localhost:8800` を開きます。フィード登録ページで URL を追加し、「すぐに実行」を押します。新規 DB にはフィードがなく、自動取得は無効です。自動取得を使う場合は基本設定で有効にします。Compose は手動・自動取得を処理するワーカーも起動します。画面の進捗はワーカーのメモリから取得し、DBには保存しません。停止は `docker compose -f frontend/compose.yaml down` です。Compose は外部ネットワーク `ollama-net` 経由で Ollama に接続します（`frontend/compose.yaml`、`frontend/.env.example`）。

CLI では `python summarize.py` で取得を予約します。稼働中のAPIへ要求を送信します（`API_URL` の既定は `http://127.0.0.1:8000`）。Docker を使わない場合は `DATABASE_PATH` を設定し、`PYTHONPATH=.:frontend uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1` を起動します。`-n 5` はフィードごとの取得数を今回の実行に限り上書きし、省略時は各フィードの設定（既定は無制限）を使います。`--ignore-history` はAI要約がオンの場合に保存済み記事も再要約します。オフでは保存済み記事を保護し、新規記事だけ取得します。

テストは pytest と依存関係を用意し、`PYTHONPATH=.:frontend python -m pytest -q frontend/tests` を実行します（`frontend/tests/`）。

Web 画面には認証がありません。接続できる人はフィードの変更と要約の実行ができます。信頼できるネットワークで使用してください（`frontend/app.py:60-127`）。

## Design Principles

- 記事 URL を一意に保存し、通常は本文のダウンロード前に URL または同一フィード内の GUID で処理済みか確認します（`database.py:8-11`、`summarize.py:39-42,284-286`）。
- モデルへの入力は本文の先頭 4000 文字に制限します。コードは CPU 処理速度とのバランスを理由に挙げています（`summarize.py:18,75-76`）。

## Configuration

フィード URL と取得数、表示タイムゾーン、自動取得の間隔または定時刻は管理画面で設定します。手動取得は次回の自動取得予定を変更しません。RSS の公開日時は元の値を保持して表示時に変換します。タイムゾーン情報のない既存日時は UTC として扱います（`frontend/app.py:25-44`）。`DATABASE_PATH` と `OLLAMA_URL`、Docker Compose のホスト公開アドレス（`BIND_IP`、既定 `127.0.0.1`）は環境変数または `frontend/.env` で設定できます（`frontend/.env.example`）。モデル名と webhook の通知先は `summarize.py` の定数で設定します。通知先が空の場合は送信しません（`summarize.py:16-22,175-182`）。

## ログとワーカーの運用

設定変更と取得の受付・開始・終了は共通の作業ログに記録します。取得の処理時間は待機時間を含まない実測値です。強制終了で計測できなかった時間は未計測、旧履歴の時刻差は推定であることを表示します。進捗表示は3秒ごとの取得で、ワーカー停止時は接続不能を表示します。処理中の外部通信はタイムアウトするまで中止が反映されない場合があります。

更新時は旧 Web・scheduler を停止してから起動してください。既存DBをバックアップし、`docker compose -f frontend/compose.yaml down --remove-orphans` の後に `docker compose -f frontend/compose.yaml up --build` を実行します。初回起動で旧履歴を一度だけ移行し、旧 runs・schedule_events・run_logs テーブルを廃止します。旧バージョンへ戻す場合は停止したうえでバックアップDBも戻してください。

FastAPIの起動時に専用の取得スレッドを開始し、終了時に停止します。進捗はメモリで共有し、Unixソケットや内部HTTP通信は使いません。取得実行の多重起動を防ぐためDBと同じディレクトリにロックファイルを置きます。Uvicornは必ず1ワーカーで起動してください。複数ホスト・ネットワークファイルシステムは対象外です。再起動時、待機中の要求は処理し、実行途中だった要求は中断として記録して自動再試行しません。診断の詳細出力は `LOG_LEVEL=DEBUG` で有効化できます。Compose の診断ログは10MB×3ファイルに制限します。

## Web画面とAPI

閲覧画面Aは `/`（記事一覧タブ・スキップ済み記事タブ `/?tab=skipped`、`/skipped` は `/?tab=skipped` へリダイレクト）、収集・管理画面Bは `/admin` です。`/feeds` は管理画面へリダイレクトします。画面はJinjaテンプレートで描画し、Reactなどは使用しません。HTMLとJSON APIは同じサービス層を利用し、API自身へのHTTP呼び出しは行いません。

JSON APIは `/api/articles`、`/api/articles/{id}/state`、`/api/skipped-articles`、`/api/skipped-articles/{id}/state`、`/api/feeds`、`/api/settings`、`/api/settings/schedule`、`/api/settings/timezone`、`/api/settings/interest`、`/api/settings/interest/profile/regenerate`、`/api/retrievals`、`/api/retrievals/{id}/stop`、`/api/retrievals/progress`、`/api/logs` に分離しています。メソッドと入力形式は `/docs` のOpenAPI画面で確認できます。API・画面とも認証はないため、信頼できるネットワーク内で使用してください。取得処理の並列化や別プロセス化は現在の構成には含めません。
