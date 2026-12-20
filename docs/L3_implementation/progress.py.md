# progress.py

ワーカーと API 間で共有するスレッドセーフなインメモリ進捗保持クラス `Progress` を提供する。経過秒数の算出を含むスナップショットを返し、SQLite へは書き込まない（`progress.py`）。
