import logging
import os
import sqlite3
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import feedparser
import requests

from database import connect_db
import interest
import summarize
from activity import CATEGORIES, settings_changed
from jobs import enqueue, request_stop
import json
from scheduler import next_occurrence

PAGE_SIZE = 20
MAX_FEED_BYTES = 5 * 1024 * 1024
DEFAULT_TIMEZONE = 'Asia/Tokyo'
DEFAULT_SORT = 'newest'
SORT_MODES = ('newest', 'score', 'newest_score')
COMBINED_SORT_SCORE_HOURS = 0.5
SKIPPED_STATUS_FILTERS = ('0', 'all', '1', '3')
SKIPPED_FEEDBACK_STATUSES = (
    interest.STATUS_NOT_INTERESTED,
    interest.STATUS_INTERESTED,
    interest.STATUS_READ,
)


class ServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def page_number(values: dict[str, str]) -> int:
    try:
        return max(1, int(values.get('page', '1')))
    except ValueError:
        return 1

def parse_timestamp(value: str) -> datetime:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def display_timestamp(value: str | None, zone: ZoneInfo) -> str:
    if not value:
        return ""
    try:
        return parse_timestamp(value).astimezone(zone).strftime("%Y/%m/%d %H:%M:%S %Z")
    except (TypeError, ValueError, OverflowError, OSError):
        return value


def configured_timezone(connection: sqlite3.Connection) -> str:
    row = connection.execute("SELECT value FROM settings WHERE key = 'timezone'").fetchone()
    return row[0] if row else DEFAULT_TIMEZONE


def safe_url(value: str) -> str | None:
    parsed = urlparse(value)
    return value if parsed.scheme in ("http", "https") and parsed.netloc else None


def publication_timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return parse_timestamp(value).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def normalize_sort(value: str | None) -> str:
    if value in SORT_MODES:
        return value
    return DEFAULT_SORT


def combined_rank(relevance_score: int | None, published_at: str | None, created_at: str | None) -> float | None:
    timestamp = publication_timestamp(published_at)
    if timestamp is None:
        timestamp = publication_timestamp(created_at)
    if timestamp is None:
        return None
    score = relevance_score if relevance_score is not None else 0
    return (timestamp / 3600.0) + score * COMBINED_SORT_SCORE_HOURS


def _article_order_clause(sort: str) -> str:
    if sort == "score":
        return "(a.relevance_score IS NULL) ASC, a.relevance_score DESC, publication_timestamp(a.published_at) DESC, a.created_at DESC, a.id DESC"
    if sort == "newest_score":
        return (
            "combined_rank(a.relevance_score, a.published_at, a.created_at) DESC, "
            "(a.relevance_score IS NULL) ASC, a.relevance_score DESC, "
            "publication_timestamp(a.published_at) DESC, a.created_at DESC, a.id DESC"
        )
    return "publication_timestamp(a.published_at) DESC, a.created_at DESC, a.id DESC"


def fetch_feed_title(url: str) -> str:
    with requests.get(url, stream=True, timeout=(5, 15), headers={"User-Agent": "RSS Ollama Digest/1.0"}) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            data.extend(chunk)
            if len(data) > MAX_FEED_BYTES:
                raise ValueError("フィードのサイズが大きすぎます。")
    feed = feedparser.parse(bytes(data))
    if feed.bozo or not feed.version:
        raise ValueError("有効な RSS または Atom フィードではありません。")
    title = feed.feed.get("title", "").strip()
    if not title:
        raise ValueError("フィードにタイトルがありません。")
    return title


def list_feeds(path: Path) -> list[dict[str, object]]:
    with connect_db(path) as connection:
        rows = connection.execute('SELECT id,url,title,article_limit FROM feeds ORDER BY id').fetchall()
    return [dict(zip(('id','url','title','article_limit'), row)) for row in rows]


