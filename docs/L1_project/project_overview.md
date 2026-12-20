# プロジェクト概要

登録済み RSS フィードの記事を取得・抽出し、本文、Ollama による日本語要約と最大3件のタグを SQLite に保存します（`summarize.py`）。ユーザーの評価履歴（`is_read`）から Ollama で興味プロファイルを自動生成・更新し、要約前に記事を 0〜100 でスコアリングして閾値未満をスキップ保存するフィルタリング機能も備えています（`interest.py`、`summarize.py`）。Web 画面は FastAPI と Jinja2 で構築され、記事の検索・フィード・タグ・状態フィルターと状態の保存（`/`）、管理画面の基本設定（自動取得・タイムゾーン・興味フィルタリングとプロファイル編集/再生成）・フィード設定・作業ログ表示および実行・中止とインメモリ進捗表示（`/admin`）、さらに同じサービス層を共有する JSON API（`/api/*`）を提供します（`frontend/app.py`、`frontend/services.py`）。取得処理とスケジュール判定は FastAPI プロセス内の単一ワーカー（`RetrievalExecutor`）で実行し、CLI も API 経由で取得を予約します（`worker.py`、`scheduler.py`、`summarize.py`）。

Python、feedparser、requests、trafilatura、FastAPI、Uvicorn、Jinja2、python-multipart、tzdata を使用します。FastAPI、Uvicorn、Jinja2、python-multipart のバージョンは固定され、その他の依存は固定されていません（`frontend/requirements.txt`）。
