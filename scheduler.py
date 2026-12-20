"""Run scheduled RSS retrieval using the shared SQLite run lock."""

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from database import connect_db
from jobs import enqueue

POLL_SECONDS = 30
DB_PATH = Path(os.environ.get("DATABASE_PATH", "/data/summaries.db"))


def next_occurrence(mode: str, interval: str, daily_time: str, zone: str, now: datetime) -> datetime:
    if mode == "interval":
        return now + timedelta(minutes=int(interval))
    local = now.astimezone(ZoneInfo(zone))
    hour, minute = map(int, daily_time.split(":"))
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    if candidate.astimezone(timezone.utc) <= now:
        candidate = (candidate + timedelta(days=1)).replace(fold=0)
    return candidate.astimezone(timezone.utc)


def check_schedule(path: Path, now: datetime) -> int | None:
    with connect_db(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        settings = dict(connection.execute("SELECT key, value FROM settings"))
        mode = settings.get("schedule_mode", "disabled")
        if mode == "disabled" or "schedule_next" not in settings or datetime.fromisoformat(settings["schedule_next"]) > now:
            return None
        try:
            run_id = enqueue(connection, 'automatic')
        except sqlite3.IntegrityError:
            return None
        next_run = next_occurrence(mode, settings.get("schedule_interval", "60"), settings.get("schedule_time", "09:00"), settings.get("timezone", "Asia/Tokyo"), now)
        connection.execute("UPDATE settings SET value = ? WHERE key = 'schedule_next'", (next_run.isoformat(),))
        return run_id
