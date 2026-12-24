import argparse
import datetime
import json
import os
import sqlite3
import sys
import logging
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
import time
import feedparser
import requests
import trafilatura

from database import connect_db
import interest

# --- Default Configuration ---
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
MODEL_NAME = "qwen3.5:4b"
MAX_TEXT_CHARS = 4000  # Balanced length for fast CPU prefill on T480s
MIN_ARTICLE_TEXT_CHARS = 200

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "summaries.db"))
WEBHOOK_URL = ""
def log(msg: str) -> None:
    logging.getLogger(__name__).debug(msg)


def is_already_processed(conn, url, feed_url=None, guid=None):
    """Check if the article URL already exists in the database before fetching."""
    cur = conn.execute("SELECT 1 FROM articles WHERE url = ? OR (? IS NOT NULL AND feed_url = ? AND guid = ?) LIMIT 1", (url, guid, feed_url, guid))
    return cur.fetchone() is not None


def save_article_to_db(
    conn,
    url,
    title,
    summary,
    model,
    published_at,
    feed_url,
    feed_title,
    overwrite=False,
    body=None,
    guid=None,
    tags=None,
    relevance_score: int | None = None,
    is_skipped: int = 0,
):
    """Insert or update a single article record and commit immediately."""
    created_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    if overwrite:
        conn.execute(
            """
            INSERT INTO articles (url, title, summary, model, published_at, created_at, feed_url, feed_title, body, guid, relevance_score, is_skipped)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title = excluded.title,
                summary = excluded.summary,
                model = excluded.model,
                published_at = excluded.published_at,
                created_at = excluded.created_at,
                feed_url = excluded.feed_url,
                feed_title = excluded.feed_title,
                body = excluded.body,
                guid = excluded.guid,
                relevance_score = excluded.relevance_score,
                is_skipped = excluded.is_skipped
            """,
            (url, title, summary, model, published_at, created_at, feed_url, feed_title, body, guid, relevance_score, is_skipped),
        )
    else:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO articles (url, title, summary, model, published_at, created_at, feed_url, feed_title, body, guid, relevance_score, is_skipped)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (url, title, summary, model, published_at, created_at, feed_url, feed_title, body, guid, relevance_score, is_skipped),
        )
        if cursor.rowcount == 0:
            conn.commit()
            return
    article_id = conn.execute("SELECT id FROM articles WHERE url = ?", (url,)).fetchone()[0]
    conn.execute("DELETE FROM article_tags WHERE article_id = ?", (article_id,))
    for tag in tags or []:
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
        conn.execute("INSERT OR IGNORE INTO article_tags (article_id, tag_id) SELECT ?, id FROM tags WHERE name = ?", (article_id, tag))
    conn.commit()


def save_skipped_article_to_db(
    conn: sqlite3.Connection,
    url: str,
    title: str,
    model: str,
    published_at: str,
    feed_url: str,
    feed_title: str,
    relevance_score: int,
    overwrite: bool = False,
    guid: str | None = None,
) -> None:
    """Persist an article skipped before full-body download and summarization."""
    save_article_to_db(
        conn=conn,
        url=url,
        title=title,
        summary="",
        model=model,
        published_at=published_at,
        feed_url=feed_url,
        feed_title=feed_title,
        overwrite=overwrite,
        body=None,
        guid=guid,
        tags=None,
        relevance_score=relevance_score,
        is_skipped=1,
    )


def refresh_interest_profile(conn: sqlite3.Connection, *, force: bool = False) -> dict[str, object] | None:
    """Refresh the user interest profile using the configured Ollama endpoint and model."""
    return interest.refresh_interest_profile(
        conn,
        force=force,
        ollama_url=OLLAMA_URL,
        model_name=MODEL_NAME,
    )


def score_article(profile: str, title: str, rss_summary: str = "") -> int:
    """Score an incoming RSS entry against the user interest profile (0-100)."""
    return interest.score_article(
        profile,
        title,
        rss_summary,
        ollama_url=OLLAMA_URL,
        model_name=MODEL_NAME,
    )


