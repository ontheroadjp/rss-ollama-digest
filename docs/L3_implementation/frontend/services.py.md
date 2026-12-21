# frontend/services.py

HTML 画面と JSON API で共有するビジネスロジック（記事一覧・3 モード並び替え・状態更新、スキップ済み記事一覧・フィードバック記録・オンデマンド昇格、フィード検証と CRUD、タイムゾーン・スケジュール・興味フィルタリング設定、興味プロファイル手動再生成、作業ログ取得、取得ジョブの予約・中止・進捗参照）を提供する（`frontend/services.py:1-629`）。

- `normalize_sort()`・`combined_rank()`・`_article_order_clause()` により `newest`（新着順、デフォルトおよび不正値フォールバック）、`score`（おすすめ順：採点済みスコア降順→同点・未採点は新着順）、`newest_score`（新着＋おすすめ順：`epoch_hours + (relevance_score or 0) * 0.5` の現在時刻非依存・決定的スコア降順、`published_at` 欠損時は `created_at` にフォールバック）の 3 モードを提供する（`frontend/services.py:24-26, 82-108`）。
- `articles()` は `a.is_skipped = 0` を条件に含めてスキップ済み記事を記事一覧・タグ集計から除外し、`sort` パラメータを適用して `relevance_score` と正規化済み `sort` を返却項目に含める（`frontend/services.py:389-449`）。
- `update_read_status()` は `is_read` の更新と同時に、評価状態（`1` / `2` / `3`）なら UTC の `evaluated_at` を記録し、未読（`0`）へ戻す場合は `evaluated_at` を `NULL` にクリアする（`frontend/services.py:452-467`）。
- `skipped_articles()` は `a.is_skipped = 1` の記事を read-only 接続で取得し、フィード・状態（`0` / `all` / `1` / `3`）・ページネーション付きで返す（`frontend/services.py:470-524`）。
- `update_skipped_article_state()` はスキップ済み記事のフィードバックを処理し、`evaluated_at` を UTC で記録する。`1`（興味なし）・`3`（既読）は要約を実行せず `is_read`・`evaluated_at` のみ更新して将来の興味プロファイル生成に反映する。`2`（興味あり）は DB ロック外で `safe_url()` 検証と `summarize.fetch_and_summarize_article()` を実行し、成功後にトランザクション内で `is_skipped = 0, is_read = 2, evaluated_at, summary, body, model` および `article_tags` を保存して通常記事へ昇格する（`frontend/services.py:527-608`）。
- `get_settings()` は興味フィルタリング関連キー（`interest_filter_enabled`, `interest_score_threshold`, `interest_profile`, `interest_profile_updated_at`, `interest_profile_feedback_count`）のデフォルト値を補完して返す（`frontend/services.py:134-148`）。
- `update_interest_settings()` は有効/無効と閾値（0〜100）を検証して保存し、プロファイル手動編集時は現在の評価ハッシュを同期して直後の自動更新による上書きを防ぐ。`regenerate_interest_profile()` は `interest.refresh_interest_profile(..., force=True)` を呼び出し、変更を `activity_logs` に記録する（`frontend/services.py:247-336`）。

## 変更履歴（git log より自動生成）

- 5a7d6a8 feat(#27): add monthly period cache, time-decayed weighting, and calibrated scoring
- 1824ae7 feat(#18): add skipped articles page with feedback controls and on-demand promotion (#22)
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
