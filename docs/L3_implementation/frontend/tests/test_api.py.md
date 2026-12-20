# frontend/tests/test_api.py

FastAPI `TestClient` により JSON API（フィード CRUD、設定・興味フィルタリング・プロファイル再生成、ログ、取得ジョブ、OpenAPI、記事一覧のスキップ除外および 3 モードソート・未採点記事の順序、スキップ済み記事一覧・フィードバック更新・オンデマンド昇格・エラー処理）と CLI・エグゼキュータ排他を検証する（`frontend/tests/test_api.py:1-323`）。

## 変更履歴（git log より自動生成）

- 7b9a588 feat(#17): add three-mode article sorting and score display
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
