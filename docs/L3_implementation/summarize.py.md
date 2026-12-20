# summarize.py

フィード記事の取得・事前興味スコアリング・本文抽出・Ollama 要約・タグ生成と保存を行う `retrieve()` 関数（進捗コールバック・キャンセル対応）および単一記事のオンデマンド要約を行う `fetch_and_summarize_article()` を提供する。CLI（`main`）は稼働中の Web API へ `POST /api/retrievals` を送信して取得を予約する（`summarize.py:1-461`）。

- **興味プロファイル自動更新**: フィルタリング有効かつコールドスタート下限（5件）以上の評価がある場合、取得開始前に `interest.needs_profile_refresh` を確認し、新規・変更評価があれば `refresh_interest_profile` で更新する（`summarize.py:249-266`）。更新失敗時は既存プロファイルへフォールバックし、エラーを記録する。
- **本文取得前のスコアリングとスキップ**: `is_already_processed` 通過後、プロファイルが有効な場合は `score_article` で RSS タイトル・概要を 0〜100 採点する。閾値未満は本文取得・要約を行わず `save_skipped_article_to_db` で `is_skipped = 1`・`relevance_score` 付きで保存し、次回以降の `is_already_processed` により再評価を防ぐ（`summarize.py:322-348`）。
- **単一記事オンデマンド要約（`fetch_and_summarize_article`）**: スキップ済み記事の昇格時などに向けて、URL から HTML を取得し `trafilatura` で本文（`MIN_ARTICLE_TEXT_CHARS = 200` 文字以上）を抽出して `summarize_text`・`generate_tags` を実行し、`body`・`summary`・`tags`・`model` を返す（`summarize.py:23, 202-221`）。
- **返却値**: `retrieve()` は `saved`・`skipped`・`fetched`・`errors`・`cancelled` を返す（`summarize.py:435-441`）。

## 変更履歴（git log より自動生成）

- 831c9d4 feat(#18): add skipped articles page with feedback controls and on-demand promotion
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 158696b feat(#12): schedule automatic RSS retrieval (#13)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
- 23030ea chore: add initial application
