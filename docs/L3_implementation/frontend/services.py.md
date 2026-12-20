# frontend/services.py

HTML 画面と JSON API で共有するビジネスロジック（記事一覧・3 モード並び替え・状態更新、フィード検証と CRUD、タイムゾーン・スケジュール・興味フィルタリング設定、興味プロファイル手動再生成、作業ログ取得、取得ジョブの予約・中止・進捗参照）を提供する（`frontend/services.py:1-472`）。

- `normalize_sort()`・`combined_rank()`・`_article_order_clause()` により `newest`（新着順、デフォルトおよび不正値フォールバック）、`score`（おすすめ順：採点済みスコア降順→同点・未採点は新着順）、`newest_score`（新着＋おすすめ順：`epoch_hours + (relevance_score or 0) * 0.5` の現在時刻非依存・決定的スコア降順、`published_at` 欠損時は `created_at` にフォールバック）の 3 モードを提供する（`frontend/services.py:23-25, 76-99`）。
- `articles()` は `a.is_skipped = 0` を条件に含めてスキップ済み記事を記事一覧・タグ集計から除外し、`sort` パラメータを適用して `relevance_score` と正規化済み `sort` を返却項目に含める（`frontend/services.py:385-443`）。
- `get_settings()` は興味フィルタリング関連キー（`interest_filter_enabled`, `interest_score_threshold`, `interest_profile`, `interest_profile_updated_at`, `interest_profile_feedback_count`）のデフォルト値を補完して返す（`frontend/services.py:124-138`）。
- `update_interest_settings()` は有効/無効と閾値（0〜100）を検証して保存し、プロファイル手動編集時は現在の評価ハッシュを同期して直後の自動更新による上書きを防ぐ。`regenerate_interest_profile()` は `interest.refresh_interest_profile(..., force=True)` を呼び出し、変更を `activity_logs` に記録する（`frontend/services.py:237-326`）。

## 変更履歴（git log より自動生成）

- 7b9a588 feat(#17): add three-mode article sorting and score display
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
