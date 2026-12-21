"""Shared SQLite initialization for the summarizer and the web interface."""

import sqlite3
import json
from pathlib import Path

def init_db(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.execute("""CREATE TABLE IF NOT EXISTS articles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL, summary TEXT NOT NULL, model TEXT NOT NULL,
        published_at TEXT, created_at TEXT NOT NULL)""")
    conn.execute("BEGIN IMMEDIATE")
    article_columns = {row[1] for row in conn.execute("PRAGMA table_info(articles)")}
    if "feed_url" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN feed_url TEXT")
    if "feed_title" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN feed_title TEXT")
    for column in ("body", "guid"):
        if column not in article_columns:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {column} TEXT")
    if "is_read" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN is_read INTEGER NOT NULL DEFAULT 0")
    if "relevance_score" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN relevance_score INTEGER")
    if "is_skipped" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN is_skipped INTEGER NOT NULL DEFAULT 0")
    if "evaluated_at" not in article_columns:
        conn.execute("ALTER TABLE articles ADD COLUMN evaluated_at TEXT")
    conn.execute("CREATE TABLE IF NOT EXISTS tags (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
    conn.execute("CREATE TABLE IF NOT EXISTS article_tags (article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE, tag_id INTEGER NOT NULL REFERENCES tags(id), PRIMARY KEY (article_id, tag_id))")
    if "tags" in article_columns:
        for article_id, raw_tags in conn.execute("SELECT id, tags FROM articles WHERE tags IS NOT NULL").fetchall():
            tags = json.loads(raw_tags)
            if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
                raise ValueError(f"Invalid tags for article {article_id}")
            for tag in tags:
                conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
                conn.execute("INSERT OR IGNORE INTO article_tags (article_id, tag_id) SELECT ?, id FROM tags WHERE name = ?", (article_id, tag))
        conn.execute("ALTER TABLE articles DROP COLUMN tags")
    conn.execute("CREATE TABLE IF NOT EXISTS feeds (id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE)")
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS interest_period_cache (
        period_month TEXT PRIMARY KEY,
        feedback_hash TEXT NOT NULL,
        summary_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(feeds)")}
    if "title" not in columns:
        conn.execute("ALTER TABLE feeds ADD COLUMN title TEXT NOT NULL DEFAULT ''")
    if "article_limit" not in columns:
        conn.execute("ALTER TABLE feeds ADD COLUMN article_limit INTEGER CHECK (article_limit IS NULL OR article_limit > 0)")
    from activity import migrate_activity
    migrate_activity(conn)
    conn.commit()
    return conn


def connect_db(path: str | Path) -> sqlite3.Connection:
    """Open an initialized database without running schema migrations."""
    return sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=rw', uri=True, timeout=30)
