"""Lifecycle-managed retrieval executor, independent of HTTP request handling."""
import fcntl
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from activity import record
from database import init_db, connect_db
from jobs import finish, recover
from progress import Progress
from scheduler import check_schedule
from summarize import retrieve


def process_next(path: Path, progress: Progress, shutdown: threading.Event | None = None) -> bool:
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute("SELECT id,operation_id,origin,options FROM retrieval_jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return False
        job_id, operation, origin, options = row
        connection.execute("UPDATE retrieval_jobs SET status='running' WHERE id=?", (job_id,))
        record(connection, origin, 'started', '取得を開始しました。', operation_id=operation, event_key=f'{operation}:started')
    progress.start(job_id)
    started = time.monotonic()

    def cancelled() -> bool:
        import sqlite3
        with sqlite3.connect(path) as connection:
            return bool(shutdown and shutdown.is_set()) or connection.execute('SELECT status FROM retrieval_jobs WHERE id=?', (job_id,)).fetchone()[0] == 'stopping'

    try:
        result = retrieve(path, json.loads(options), progress.update, cancelled)
        status = 'stopped' if result['cancelled'] else 'failed' if result['errors'] else 'completed'
        skipped = result.get('skipped', 0)
        summary_message = (
            f"{result['saved']} 件の記事を要約しました。"
            if not skipped
            else f"{result['saved']} 件の記事を要約し、{skipped} 件をスキップしました。"
        )
        message = summary_message + ' '.join(result['errors'])
    except Exception as exc:
        logging.exception('Retrieval failed')
        status, message, result = 'failed', str(exc), {}
    duration = round((time.monotonic()-started)*1000)
    with connect_db(path) as connection:
        finish(connection, job_id, status, message, duration, result)
    progress.clear()
    return True


class RetrievalExecutor:
    """One explicitly managed executor for a single application process."""
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.progress = Progress()
        self.shutdown = threading.Event()
        self.thread: threading.Thread | None = None
        self.lock = None

    @property
    def available(self) -> bool:
        return self.thread is not None and self.thread.is_alive() and not self.shutdown.is_set()

    def start(self) -> None:
        self.lock = self.path.with_suffix('.worker.lock').open('a')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            init_db(self.path).close()
            with connect_db(self.path) as connection:
                recover(connection)
            self.shutdown.clear()
            self.thread = threading.Thread(target=self._run, name='rss-retrieval', daemon=True)
            self.thread.start()
        except BaseException:
            self.lock.close()
            self.lock = None
            raise

    def _run(self) -> None:
        try:
            while not self.shutdown.is_set():
                check_schedule(self.path, datetime.now(timezone.utc))
                if not process_next(self.path, self.progress, self.shutdown):
                    self.shutdown.wait(1)
        except Exception:
            logging.exception('Retrieval executor stopped unexpectedly')

    def stop(self) -> None:
        self.shutdown.set()
        if self.thread is not None:
            self.thread.join()
        if self.lock is not None:
            self.lock.close()
            self.lock = None
