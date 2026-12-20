import fcntl
import sqlite3
import threading

import pytest
import worker
from database import init_db
from jobs import enqueue, request_stop
from progress import Progress


def test_progress_has_no_database_writes(tmp_path):
    path = tmp_path / 'db'
    init_db(path).close()
    original = path.read_bytes()
    progress = Progress()
    progress.start(1)
    for count in range(50):
        progress.update(current=count, total=50, phase='要約')
        assert progress.snapshot()['current'] == count
    assert path.read_bytes() == original


def test_worker_completion_and_cancellation_race(tmp_path, monkeypatch):
    path = tmp_path / 'db'
    with init_db(path) as connection:
        job = enqueue(connection)
    def retrieve(path, options, update, cancelled):
        update(phase='要約', current=1)
        with sqlite3.connect(path) as connection:
            request_stop(connection, job)
        return {'saved': 1, 'fetched': 1, 'errors': [], 'cancelled': False}
    monkeypatch.setattr(worker, 'retrieve', retrieve)
    progress = Progress()
    assert worker.process_next(path, progress)
    assert progress.snapshot() == {}
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'stopped'
        assert connection.execute('SELECT event FROM activity_logs ORDER BY id').fetchall() == [('accepted',), ('started',), ('stop_requested',), ('stopped',)]
        assert connection.execute("SELECT duration_ms FROM activity_logs WHERE event='stopped'").fetchone()[0] >= 0


def test_worker_exception_has_terminal_log(tmp_path, monkeypatch):
    path = tmp_path / 'db'
    with init_db(path) as connection:
        enqueue(connection)
    def fail(*args):
        raise RuntimeError('failure')
    monkeypatch.setattr(worker, 'retrieve', fail)
    worker.process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'failed'
        assert connection.execute("SELECT message FROM activity_logs WHERE event='failed'").fetchone()[0] == 'failure'


def test_second_worker_cannot_acquire_lock(tmp_path):
    with (tmp_path / 'lock').open('a') as first, (tmp_path / 'lock').open('a') as second:
        fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_executor_lifecycle_and_api_request(tmp_path):
    import time
    from fastapi.testclient import TestClient
    from app import create_app
    path = tmp_path / 'db'
    application = create_app(path)
    with TestClient(application) as client:
        assert client.get('/api/retrievals/progress').json()['available']
        assert client.post('/api/retrievals', json={}).status_code == 202
        deadline = time.monotonic()+5
        while client.get('/api/retrievals/progress').json()['job']['status'] != 'completed':
            assert time.monotonic() < deadline
            time.sleep(0.05)
        with sqlite3.connect(path) as connection:
            assert connection.execute('SELECT event FROM activity_logs ORDER BY id').fetchall() == [('accepted',), ('started',), ('completed',)]
    assert not application.state.executor.available
