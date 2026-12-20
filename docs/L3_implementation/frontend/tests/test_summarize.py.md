# frontend/tests/test_summarize.py

一時 DB と模擬フィードで記事の保存・再要約、タグ関連の更新と状態保持、GUID、フィード設定、停止処理、興味プロファイル自動更新・事前スコアリング・スキップ保存、および `fetch_and_summarize_article` の正常系・抽出失敗系を検証する（`frontend/tests/test_summarize.py:1-381`）。

## 変更履歴（git log より自動生成）

- 831c9d4 feat(#18): add skipped articles page with feedback controls and on-demand promotion
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
