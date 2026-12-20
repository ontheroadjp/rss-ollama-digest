"""LLM-based user interest profiling and pre-summarization article scoring."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass

import requests

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
MODEL_NAME = "qwen3.5:4b"

MIN_FEEDBACK_FOR_FILTERING = 5
DEFAULT_FILTER_ENABLED = False
DEFAULT_SCORE_THRESHOLD = 50
SCORE_MIN = 0
SCORE_MAX = 100
MAX_FEEDBACK_PER_GROUP = 20
MAX_SNIPPET_CHARS = 300
OLLAMA_TIMEOUT_SECONDS = 300

SETTING_FILTER_ENABLED = "interest_filter_enabled"
SETTING_SCORE_THRESHOLD = "interest_score_threshold"
SETTING_PROFILE = "interest_profile"
SETTING_PROFILE_UPDATED_AT = "interest_profile_updated_at"
SETTING_PROFILE_FEEDBACK_HASH = "interest_profile_feedback_hash"
SETTING_PROFILE_FEEDBACK_COUNT = "interest_profile_feedback_count"

STATUS_NOT_INTERESTED = 1
STATUS_INTERESTED = 2
STATUS_READ = 3


@dataclass(frozen=True)
class FeedbackItem:
    title: str
    summary: str


@dataclass(frozen=True)
class FeedbackSnapshot:
    interested: list[FeedbackItem]
    read: list[FeedbackItem]
    not_interested: list[FeedbackItem]
    total_count: int
    feedback_hash: str


def get_interest_settings(conn: sqlite3.Connection) -> dict[str, object]:
    """Read interest filtering settings and profile metadata from SQLite."""
    rows = dict(
        conn.execute(
            "SELECT key, value FROM settings WHERE key IN (?, ?, ?, ?, ?, ?)",
            (
                SETTING_FILTER_ENABLED,
                SETTING_SCORE_THRESHOLD,
                SETTING_PROFILE,
                SETTING_PROFILE_UPDATED_AT,
                SETTING_PROFILE_FEEDBACK_HASH,
                SETTING_PROFILE_FEEDBACK_COUNT,
            ),
        )
    )
    enabled = rows.get(SETTING_FILTER_ENABLED, "false").lower() == "true"
    raw_threshold = rows.get(SETTING_SCORE_THRESHOLD, str(DEFAULT_SCORE_THRESHOLD))
    try:
        threshold = int(raw_threshold)
    except ValueError:
        threshold = DEFAULT_SCORE_THRESHOLD
    threshold = max(SCORE_MIN, min(SCORE_MAX, threshold))
    raw_count = rows.get(SETTING_PROFILE_FEEDBACK_COUNT, "0")
    try:
        feedback_count = int(raw_count)
    except ValueError:
        feedback_count = 0
    return {
        "enabled": enabled,
        "threshold": threshold,
        "profile": rows.get(SETTING_PROFILE, ""),
        "updated_at": rows.get(SETTING_PROFILE_UPDATED_AT, ""),
        "feedback_hash": rows.get(SETTING_PROFILE_FEEDBACK_HASH, ""),
        "feedback_count": feedback_count,
    }


def collect_feedback(conn: sqlite3.Connection) -> FeedbackSnapshot:
    """Collect evaluated articles grouped by user feedback signal and compute a hash."""
    rows = conn.execute(
        """
        SELECT id, is_read, title, summary
        FROM articles
        WHERE is_read IN (?, ?, ?)
        ORDER BY created_at DESC, id DESC
        """,
        (STATUS_NOT_INTERESTED, STATUS_INTERESTED, STATUS_READ),
    ).fetchall()

    interested: list[FeedbackItem] = []
    read: list[FeedbackItem] = []
    not_interested: list[FeedbackItem] = []
    hash_entries: list[tuple[int, int]] = []

    for article_id, is_read, title, summary in rows:
        hash_entries.append((int(article_id), int(is_read)))
        item = FeedbackItem(
            title=str(title or "").strip(),
            summary=str(summary or "").strip()[:MAX_SNIPPET_CHARS],
        )
        if is_read == STATUS_INTERESTED and len(interested) < MAX_FEEDBACK_PER_GROUP:
            interested.append(item)
        elif is_read == STATUS_READ and len(read) < MAX_FEEDBACK_PER_GROUP:
            read.append(item)
        elif is_read == STATUS_NOT_INTERESTED and len(not_interested) < MAX_FEEDBACK_PER_GROUP:
            not_interested.append(item)

    hash_entries.sort()
    digest = hashlib.sha256(
        json.dumps(hash_entries, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return FeedbackSnapshot(
        interested=interested,
        read=read,
        not_interested=not_interested,
        total_count=len(rows),
        feedback_hash=digest,
    )


def has_sufficient_feedback(conn: sqlite3.Connection) -> bool:
    """Return True if evaluated article count meets the cold-start minimum."""
    count = conn.execute(
        "SELECT COUNT(*) FROM articles WHERE is_read IN (?, ?, ?)",
        (STATUS_NOT_INTERESTED, STATUS_INTERESTED, STATUS_READ),
    ).fetchone()[0]
    return int(count) >= MIN_FEEDBACK_FOR_FILTERING


def needs_profile_refresh(
    conn: sqlite3.Connection,
    snapshot: FeedbackSnapshot | None = None,
    settings: dict[str, object] | None = None,
) -> bool:
    """Return True when feedback is sufficient and profile is missing or stale."""
    feedback = snapshot if snapshot is not None else collect_feedback(conn)
    if feedback.total_count < MIN_FEEDBACK_FOR_FILTERING:
        return False
    current = settings if settings is not None else get_interest_settings(conn)
    profile = str(current["profile"]).strip()
    stored_hash = str(current["feedback_hash"])
    return not profile or stored_hash != feedback.feedback_hash


def _format_feedback_group(items: list[FeedbackItem]) -> str:
    if not items:
        return "- なし"
    lines: list[str] = []
    for item in items:
        if item.summary:
            first_line = item.summary.splitlines()[0].strip()
            lines.append(f"- {item.title}（{first_line}）")
        else:
            lines.append(f"- {item.title}")
    return "\n".join(lines)


def generate_interest_profile(
    snapshot: FeedbackSnapshot,
    *,
    ollama_url: str | None = None,
    model_name: str | None = None,
) -> str:
    """Generate a concise Japanese user interest profile via Ollama."""
    if snapshot.total_count == 0:
        raise ValueError("評価済みの記事がないため、興味プロファイルを生成できません。")

    prompt = f"""以下のユーザーの記事評価履歴から、このユーザーの興味・関心の傾向を日本語で簡潔にまとめてください。