def get_settings(path: Path) -> dict[str, str]:
    with connect_db(path) as connection:
        values = dict(connection.execute('SELECT key,value FROM settings'))
    return {
        'timezone': DEFAULT_TIMEZONE,
        'schedule_mode': 'disabled',
        'schedule_interval': '60',
        'schedule_time': '09:00',
        'summary_enabled': 'true',
        'interest_filter_enabled': 'false',
        'interest_score_threshold': str(interest.DEFAULT_SCORE_THRESHOLD),
        'interest_profile': '',
        'interest_profile_updated_at': '',
        'interest_profile_feedback_count': '0',
        **values,
    }


def list_logs(path: Path, category: str = '', page: int = 1) -> dict[str, object]:
    if category and category not in CATEGORIES:
        raise ServiceError('有効な区分を指定してください。')
    page = max(1, page)
    with connect_db(path) as connection:
        rows = connection.execute("""SELECT id,occurred_at,operation_id,category,event,message,duration_ms,details
            FROM activity_logs WHERE (?='' OR category=?) ORDER BY occurred_at DESC,id DESC LIMIT ? OFFSET ?""",
            (category, category, PAGE_SIZE+1, (page-1)*PAGE_SIZE)).fetchall()
    items = [dict(zip(('id','occurred_at','operation_id','category','event','message','duration_ms','details'), row)) for row in rows[:PAGE_SIZE]]
    for item in items:
        item['details'] = json.loads(item['details'])
    return {'items': items, 'page': page, 'has_next': len(rows)>PAGE_SIZE}


def management(path: Path, params: dict[str, str]) -> dict[str, object]:
    settings = get_settings(path)
    zone = ZoneInfo(settings['timezone'])
    tab = params.get('tab', 'basic')
    if tab not in ('basic', 'feeds', 'logs'):
        tab = 'basic'
    category = params.get('category', '')
    category = category if category in CATEGORIES else ''
    logs = list_logs(path, category, page_number(params)) if tab == 'logs' else {'items': [], 'page': 1, 'has_next': False}
    history = [{**item, 'time': display_timestamp(item['occurred_at'], zone), 'category': CATEGORIES[item['category']],
                'duration': item['duration_ms'], 'operation': item['operation_id']} for item in logs['items']]
    with connect_db(path) as connection:
        last_run = connection.execute("SELECT MAX(occurred_at) FROM activity_logs WHERE event='completed' AND category IN ('manual','automatic')").fetchone()[0]
        interest_feedback_count = connection.execute(
            "SELECT COUNT(*) FROM articles WHERE is_read IN (?, ?, ?)",
            (interest.STATUS_NOT_INTERESTED, interest.STATUS_INTERESTED, interest.STATUS_READ),
        ).fetchone()[0]
    job = latest_job(path)
    run = (job['id'], job['status'], '', job['origin']) if job else None
    return dict(feeds=[tuple(feed.values()) for feed in list_feeds(path)], run=run, error=params.get('error'), tab=tab,
        selected_timezone=settings['timezone'], timezones=sorted(available_timezones()), database_mb=path.stat().st_size/1_000_000,
        settings=settings, last_updated=display_timestamp(last_run, zone),
        next_update=display_timestamp(settings.get('schedule_next'), zone) if settings['schedule_mode'] != 'disabled' else None,
        interest_feedback_count=int(interest_feedback_count),
        interest_min_feedback=interest.MIN_FEEDBACK_FOR_FILTERING,
        interest_profile_updated_at=display_timestamp(settings.get('interest_profile_updated_at'), zone),
        history=history, categories=CATEGORIES, category=category, page=logs['page'], has_next=logs['has_next'])


