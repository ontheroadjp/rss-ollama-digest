# frontend/Dockerfile

Python 3.13 イメージに Web・ワーカー・要約処理の依存関係とソース（`database.py`、`activity.py`、`jobs.py`、`progress.py`、`worker.py`、`summarize.py`、`scheduler.py`、`interest.py`、`frontend/`）を配置し、Uvicorn 1 ワーカーでポート `8800` を待ち受ける（`frontend/Dockerfile:1-12`）。