def generate_tags(title: str, summary: str) -> list[str]:
    schema = {"type": "object", "properties": {"tags": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3}}, "required": ["tags"]}
    payload = {"model": MODEL_NAME, "prompt": f"記事に合う簡潔な日本語タグを1〜3個生成してください。JSON形式: {{\"tags\": [\"タグ\"]}}\nタイトル: {title}\n要約: {summary}", "stream": False, "format": schema, "think": False, "options": {"num_ctx": 4096, "num_thread": 4}}
    response = requests.post(OLLAMA_URL, json=payload, timeout=300)
    response.raise_for_status()
    result = json.loads(response.json()["response"])
    tags = result.get("tags", []) if isinstance(result, dict) else []
    if not isinstance(tags, list):
        raise ValueError("Invalid tags response")
    cleaned = list(dict.fromkeys(tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()))[:3]
    if not cleaned:
        raise ValueError("No tags generated")
    return cleaned



def summarize_text(title, text):
    truncated_text = text[:MAX_TEXT_CHARS]
    prompt = f"""以下のWeb記事の本文を読み、重要なポイントを日本語で簡潔に要約してください。

【出力形式】
- 3行の箇条書きで要点をまとめる
- 最後に1行で全体の結論を書く

【記事タイトル】
{title}

【記事本文】
{truncated_text}
"""
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": True,
        "think": False,  # Disable Qwen3.5 internal thinking for much faster summary
        "keep_alive": "1m",
        "options": {
            "num_ctx": 4096,
            "num_thread": 4,
            "temperature": 0.3,
        },
    }

    full_response = []
    with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=(5, 300)) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line:
                chunk = json.loads(line)
                full_response.append(chunk.get('response', ''))
                if chunk.get('done'):
                    break
    return ''.join(full_response).strip()


def summary_enabled(connection) -> bool:
    row = connection.execute("SELECT value FROM settings WHERE key='summary_enabled'").fetchone()
    return row is None or row[0] == 'true'


def fetch_and_summarize_article(url: str, title: str, *, enabled: bool = True) -> dict[str, object]:
    """Download an article page, extract main text, and generate its summary and tags."""
    response = requests.get(url, timeout=(5, 30))
    response.raise_for_status()
    downloaded = response.text
    if not downloaded:
        raise ValueError("記事ページを取得できませんでした。")
    body_text = trafilatura.extract(
        downloaded, include_comments=False, include_tables=True
    )
    if not body_text or len(body_text) < MIN_ARTICLE_TEXT_CHARS:
        raise ValueError("記事本文を抽出できませんでした。")
    if not enabled:
        return {"body": body_text, "summary": "", "tags": [], "model": ""}
    summary = summarize_text(title, body_text)
    tags = generate_tags(title, summary)
    return {
        "body": body_text,
        "summary": summary,
        "tags": tags,
        "model": MODEL_NAME,
    }


def send_notification(message):
    if not WEBHOOK_URL:
        return
    payload = {"text": message, "content": message}
    try:
        requests.post(WEBHOOK_URL, json=payload, timeout=10)
    except Exception as e:
        logging.getLogger(__name__).exception("Failed to send notification")