def update_schedule(path: Path, form: dict[str, str]) -> None:
    mode = form.get("mode", "")
    interval = form.get("interval", "").strip()
    daily_time = form.get("daily_time", "").strip()
    if mode not in ("disabled", "interval", "daily") or (mode == "interval" and (not interval.isascii() or not interval.isdecimal() or len(interval) > 5 or not 1 <= int(interval) <= 10080)):
        raise ServiceError("取得間隔は 1〜10080 分で指定してください。")
    try:
        if mode == "daily":
            datetime.strptime(daily_time, "%H:%M")
            if len(daily_time) != 5:
                raise ValueError("Invalid time")
    except ValueError:
        raise ServiceError("有効な定時刻を指定してください。")
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        zone = configured_timezone(connection)
        old = dict(connection.execute('SELECT key,value FROM settings'))
        before = {'schedule_mode': old.get('schedule_mode', 'disabled'), 'schedule_interval': old.get('schedule_interval', '60'), 'schedule_time': old.get('schedule_time', '09:00')}
        values = {"schedule_mode": mode, "schedule_interval": interval if mode == "interval" else "60", "schedule_time": daily_time if mode == "daily" else "09:00"}
        if before == values:
            return
        after = dict(values)
        if mode != "disabled":
            values["schedule_next"] = next_occurrence(mode, values["schedule_interval"], values["schedule_time"], zone, datetime.now(timezone.utc)).isoformat()
        connection.executemany("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", values.items())
        if mode == "disabled":
            message = "自動取得が無効に設定されました。"
        elif mode == "interval":
            message = f"自動取得が {interval} 分間隔に設定されました。"
        else:
            message = f"自動取得が毎日 {daily_time}（{zone}）に設定されました。"
        settings_changed(connection, message, before, after)
    return


