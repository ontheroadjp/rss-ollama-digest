# Web・API エンドポイント

HTML 画面と JSON API はどちらも `frontend/services.py` の共通サービス層を呼び出します（`frontend/app.py`）。

## HTML 画面・フォーム
- `GET /`: 設定されたタイムゾーンで記事日時を表示し、記事一覧タブ（既定：`q`、`feed`、`tag`、`status`、`sort`、`page`）およびスキップ済み記事タブ（`tab=skipped`：`feed`、`status`、`page`）を切り替えます。
- `POST /articles/{article_id}/read`: `is_read`（1、2、3）を保存します。
- `GET /skipped`: クエリパラメータを引き継いで `/?tab=skipped` へ 307 リダイレクトします。
- `POST /skipped/{article_id}/state`: スキップ済み記事のフィードバックを保存します（`1`・`3` は状態更新のみ、`2` は本文取得・要約・タグ生成して通常記事へ昇格）。処理後は `/?tab=skipped` へ 303 リダイレクトします。
- `GET /admin`: 管理画面。`tab=basic`（既定）、`tab=feeds`（フィード設定と実行・進捗表示）、`tab=logs`（作業ログ一覧・区分フィルター）を表示します。
- `GET /feeds`: `/admin` へリダイレクトします。
- `POST /admin/settings/schedule`、`POST /admin/settings/timezone`、`POST /admin/settings/interest`、`POST /admin/settings/interest/regenerate`: 自動取得スケジュール・表示タイムゾーン・興味フィルタリング設定（ON/OFF・閾値・プロファイル手動編集）の保存および興味プロファイルの手動再生成を行います。
- `POST /admin/feeds`、`POST /admin/feeds/{feed_id}/settings`、`POST /admin/feeds/{feed_id}/delete`: フィードの登録・設定更新・削除を行います。
- `POST /admin/retrievals`、`POST /admin/retrievals/{run_id}/stop`: 手動取得の予約・中止要求を行います。

## JSON API
- `GET /api/articles`、`PUT /api/articles/{article_id}/state`: 記事一覧の取得と記事状態の更新。
- `GET /api/skipped-articles`、`PUT /api/skipped-articles/{article_id}/state`: スキップ済み記事一覧の取得とフィードバック記録（`1`・`3`）・オンデマンド昇格（`2`）。
- `GET /api/feeds`、`POST /api/feeds`、`PUT /api/feeds/{feed_id}`、`DELETE /api/feeds/{feed_id}`: フィードの CRUD。
- `GET /api/settings`、`PUT /api/settings/schedule`、`PUT /api/settings/timezone`、`PUT /api/settings/interest`、`POST /api/settings/interest/profile/regenerate`: 設定の取得およびスケジュール・タイムゾーン・興味フィルタリング設定の更新、興味プロファイルの手動再生成。
- `GET /api/logs`: 共通作業ログ（`settings` / `manual` / `automatic`）の取得。
- `POST /api/retrievals`、`POST /api/retrievals/{job_id}/stop`、`GET /api/retrievals/progress`: 取得ジョブの予約・中止要求、およびワーカーのインメモリ進捗と稼働状態の取得。

認証はありません。OpenAPI 仕様は `/docs` で確認できます（`frontend/app.py`）。
