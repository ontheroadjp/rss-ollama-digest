# summarize.py

フィード記事の取得・本文抽出・Ollama 要約・タグ生成と保存を行う `retrieve()` 関数（進捗コールバック・キャンセル対応）を提供する。CLI（`main`）は稼働中の Web API へ `POST /api/retrievals` を送信して取得を予約する（`summarize.py`）。
