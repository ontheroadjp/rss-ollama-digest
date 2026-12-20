# summarize.py

フィード記事の取得・事前興味スコアリング・本文抽出・Ollama 要約・タグ生成と保存を行う `retrieve()` 関数（進捗コールバック・キャンセル対応）を提供する。CLI（`main`）は稼働中の Web API へ `POST /api/retrievals` を送信して取得を予約する（`summarize.py:1-438`）。

- **興味プロファイル自動更新**: フィルタリング有効かつコールドスタート下限（5件）以上の評価がある場合、取得開始前に `interest.needs_profile_refresh` を確認し、新規・変更評価があれば `refresh_interest_profile` で更新する（`summarize.py:209-227`）。更新失敗時は既存プロファイルへフォールバックし、エラーを記録する。
- **本文取得前のスコアリングとスキップ**: `is_already_processed` 通過後、プロファイルが有効な場合は `score_article` で RSS タイトル・概要を 0〜100 採点する。閾値未満は本文取得・要約を行わず `save_skipped_article_to_db` で `is_skipped = 1`・`relevance_score` 付きで保存し、次回以降の `is_already_processed` により再評価を防ぐ（`summarize.py:278-303`）。
- **返却値**: `saved`・`skipped`・`fetched`・`errors`・`cancelled` を返す（`summarize.py:410-416`）。
