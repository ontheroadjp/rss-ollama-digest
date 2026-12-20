# frontend/services.py

HTML 画面と JSON API で共有するビジネスロジック（記事一覧・状態更新、フィード検証と CRUD、タイムゾーン・スケジュール・興味フィルタリング設定、興味プロファイル手動再生成、作業ログ取得、取得ジョブの予約・中止・進捗参照）を提供する（`frontend/services.py:1-438`）。

- `articles()` は `a.is_skipped = 0` を条件に含め、スキップ済み記事を通常の記事一覧およびタグ集計から除外し、`relevance_score` を返却項目に含める（`frontend/services.py:350-405`）。
- `get_settings()` は興味フィルタリング関連キー（`interest_filter_enabled`, `interest_score_threshold`, `interest_profile`, `interest_profile_updated_at`, `interest_profile_feedback_count`）のデフォルト値を補完して返す（`frontend/services.py:96-110`）。
- `update_interest_settings()` は有効/無効と閾値（0〜100）を検証して保存し、プロファイル手動編集時は現在の評価ハッシュを同期して直後の自動更新による上書きを防ぐ。`regenerate_interest_profile()` は `interest.refresh_interest_profile(..., force=True)` を呼び出し、変更を `activity_logs` に記録する（`frontend/services.py:203-286`）。