def retrieve(path: Path, options: dict[str, object], progress: Callable[..., None],
             cancelled: Callable[[], bool]) -> dict[str, object]:
    args = SimpleNamespace(limit=options.get('limit'), ignore_history=options.get('ignore_history', False))
    conn = connect_db(path)
    try:
        if args.ignore_history:
            log("[INFO] History override applies only when AI summaries are enabled.")

        feeds = conn.execute("SELECT id, url, title, article_limit FROM feeds ORDER BY id").fetchall()
        entries = []
        errors = []
        interest_settings = interest.get_interest_settings(conn)
        filtering_enabled = bool(interest_settings["enabled"])
        score_threshold = int(interest_settings["threshold"])
        active_profile: str | None = None
        if filtering_enabled and not cancelled():
            if interest.has_sufficient_feedback(conn):
                if interest.needs_profile_refresh(conn, settings=interest_settings):
                    progress(phase='興味プロファイル更新中')
                    try:
                        refreshed = refresh_interest_profile(conn)
                        if refreshed:
                            active_profile = str(refreshed["profile"]).strip() or None
                    except Exception as exc:
                        log(f"[WARN] Failed to refresh interest profile: {exc}")
                        errors.append(f"興味プロファイルの更新に失敗しました: {exc}")
                        active_profile = str(interest_settings["profile"]).strip() or None
                else:
                    active_profile = str(interest_settings["profile"]).strip() or None
            else:
                log("[INFO] Cold start: insufficient feedback for interest filtering; summarizing without skipping.")
        for feed_index, (feed_id, feed_url, title, configured_limit) in enumerate(feeds):
            progress(phase='フィード取得中', current=feed_index, total=len(feeds), target=title or feed_url)
            if cancelled():
                break
            log(f"1/4 Fetching RSS feed: {feed_url}")
            try:
                response = requests.get(feed_url, timeout=(5, 30))
                response.raise_for_status()
                feed = feedparser.parse(response.content)
            except requests.RequestException as exc:
                errors.append(f'フィード取得失敗: {feed_url}: {exc}')
                continue
            feed_title = feed.feed.get("title", "").strip()
            if not title and feed_title:
                conn.execute("UPDATE feeds SET title = ? WHERE id = ? AND title = ''", (feed_title, feed_id))
                conn.commit()
            if feed.get("bozo"):
                log(f"[WARN] Feed could not be parsed: {feed_url}: {feed.get('bozo_exception')}")
                errors.append(f"フィードの取得に失敗しました: {feed_url}")
            feed_limit = args.limit if args.limit is not None else configured_limit
            entries.extend((feed_url, title or feed_title or feed_url, feed_limit, entry) for entry in feed.entries)
        total_entries = len(entries)
        log(f"-> RSS feeds fetched (Total entries found: {total_entries})")

        summaries_for_notify = []
        processed_count = 0
        skipped_count = 0
        feed_counts: dict[str, int] = {}
        limited_feeds: set[str] = set()

        for idx, (feed_url, feed_title, feed_limit, entry) in enumerate(entries, start=1):
            if cancelled():
                break
            progress(phase='記事処理中', current=idx-1, total=total_entries, target=entry.get('title', ''), saved=processed_count)
            url = entry.get("link")
            guid = entry.get("id") or None
            if url:
                conn.execute("UPDATE articles SET feed_url = ?, feed_title = ? WHERE url = ? AND feed_url IS NULL", (feed_url, feed_title, url))
                conn.commit()
            if feed_limit is not None and feed_counts.get(feed_url, 0) >= feed_limit:
                if feed_url not in limited_feeds:
                    log(f"[INFO] Reached limit ({feed_limit} articles) for {feed_url}.")
                    limited_feeds.add(feed_url)
                continue

            title = entry.get("title", "Untitled")
            published_at = entry.get("published", "")

            if not url:
                continue

            # Pre-check in SQLite BEFORE downloading the article page
            # Never overwrite saved summaries with empty values while generation is paused.
            enabled = summary_enabled(conn)
            overwrite = args.ignore_history and enabled
            if not overwrite and is_already_processed(conn, url, feed_url, guid):
                log(f"[SKIP] Already in DB ({idx}/{total_entries}): {title}")
                continue

            relevance_score: int | None = None
            if filtering_enabled and active_profile:
                rss_summary = str(entry.get("summary") or entry.get("description") or "")
                progress(phase='記事スコア判定中')
                try:
                    relevance_score = score_article(active_profile, title, rss_summary)
                except Exception as exc:
                    log(f"[WARN] Failed to score article ({url}): {exc}")
                    errors.append(f"スコア判定に失敗しました: {url}: {exc}")
                if cancelled():
                    break
                if relevance_score is not None and relevance_score < score_threshold:
                    save_skipped_article_to_db(
                        conn=conn,
                        url=url,
                        title=title,
                        model=MODEL_NAME,
                        published_at=published_at,
                        feed_url=feed_url,
                        feed_title=feed_title,
                        relevance_score=relevance_score,
                        overwrite=overwrite,
                        guid=guid,
                    )
                    skipped_count += 1
                    log(f"-> [SKIP] Relevance score {relevance_score} < {score_threshold}: {title}")
                    continue

            current_num = feed_counts.get(feed_url, 0) + 1
            limit_label = str(feed_limit) if feed_limit is not None else "unlimited"
            log(f"--- [{current_num}/{limit_label}] Feed: {feed_url} | Processing: {title} ---")

            # Step 2: Download HTML
            log("2/4 Downloading article page...")
            progress(phase='記事本文取得中')
            try:
                response = requests.get(url, timeout=(5, 30))
                response.raise_for_status()
                downloaded = response.text
            except requests.RequestException as exc:
                errors.append(f'本文取得失敗: {url}: {exc}')
                continue
            if not downloaded:
                log("-> [FAILED] Could not download page. Skipping.")
                continue
            if cancelled():
                break

            # Step 3: Extract main text
            log("3/4 Extracting main text...")
            body_text = trafilatura.extract(
                downloaded, include_comments=False, include_tables=True
            )
            if not body_text or len(body_text) < MIN_ARTICLE_TEXT_CHARS:
                char_len = len(body_text) if body_text else 0
                log(f"-> [SKIP] Text too short or extraction failed (Length: {char_len} chars).")
                continue
            if cancelled():
                break

            target_len = min(len(body_text), MAX_TEXT_CHARS)
            log(f"-> Extraction complete (Total: {len(body_text)} chars -> Using first {target_len} chars)")

            try:
                if enabled:
                    log(f"4/4 Generating summary with Ollama ({MODEL_NAME})...")
                    article_start = time.perf_counter()
                    progress(phase='記事の要約中')
                    summary = summarize_text(title, body_text)
                    if cancelled():
                        break
                    progress(phase='タグ生成中')
                    tags = generate_tags(title, summary)
                    if cancelled():
                        break
                    elapsed = time.perf_counter() - article_start
                    log(f"-> Summary complete! (Elapsed: {elapsed:.1f}s)")

                else:
                    summary, tags = "", []

                save_article_to_db(
                    conn=conn,
                    url=url,
                    title=title,
                    summary=summary,
                    model=MODEL_NAME if enabled else "",
                    published_at=published_at,
                    feed_url=feed_url,
                    feed_title=feed_title,
                    overwrite=overwrite,
                    body=body_text,
                    guid=guid,
                    tags=tags,
                    relevance_score=relevance_score,
                    is_skipped=0,
                )
                log(f"-> Saved to SQLite (DB: {os.path.basename(DB_PATH)})")

                if enabled:
                    summaries_for_notify.append(f"## {title}\nURL: {url}\n\n{summary}\n\n---\n")
                processed_count += 1
                feed_counts[feed_url] = current_num
            except Exception as e:
                if sys.stdout.isatty():
                    print()
                log(f"-> [ERROR] Article processing failed ({url}): {e}")
                errors.append(f"記事処理に失敗しました: {url}: {e}")

        if summaries_for_notify:
            today_str = datetime.date.today().strftime("%Y-%m-%d")
            send_notification(
                f"**{today_str} New Article Summaries ({len(summaries_for_notify)})**\n\n"
                + "\n".join(summaries_for_notify)
            )
        else:
            log("No new articles were summarized.")

        return {
            'saved': processed_count,
            'skipped': skipped_count,
            'fetched': total_entries,
            'errors': errors,
            'cancelled': cancelled(),
        }
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description='Queue RSS retrieval for the worker.')
    parser.add_argument('-n', '--limit', type=int)
    parser.add_argument('--ignore-history', action='store_true')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    response = requests.post(os.environ.get('API_URL', 'http://127.0.0.1:8000') + '/api/retrievals',
                             json={'limit': args.limit, 'ignore_history': args.ignore_history}, timeout=10)
    if not response.ok:
        parser.exit(1, response.text + '\n')
    print(f"取得を受け付けました (job {response.json()['id']})。")


if __name__ == '__main__':
    main()
