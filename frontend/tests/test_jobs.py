import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from activity import record, settings_changed
from database import init_db
from jobs import enqueue, recover, request_stop


def test_concurrent_requests_have_one_owner_and_one_log(tmp_path):
    path = tmp_path / 'db'
    init_db(path).close()
    def submit(_):
        try:
            with sqlite3.connect(path) as connection:
                return enqueue(connection)
        except sqlite3.IntegrityError:
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(value is not None for value in pool.map(submit, range(4))) == 1
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM activity_logs').fetchone()[0] == 1


def test_setting_and_log_roll_back_together(tmp_path):
    path = tmp_path / 'db'
    init_db(path).close()
    with pytest.raises(RuntimeError):
        with sqlite3.connect(path) as connection:
            connection.execute("INSERT INTO settings VALUES ('timezone','UTC')")
            settings_changed(connection, '変更', {}, {'timezone': 'UTC'})
            raise RuntimeError('abort')
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM settings').fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM activity_logs').fetchone()[0] == 0


def test_recovery_preserves_pending_and_records_interruption_once(tmp_path):
    path = tmp_path / 'db'
    with init_db(path) as connection:
        job = enqueue(connection)
    with init_db(path) as connection:
        recover(connection)
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'queued'
        connection.execute("UPDATE retrieval_jobs SET status='running'")
    with init_db(path) as connection:
        recover(connection)
        recover(connection)
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'interrupted'
        assert connection.execute("SELECT duration_ms FROM activity_logs WHERE event='interrupted'").fetchall() == [(None,)]
        enqueue(connection)
    with init_db(path) as connection:
        request_stop(connection, job+1)
        assert connection.execute('SELECT status FROM retrieval_jobs WHERE id=?', (job+1,)).fetchone()[0] == 'stopped'


def test_legacy_migration_is_idempotent(tmp_path):
    path = tmp_path / 'db'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE schedule_events(id INTEGER PRIMARY KEY,created_at TEXT,message TEXT)')
        connection.execute("INSERT INTO schedule_events VALUES (1,'2026-01-01 00:00:00','設定')")
        connection.execute('CREATE TABLE runs(id INTEGER PRIMARY KEY,status TEXT,message TEXT,created_at TEXT,origin TEXT,started_at TEXT,finished_at TEXT)')
        connection.execute("INSERT INTO runs VALUES (1,'completed','取得','2026-01-01 00:00:00','manual','2026-01-01 00:00:00','2026-01-01 00:00:03')")
        connection.execute('CREATE TABLE run_logs(id INTEGER PRIMARY KEY,line TEXT)')
    for _ in range(2):
        with init_db(path) as connection:
            assert connection.execute('SELECT COUNT(*) FROM activity_logs').fetchone()[0] == 2
            assert connection.execute("SELECT duration_ms FROM activity_logs WHERE category='manual'").fetchone()[0] == 3000
            assert not connection.execute("SELECT name FROM sqlite_master WHERE name IN ('runs','run_logs','schedule_events')").fetchall()
