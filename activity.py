"""Durable facts, independent of mutable retrieval control and live progress."""
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

CATEGORIES = {'settings': '設定', 'manual': 'RSS手動取得', 'automatic': 'RSS自動取得'}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def normalize_time(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec='milliseconds')


def record(connection: sqlite3.Connection, category: str, event: str, message: str,
           *, operation_id: str | None = None, duration_ms: int | None = None,
           details: dict[str, object] | None = None, occurred_at: str | None = None,
           event_key: str | None = None) -> None:
    connection.execute('''INSERT INTO activity_logs
        (occurred_at, operation_id, category, event, message, duration_ms, details, event_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (normalize_time(occurred_at) if occurred_at else utc_now(), operation_id or uuid4().hex, category, event, message,
         duration_ms, json.dumps(details or {}, ensure_ascii=False), event_key))


def settings_changed(connection: sqlite3.Connection, message: str,
                     before: dict[str, object], after: dict[str, object]) -> None:
    if before != after:
        record(connection, 'settings', 'changed', message, details={'before': before, 'after': after})


def migrate_activity(connection: sqlite3.Connection) -> None:
    connection.execute('''CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, operation_id TEXT NOT NULL,
        category TEXT NOT NULL CHECK(category IN ('settings','manual','automatic')),
        event TEXT NOT NULL, message TEXT NOT NULL,
        duration_ms INTEGER CHECK(duration_ms >= 0), details TEXT NOT NULL,
        event_key TEXT UNIQUE)''')
    connection.execute("CREATE TRIGGER IF NOT EXISTS activity_no_update BEFORE UPDATE ON activity_logs BEGIN SELECT RAISE(ABORT, 'activity logs are append-only'); END")
    connection.execute('CREATE INDEX IF NOT EXISTS activity_time ON activity_logs(occurred_at DESC, id DESC)')
    connection.execute('''CREATE TABLE IF NOT EXISTS retrieval_jobs (
        id INTEGER PRIMARY KEY, operation_id TEXT NOT NULL UNIQUE,
        origin TEXT NOT NULL CHECK(origin IN ('manual','automatic')),
        status TEXT NOT NULL CHECK(status IN ('queued','running','stopping','completed','failed','stopped','interrupted')),
        created_at TEXT NOT NULL, options TEXT NOT NULL DEFAULT '{}')''')
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON retrieval_jobs((1)) WHERE status IN ('queued','running','stopping')")
    connection.execute('CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY)')
    if connection.execute("SELECT 1 FROM schema_migrations WHERE name='activity-v1'").fetchone():
        return
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'schedule_events' in tables:
        for ident, created, message in connection.execute('SELECT id, created_at, message FROM schedule_events'):
            record(connection, 'settings', 'legacy', message, occurred_at=created,
                   event_key=f'legacy-setting:{ident}', details={'legacy': True})
    if 'runs' in tables:
        columns = [row[1] for row in connection.execute('PRAGMA table_info(runs)')]
        for row in connection.execute('SELECT * FROM runs').fetchall():
            old = dict(zip(columns, row))
            status = old['status']
            if status in ('queued', 'running', 'stopping'):
                status = 'interrupted'
            duration = None
            if old.get('started_at') and old.get('finished_at'):
                try:
                    start = datetime.fromisoformat(normalize_time(old['started_at']))
                    end = datetime.fromisoformat(normalize_time(old['finished_at']))
                    duration = max(0, round((end-start).total_seconds()*1000))
                except ValueError:
                    duration = None
            record(connection, old.get('origin', 'manual'), status,
                   old.get('message') or '旧バージョンの取得履歴', operation_id=f"legacy-run:{old['id']}",
                   occurred_at=old.get('finished_at') or old.get('started_at') or old['created_at'],
                   duration_ms=duration, event_key=f"legacy-run:{old['id']}",
                   details={'legacy': True, 'duration_source': 'timestamps',
                            'fetched': old.get('fetched_count'), 'saved': old.get('processed_count')})
    # Old writers must be stopped before migration; progress output has no archival purpose.
    for table in ('run_logs', 'runs', 'schedule_events'):
        connection.execute(f'DROP TABLE IF EXISTS {table}')
    connection.execute("INSERT INTO schema_migrations VALUES ('activity-v1')")