def update_summary(path: Path, enabled: bool) -> None:
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        before = {'summary_enabled': str(summarize.summary_enabled(connection)).lower()}
        value = str(enabled).lower()
        settings_changed(connection, 'AI要約設定を変更しました。', before, {'summary_enabled': value})
        connection.execute("INSERT INTO settings (key, value) VALUES ('summary_enabled', ?) "
                           "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (value,))


def update_timezone(path: Path, form: dict[str, str]) -> None:
    selected_timezone = form.get("timezone", "")
    try:
        ZoneInfo(selected_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ServiceError("有効なタイムゾーンを選択してください。")
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        before = {'timezone': configured_timezone(connection)}
        settings_changed(connection, f'タイムゾーンを {selected_timezone} に変更しました。', before, {'timezone': selected_timezone})
        connection.execute("INSERT INTO settings (key, value) VALUES ('timezone', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (selected_timezone,))
        settings = dict(connection.execute("SELECT key, value FROM settings"))
        if settings.get("schedule_mode") == "daily":
            next_run = next_occurrence("daily", "60", settings.get("schedule_time", "09:00"), selected_timezone, datetime.now(timezone.utc))
            connection.execute("UPDATE settings SET value = ? WHERE key = 'schedule_next'", (next_run.isoformat(),))
    return


def update_interest_settings(path: Path, form: dict[str, object]) -> None:
    raw_enabled = form.get("enabled", "false")
    if isinstance(raw_enabled, bool):
        enabled = raw_enabled
    elif isinstance(raw_enabled, str) and raw_enabled.strip().lower() in ("true", "false"):
        enabled = raw_enabled.strip().lower() == "true"
    else:
        raise ServiceError("フィルタリングの有効・無効を正しく指定してください。")

    raw_threshold = form.get("threshold", str(interest.DEFAULT_SCORE_THRESHOLD))
    if isinstance(raw_threshold, bool):
        raise ServiceError("スキップ閾値は 0〜100 の整数で指定してください。")
    if isinstance(raw_threshold, int):
        threshold = raw_threshold
    else:
        text = str(raw_threshold).strip()
        if not text.isascii() or not text.isdecimal():
            raise ServiceError("スキップ閾値は 0〜100 の整数で指定してください。")
        threshold = int(text)
    if not interest.SCORE_MIN <= threshold <= interest.SCORE_MAX:
        raise ServiceError("スキップ閾値は 0〜100 の整数で指定してください。")

    has_profile = "profile" in form and form["profile"] is not None
    profile_text = str(form["profile"]).strip() if has_profile else None

    with connect_db(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        old = dict(connection.execute("SELECT key, value FROM settings"))
        before: dict[str, str] = {
            interest.SETTING_FILTER_ENABLED: old.get(interest.SETTING_FILTER_ENABLED, "false"),
            interest.SETTING_SCORE_THRESHOLD: old.get(
                interest.SETTING_SCORE_THRESHOLD, str(interest.DEFAULT_SCORE_THRESHOLD)
            ),
        }
        after: dict[str, str] = {
            interest.SETTING_FILTER_ENABLED: "true" if enabled else "false",
            interest.SETTING_SCORE_THRESHOLD: str(threshold),
        }
        if has_profile and profile_text is not None:
            before[interest.SETTING_PROFILE] = old.get(interest.SETTING_PROFILE, "")
            after[interest.SETTING_PROFILE] = profile_text

        if before == after:
            return

        updates: dict[str, str] = {
            interest.SETTING_FILTER_ENABLED: after[interest.SETTING_FILTER_ENABLED],
            interest.SETTING_SCORE_THRESHOLD: after[interest.SETTING_SCORE_THRESHOLD],
        }
        connection.executemany(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            updates.items(),
        )
        if has_profile and profile_text is not None and profile_text != old.get(interest.SETTING_PROFILE, ""):
            snapshot = interest.collect_feedback(connection)
            interest.save_interest_profile(
                connection,
                profile_text,
                snapshot.feedback_hash,
                snapshot.total_count,
                commit=False,
            )
        settings_changed(connection, "興味フィルタリング設定を変更しました。", before, after)


def regenerate_interest_profile(path: Path) -> dict[str, object]:
    with connect_db(path) as connection:
        old_profile = dict(connection.execute("SELECT key, value FROM settings")).get(interest.SETTING_PROFILE, "")
        try:
            result = interest.refresh_interest_profile(connection, force=True)
        except ValueError as exc:
            raise ServiceError(str(exc), 400) from exc
        except requests.RequestException as exc:
            logging.warning("Failed to regenerate interest profile: %s", exc)
            raise ServiceError("興味プロファイルの生成に失敗しました。Ollama の接続を確認してください。", 502) from exc
        if result is None:
            raise ServiceError("評価済みの記事がないため、興味プロファイルを生成できません。", 400)
        settings_changed(
            connection,
            "興味プロファイルを再生成しました。",
            {interest.SETTING_PROFILE: old_profile},
            {interest.SETTING_PROFILE: str(result["profile"])},
        )
        connection.commit()
    return {
        "ok": True,
        "profile": result["profile"],
        "updated_at": result["updated_at"],
        "feedback_count": result["feedback_count"],
    }


def add_feed(path: Path, form: dict[str, str]) -> None:
    url = form.get("url", "").strip()
    if not safe_url(url):
        raise ServiceError("HTTP または HTTPS の URL を入力してください。")
    with connect_db(path) as connection:
        if connection.execute("SELECT 1 FROM feeds WHERE url = ?", (url,)).fetchone():
            raise ServiceError("この URL は登録済みです。")
    try:
        title = fetch_feed_title(url)
    except (requests.RequestException, ValueError) as exc:
        logging.warning("Failed to retrieve RSS feed %s: %s", url, exc)
        raise ServiceError("フィードを取得または解析できません。URL とフィードを確認してください。")
    try:
        with connect_db(path) as connection:
            connection.execute("INSERT INTO feeds (url, title) VALUES (?, ?)", (url, title))
            settings_changed(connection, "フィードを登録しました。", {}, {"url": url, "title": title})
    except sqlite3.IntegrityError:
        raise ServiceError("この URL は登録済みです。")
    return


def delete_feed(path: Path, feed_id: int) -> None:
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('SELECT url,title,article_limit FROM feeds WHERE id=?', (feed_id,)).fetchone()
        if not row:
            raise ServiceError('フィードがありません。', 404)
        if row:
            settings_changed(connection, 'フィードを削除しました。', dict(zip(('url','title','article_limit'), row)), {})
            connection.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))
    return


def update_feed(path: Path, feed_id: int, form: dict[str, str]) -> None:
    title = form.get("title", "").strip()
    raw_limit = form.get("article_limit", "").strip()
    if raw_limit and (not raw_limit.isascii() or not raw_limit.isdecimal() or not 1 <= int(raw_limit) <= 2147483647):
        raise ServiceError("取得数には 1 以上の整数を入力してください。")
    limit = int(raw_limit) if raw_limit else None
    with connect_db(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('SELECT url,title,article_limit FROM feeds WHERE id=?', (feed_id,)).fetchone()
        if not row:
            raise ServiceError('フィードがありません。', 404)
        if row:
            settings_changed(connection, 'フィード設定を変更しました。', dict(zip(('url','title','article_limit'), row)), {'url': row[0], 'title': title, 'article_limit': limit})
            connection.execute("UPDATE feeds SET title = ?, article_limit = ? WHERE id = ?", (title, limit, feed_id))
    return


def articles(path: Path, params: dict[str, str]) -> dict[str, object]:
    query = params.get("q", "").strip()
    feed_id = params.get("feed", "").strip()
    tag_id = params.get("tag", "").strip()
    status = params.get("status", "0")
    if status not in ("all", "0", "1", "2", "3"):
        status = "0"
    sort = normalize_sort(params.get("sort"))
    page = page_number(params)
    pattern = f"%{query.replace('!', '!!').replace('%', '!%').replace('_', '!_')}%"
    try:
        if not path.exists():
            raise sqlite3.OperationalError("Database does not exist")
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            connection.row_factory = sqlite3.Row
            connection.create_function("publication_timestamp", 1, publication_timestamp, deterministic=True)
            connection.create_function("combined_rank", 3, combined_rank, deterministic=True)
            zone = ZoneInfo(configured_timezone(connection))
            available_feeds = connection.execute("SELECT id, url, title FROM feeds ORDER BY id").fetchall()
            condition = "a.is_skipped = 0 AND (a.title LIKE ? ESCAPE '!' OR a.summary LIKE ? ESCAPE '!')"
            params: list[str | int] = [pattern, pattern]
            if feed_id:
                condition += " AND a.feed_url = (SELECT url FROM feeds WHERE CAST(id AS TEXT) = ?)"
                params.append(feed_id)
            if status != "all":
                condition += " AND a.is_read = ?"
                params.append(int(status))
            tags = connection.execute(
                f"""SELECT t.id, t.name, COUNT(*) AS count FROM tags t
                    JOIN article_tags at ON at.tag_id = t.id JOIN articles a ON a.id = at.article_id
                    WHERE {condition} GROUP BY t.id ORDER BY count DESC, t.name COLLATE NOCASE, t.id""", params
            ).fetchall()
            if tag_id:
                condition += " AND EXISTS (SELECT 1 FROM article_tags at WHERE at.article_id = a.id AND CAST(at.tag_id AS TEXT) = ?)"
                params.append(tag_id)
            total = connection.execute(
                f"SELECT COUNT(*) FROM articles a WHERE {condition}", params
            ).fetchone()[0]
            order_clause = _article_order_clause(sort)
            rows = connection.execute(
                f"""SELECT a.id, a.is_read, a.title, a.url, a.summary, a.model, a.published_at, a.created_at,
                           a.relevance_score,
                           COALESCE(NULLIF(f.title, ''), a.feed_title, a.feed_url) AS source_title
                    FROM articles a LEFT JOIN feeds f ON f.url = a.feed_url
                    WHERE {condition}
                    ORDER BY {order_clause}
                    LIMIT ? OFFSET ?""",
                [*params, PAGE_SIZE, (page - 1) * PAGE_SIZE],
            ).fetchall()
            article_tags = {}
            for row in rows:
                article_tags[row['id']] = connection.execute(
                    "SELECT t.id, t.name FROM tags t JOIN article_tags at ON at.tag_id = t.id WHERE at.article_id = ? ORDER BY t.name", (row['id'],)
                ).fetchall()
    except sqlite3.Error:
        logging.exception("Could not read article database")
        raise ServiceError('データベースを読み込めません。', 503)

    articles = [{**dict(row), "tags": [dict(tag) for tag in article_tags[row["id"]]], "safe_url": safe_url(row["url"]), "published_at": display_timestamp(row["published_at"], zone), "created_at": display_timestamp(row["created_at"], zone)} for row in rows]
    return dict(error=False, query=query, feed_id=feed_id, tag_id=tag_id, status=status, sort=sort, tags=[dict(tag) for tag in tags], feeds=[dict(feed) for feed in available_feeds], articles=articles, page=page, total=total, page_size=PAGE_SIZE)


def update_read_status(path: Path, article_id: int, status: int) -> None:
    if status not in (0, 1, 2, 3):
        raise ServiceError('有効な記事状態を指定してください。')
    evaluated_at = (
        datetime.now(timezone.utc).isoformat(timespec='seconds')
        if status in SKIPPED_FEEDBACK_STATUSES
        else None
    )
    with connect_db(path) as connection:
        cursor = connection.execute(
            'UPDATE articles SET is_read = ?, evaluated_at = ? WHERE id = ?',
            (status, evaluated_at, article_id),
        )
        if cursor.rowcount != 1:
            raise ServiceError('記事がありません。', 404)


def skipped_articles(path: Path, params: dict[str, str]) -> dict[str, object]:
    feed_id = params.get("feed", "").strip()
    status = params.get("status", "0")
    if status not in SKIPPED_STATUS_FILTERS:
        status = "0"
    page = page_number(params)
    try:
        if not path.exists():
            raise sqlite3.OperationalError("Database does not exist")
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            connection.row_factory = sqlite3.Row
            connection.create_function("publication_timestamp", 1, publication_timestamp, deterministic=True)
            zone = ZoneInfo(configured_timezone(connection))
            available_feeds = connection.execute("SELECT id, url, title FROM feeds ORDER BY id").fetchall()
            condition = "a.is_skipped = 1"
            query_params: list[str | int] = []
            if feed_id:
                condition += " AND a.feed_url = (SELECT url FROM feeds WHERE CAST(id AS TEXT) = ?)"
                query_params.append(feed_id)
            if status != "all":
                condition += " AND a.is_read = ?"
                query_params.append(int(status))
            total = connection.execute(
                f"SELECT COUNT(*) FROM articles a WHERE {condition}", query_params
            ).fetchone()[0]
            rows = connection.execute(
                f"""SELECT a.id, a.is_read, a.title, a.url, a.model, a.published_at, a.created_at,
                           a.relevance_score,
                           COALESCE(NULLIF(f.title, ''), a.feed_title, a.feed_url) AS source_title
                    FROM articles a LEFT JOIN feeds f ON f.url = a.feed_url
                    WHERE {condition}
                    ORDER BY publication_timestamp(a.published_at) DESC, a.created_at DESC, a.id DESC
                    LIMIT ? OFFSET ?""",
                [*query_params, PAGE_SIZE, (page - 1) * PAGE_SIZE],
            ).fetchall()
    except sqlite3.Error:
        logging.exception("Could not read skipped articles from database")
        raise ServiceError('データベースを読み込めません。', 503)

    items = [
        {
            **dict(row),
            "safe_url": safe_url(row["url"]),
            "published_at": display_timestamp(row["published_at"], zone),
            "created_at": display_timestamp(row["created_at"], zone),
        }
        for row in rows
    ]
    return dict(
        error=False,
        error_message=params.get("error") or None,
        feed_id=feed_id,
        status=status,
        feeds=[dict(feed) for feed in available_feeds],
        articles=items,
        page=page,
        total=total,
        page_size=PAGE_SIZE,
    )


def update_skipped_article_state(path: Path, article_id: int, status: int) -> dict[str, object]:
    if status not in SKIPPED_FEEDBACK_STATUSES:
        raise ServiceError('有効な記事状態を指定してください。', 400)
    with connect_db(path) as connection:
        row = connection.execute(
            "SELECT url, title, is_skipped FROM articles WHERE id = ?",
            (article_id,),
        ).fetchone()
        if row is None:
            raise ServiceError('記事がありません。', 404)
        url, title, is_skipped = str(row[0]), str(row[1]), int(row[2])
        if is_skipped != 1:
            raise ServiceError('この記事はスキップ済みではありません。', 409)
        if status in (interest.STATUS_NOT_INTERESTED, interest.STATUS_READ):
            evaluated_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
            cursor = connection.execute(
                "UPDATE articles SET is_read = ?, evaluated_at = ? WHERE id = ? AND is_skipped = 1",
                (status, evaluated_at, article_id),
            )
            if cursor.rowcount != 1:
                raise ServiceError('記事の状態を更新できませんでした。', 409)
            return {
                "ok": True,
                "promoted": False,
                "article_id": article_id,
                "is_read": status,
            }

    if not safe_url(url):
        raise ServiceError('有効な記事 URL ではありません。', 400)

    try:
        enabled = get_settings(path)['summary_enabled'] == 'true'
        result = summarize.fetch_and_summarize_article(url, title, enabled=enabled)
    except requests.RequestException as exc:
        logging.warning("Failed to fetch or summarize skipped article %s (%s): %s", article_id, url, exc)
        raise ServiceError('記事本文の取得または要約に失敗しました。', 502) from exc
    except ValueError as exc:
        logging.warning("Failed to extract or summarize skipped article %s (%s): %s", article_id, url, exc)
        raise ServiceError('記事本文の抽出または要約に失敗しました。', 502) from exc

    body = str(result["body"])
    summary = str(result["summary"])
    model = str(result["model"])
    raw_tags = result.get("tags", [])
    tags = [str(tag) for tag in raw_tags] if isinstance(raw_tags, list) else []

    with connect_db(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            "SELECT is_skipped FROM articles WHERE id = ?",
            (article_id,),
        ).fetchone()
        if current is None:
            raise ServiceError('記事がありません。', 404)
        if int(current[0]) != 1:
            raise ServiceError('この記事はスキップ済みではありません。', 409)
        evaluated_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        connection.execute(
            """UPDATE articles
               SET summary = ?, body = ?, model = ?, is_skipped = 0, is_read = ?, evaluated_at = ?
               WHERE id = ?""",
            (summary, body, model, interest.STATUS_INTERESTED, evaluated_at, article_id),
        )
        connection.execute("DELETE FROM article_tags WHERE article_id = ?", (article_id,))
        for tag in tags:
            connection.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
            connection.execute(
                "INSERT OR IGNORE INTO article_tags (article_id, tag_id) SELECT ?, id FROM tags WHERE name = ?",
                (article_id, tag),
            )
    return {
        "ok": True,
        "promoted": True,
        "article_id": article_id,
        "is_read": interest.STATUS_INTERESTED,
        "summary": summary,
        "tags": tags,
    }


def start_retrieval(path: Path, options: dict[str, object] | None = None) -> int:
    try:
        with connect_db(path) as connection:
            return enqueue(connection, options=options)
    except sqlite3.IntegrityError as exc:
        raise ServiceError('既に実行中です。', 409) from exc


def stop_retrieval(path: Path, job_id: int) -> None:
    with connect_db(path) as connection:
        if not connection.execute('SELECT 1 FROM retrieval_jobs WHERE id=?', (job_id,)).fetchone():
            raise ServiceError('取得要求がありません。', 404)
        request_stop(connection, job_id)


def latest_job(path: Path) -> dict[str, object] | None:
    with connect_db(path) as connection:
        row = connection.execute('SELECT id,status,origin FROM retrieval_jobs ORDER BY id DESC LIMIT 1').fetchone()
    return dict(zip(('id','status','origin'), row)) if row else None
