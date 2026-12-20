"""Ephemeral thread-safe progress, shared by the executor and API."""
import threading
import time


class Progress:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, object] = {}
        self._started = time.monotonic()

    def start(self, job_id: int) -> None:
        with self._lock:
            self._started = time.monotonic()
            self._data = {'job_id': job_id, 'phase': '準備中', 'current': 0, 'total': None}

    def update(self, **values: object) -> None:
        with self._lock:
            self._data.update(values)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {**self._data, 'elapsed_seconds': round(time.monotonic()-self._started)} if self._data else {}

    def clear(self) -> None:
        with self._lock:
            self._data = {}

