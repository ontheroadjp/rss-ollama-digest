# 実装仕様

## 処理

`summarize.py` の `retrieve()` は DB のフィードを走査し、URL のない記事と、URL または同一フィードの GUID が保存済みの記事を除外します。興味フィルタリングが有効かつ評価済み記事数がコールドスタート下限（5件）以上の場合は、取得開始前に初回未生成または自動更新閾値（前回から評価件数 3 件以上変化、または 24 時間以上経過＋差分あり）を満たすときのみ、確定済み過去月の月次キャッシュ（`interest_period_cache`）と経過月数に応じた時間減衰重み・タグ集計を用いて Ollama で興味プロファイルを自動更新し、各エントリを本文取得前に 5 段階採点基準付きの 0〜100 でスコアリングします。閾値未満の記事は本文取得・要約を行わず `is_skipped = 1`・`relevance_score` 付きで保存して次回以降の再評価を防ぎます（`interest.py`、`summarize.py`）。閾値以上またはフィルタリング無効・コールドスタート時は本文を抽出して 200 文字未満をスキップし、AI要約がオンの場合は先頭 4000 文字を Ollama に送って要約し、要約から最大3件のタグを生成します。抽出本文全体と要約、タグ、GUID、出典、スコアを保存します（`summarize.py`）。処理中の進捗は `Progress` オブジェクト（インメモリ）へ通知し、停止要求は処理の区切りで `cancelled()` コールバックにより確認します。

取得の実行は FastAPI プロセス起動時に開始する `RetrievalExecutor`（`worker.py`）が一元的に担います。DB と同じディレクトリの `.worker.lock` を排他ロックして多重起動を防ぎ、起動時に実行途中だったジョブを `interrupted` として記録したうえで、スケジュール確認（`scheduler.check_schedule`）と待機ジョブ実行（`process_next`）をループします。

## インターフェース

管理画面の基本設定または `PUT /api/settings/summary`（例 `{"enabled":false}`）でAI要約を切り替えます。`GET /api/settings` の `summary_enabled` は文字列で既定値は `"true"` です。オフでは通常取得・スキップ済み記事の昇格ともに本文を保存し、要約・モデル名は空文字、タグは空にします。要約通知の対象から外し、一覧では「未要約」と表示します。興味判定と既存記事は維持し、再開時に遡って要約しません。

CLI（`python summarize.py`）は稼働中の API へ `POST /api/retrievals` を送信して取得を予約します。`-n` はフィードごとの設定を上書きし、`--ignore-history` は保存済み記事を再処理します（`summarize.py`）。

Web（FastAPI + Jinja2）は閲覧画面 `/`（記事一覧タブ・スキップ済み記事タブ `/?tab=skipped`、`/skipped` は `/?tab=skipped` へ 307 リダイレクト）、管理画面 `/admin`（基本設定・フィード設定・ログタブ、`/feeds` は `/admin` へリダイレクト）、および共通サービス層（`frontend/services.py`）を使う JSON API `/api/*` を提供します。閲覧画面と `/api/articles` は `sort` パラメータによる 3 モード並び替え（`newest`・`score`・`newest_score`、既定 `newest`）と、おすすめ度スコア表示（採点済みは `おすすめ度 <score>`、未採点は `おすすめ度 未採点`）に対応し、未採点記事（`relevance_score IS NULL`）も全モードで決定的に並び替えます。スキップ済み記事タブと `/api/skipped-articles` は `is_skipped = 1` の記事をスコア・元リンク付きで一覧表示し、`PUT /api/skipped-articles/{article_id}/state`（および `POST /skipped/{article_id}/state`）で `1`（興味なし）・`3`（既読）の状態保存（要約なし、興味プロファイルに反映）および `2`（興味あり）のオンデマンド本文取得（AI要約がオンの場合は要約・タグ生成も実行）による通常記事への昇格を行います。進捗表示は `frontend/static/progress.js` が 3 秒ごとに `/api/retrievals/progress` を取得し、ワーカー停止時は接続不能を表示します。表示タイムゾーンの既定は `Asia/Tokyo` です。閲覧画面と管理画面は、幅 600px 以下で小画面向けの配置に切り替わります（`frontend/static/style.css`）。

## 未確認

RSS の可用性と本文の抽出、Ollama（`ollama-net`）および Docker 実環境での接続はコードから確定できません。実機で確認してください（`frontend/compose.yaml`、`summarize.py`）。