【評価の重み付け】
- 「興味あり」は強い関心（最重視）
- 「既読」は弱い関心（補助的に考慮）
- 「興味なし」は避けたい・関心の低いトピック（ネガティブ）

【出力形式】
- 関心が高いトピック・技術・テーマ（箇条書き）
- 関心が低い・避けたいトピック（箇条書き）
- 記事の選定基準のまとめ（2〜3文）

【興味あり（強いポジティブ）】
{_format_feedback_group(snapshot.interested)}

【既読（弱いポジティブ）】
{_format_feedback_group(snapshot.read)}

【興味なし（ネガティブ）】
{_format_feedback_group(snapshot.not_interested)}
"""
    payload = {
        "model": model_name or MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {
            "num_ctx": 4096,
            "num_thread": 4,
            "temperature": 0.3,
        },
    }
    response = requests.post(
        ollama_url or OLLAMA_URL,
        json=payload,
        timeout=OLLAMA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    profile = str(response.json().get("response", "")).strip()
    if not profile:
        raise ValueError("空の興味プロファイルが返されました。")
    return profile


def save_interest_profile(
    conn: sqlite3.Connection,
    profile: str,
    feedback_hash: str,
    feedback_count: int,
    *,
    commit: bool = True,
) -> str:
    """Persist the interest profile and its feedback metadata into settings."""
    updated_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    values = [
        (SETTING_PROFILE, profile),
        (SETTING_PROFILE_UPDATED_AT, updated_at),
        (SETTING_PROFILE_FEEDBACK_HASH, feedback_hash),
        (SETTING_PROFILE_FEEDBACK_COUNT, str(feedback_count)),
    ]
    conn.executemany(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        values,
    )
    if commit:
        conn.commit()
    return updated_at


def refresh_interest_profile(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    ollama_url: str | None = None,
    model_name: str | None = None,
) -> dict[str, object] | None:
    """Generate and persist the interest profile when needed (or when forced)."""
    snapshot = collect_feedback(conn)
    if snapshot.total_count == 0:
        if force:
            raise ValueError("評価済みの記事がないため、興味プロファイルを生成できません。")
        return None

    current = get_interest_settings(conn)
    if not force:
        if snapshot.total_count < MIN_FEEDBACK_FOR_FILTERING:
            return None
        if not needs_profile_refresh(conn, snapshot, current):
            return {
                "profile": str(current["profile"]),
                "updated_at": str(current["updated_at"]),
                "feedback_count": snapshot.total_count,
                "regenerated": False,
            }

    profile = generate_interest_profile(
        snapshot,
        ollama_url=ollama_url,
        model_name=model_name,
    )
    updated_at = save_interest_profile(
        conn,
        profile,
        snapshot.feedback_hash,
        snapshot.total_count,
        commit=True,
    )
    return {
        "profile": profile,
        "updated_at": updated_at,
        "feedback_count": snapshot.total_count,
        "regenerated": True,
    }


def score_article(
    profile: str,
    title: str,
    rss_summary: str = "",
    *,
    ollama_url: str | None = None,
    model_name: str | None = None,
) -> int:
    """Score an incoming RSS entry from 0 to 100 against the user interest profile."""
    snippet = str(rss_summary or "").strip()[:MAX_SNIPPET_CHARS]
    schema = {
        "type": "object",
        "properties": {
            "score": {
                "type": "integer",
                "minimum": SCORE_MIN,
                "maximum": SCORE_MAX,
            }
        },
        "required": ["score"],
    }
    prompt = f"""以下のユーザー興味プロファイルに対して、RSS記事の関心度を 0〜100 の整数で採点してください。
JSON形式: {{"score": 75}}
0 = 全く関心がない、50 = 普通、100 = 非常に強い関心がある。

【ユーザーの興味プロファイル】
{profile}

【記事タイトル】
{title}

【RSS概要】
{snippet or '（概要なし）'}
"""
    payload = {
        "model": model_name or MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "format": schema,
        "think": False,
        "options": {
            "num_ctx": 4096,
            "num_thread": 4,
            "temperature": 0.1,
        },
    }
    response = requests.post(
        ollama_url or OLLAMA_URL,
        json=payload,
        timeout=OLLAMA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    parsed = json.loads(response.json()["response"])
    if not isinstance(parsed, dict) or "score" not in parsed:
        raise ValueError("Invalid score response")
    raw_score = parsed["score"]
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        raise ValueError("Score must be a number")
    score = int(round(raw_score))
    return max(SCORE_MIN, min(SCORE_MAX, score))
