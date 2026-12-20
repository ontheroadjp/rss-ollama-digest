"""Transactional requests and lifecycle events. No progress is stored here."""
import json
import sqlite3
from uuid import uuid4
from activity import record, utc_now


def enqueue(connection: sqlite3.Connection, origin: str = 'manual', options: dict[str, object] | None = None) -> int:
    operation = uuid4().hex
    cursor = connection.execute('INSERT INTO retrieval_jobs(operation_id,origin,status,created_at,options) VALUES (?, ?, ?, ?, ?)',
                                (operation, origin, 'queued', utc_now(), json.dumps(options or {})))
    record(connection, origin, 'accepted', '取得を受け付けました。', operation_id=operation, event_key=f'{operation}:accepted')
    return int(cursor.lastrowid)


def request_stop(connection: sqlite3.Connection, job_id: int) -> None:
    connection.execute('BEGIN IMMEDIATE')
    row = connection.execute('SELECT operation_id,origin,status FROM retrieval_jobs WHERE id=?', (job_id,)).fetchone()
    if row and row[2] in ('queued', 'running'):
        status = 'stopped' if row[2] == 'queued' else 'stopping'
        connection.execute('UPDATE retrieval_jobs SET status=? WHERE id=?', (status, job_id))
        record(connection, row[1], 'stopped' if status == 'stopped' else 'stop_requested',
               '開始前に中止しました。' if status == 'stopped' else '中止を要求しました。',
               operation_id=row[0], event_key=f'{row[0]}:terminal' if status == 'stopped' else None)


def finish(connection: sqlite3.Connection, job_id: int, status: str, message: str,
           duration_ms: int | None, details: dict[str, object] | None = None) -> None:
    connection.execute('BEGIN IMMEDIATE')
    row = connection.execute('SELECT operation_id,origin,status FROM retrieval_jobs WHERE id=?', (job_id,)).fetchone()
    if not row or row[2] not in ('running', 'stopping'):
        return
    if row[2] == 'stopping' and status == 'completed':
        status = 'stopped'
    connection.execute('UPDATE retrieval_jobs SET status=? WHERE id=?', (status, job_id))
    record(connection, row[1], status, message, operation_id=row[0], duration_ms=duration_ms,
           details=details, event_key=f'{row[0]}:terminal')


def recover(connection: sqlite3.Connection) -> None:
    # Call only while holding the worker's lifetime OS lock.
    for (job_id,) in connection.execute("SELECT id FROM retrieval_jobs WHERE status IN ('running','stopping')").fetchall():
        finish(connection, job_id, 'interrupted', 'ワーカーの終了により取得が中断されました。', None)
        connection.commit()
