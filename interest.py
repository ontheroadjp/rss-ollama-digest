"""LLM-based user interest profiling and pre-summarization article scoring."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field

import requests

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
MODEL_NAME = "qwen3.5:4b"

MIN_FEEDBACK_FOR_FILTERING = 5
AUTO_REFRESH_MIN_DELTA = 3
AUTO_REFRESH_MAX_AGE_HOURS = 24
DEFAULT_FILTER_ENABLED = False
DEFAULT_SCORE_THRESHOLD = 50
SCORE_MIN = 0
SCORE_MAX = 100
MAX_FEEDBACK_PER_GROUP = 20
MAX_RECENT_ITEMS_PER_GROUP = 12
MAX_MID_ITEMS_PER_GROUP = 8
MAX_MONTHLY_TITLES_PER_GROUP = 8
MAX_TAG_RANKING = 12
MAX_SNIPPET_CHARS = 300
OLLAMA_TIMEOUT_SECONDS = 300

MONTH_WEIGHT_CURRENT = 1.0
MONTH_WEIGHT_PREVIOUS = 0.7
MONTH_WEIGHT_MID = 0.4
MONTH_WEIGHT_LONG = 0.2

SIGNAL_WEIGHT_INTERESTED = 2.0
SIGNAL_WEIGHT_READ = 0.7
SIGNAL_WEIGHT_NOT_INTERESTED = -2.0

PERIOD_MONTH_PATTERN = re.compile(r"^(\d{4})-(\d{2})")
UNKNOWN_PERIOD_MONTH = "unknown"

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
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class FeedbackSnapshot:
    interested: list[FeedbackItem]
    read: list[FeedbackItem]
    not_interested: list[FeedbackItem]
    total_count: int
    feedback_hash: str
    recent_interested: list[FeedbackItem] = field(default_factory=list)
    recent_read: list[FeedbackItem] = field(default_factory=list)
    recent_not_interested: list[FeedbackItem] = field(default_factory=list)
    mid_interested: list[FeedbackItem] = field(default_factory=list)
    mid_read: list[FeedbackItem] = field(default_factory=list)
    mid_not_interested: list[FeedbackItem] = field(default_factory=list)
    positive_tags: list[tuple[str, float]] = field(default_factory=list)
    negative_tags: list[tuple[str, float]] = field(default_factory=list)
    cached_months_used: int = 0
    recomputed_months: int = 0


def _utc_now(now: datetime.datetime | None = None) -> datetime.datetime:
    if now is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc)


def _extract_period_month(timestamp: str | None) -> str:
    if not timestamp:
        return UNKNOWN_PERIOD_MONTH
    match = PERIOD_MONTH_PATTERN.match(str(timestamp).strip())
    if not match:
        return UNKNOWN_PERIOD_MONTH
    year, month = int(match.group(1)), int(match.group(2))
    if not (1 <= month <= 12):
        return UNKNOWN_PERIOD_MONTH
    return f"{year:04d}-{month:02d}"


def _month_age(current_month: str, period_month: str) -> int:
    if period_month == UNKNOWN_PERIOD_MONTH:
        return 4
    cur_year, cur_mon = int(current_month[:4]), int(current_month[5:7])
    per_year, per_mon = int(period_month[:4]), int(period_month[5:7])
    return max(0, (cur_year - per_year) * 12 + (cur_mon - per_mon))


def _month_decay_weight(age_months: int) -> float:
    if age_months <= 0:
        return MONTH_WEIGHT_CURRENT
    if age_months == 1:
        return MONTH_WEIGHT_PREVIOUS
    if age_months <= 3:
        return MONTH_WEIGHT_MID
    return MONTH_WEIGHT_LONG


def _signal_weight(status: int) -> float:
    if status == STATUS_INTERESTED:
        return SIGNAL_WEIGHT_INTERESTED
    if status == STATUS_READ:
        return SIGNAL_WEIGHT_READ
    if status == STATUS_NOT_INTERESTED:
        return SIGNAL_WEIGHT_NOT_INTERESTED
    return 0.0


def _compute_hash(entries: list[tuple[int, int]]) -> str:
    ordered = sorted(entries)
    return hashlib.sha256(
        json.dumps(ordered, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _parse_iso_timestamp(value: str | None) -> datetime.datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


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


def _fetch_article_tags(conn: sqlite3.Connection, article_ids: list[int]) -> dict[int, tuple[str, ...]]:
    if not article_ids:
        return {}
    placeholders = ",".join("?" for _ in article_ids)
    rows = conn.execute(
        f"""
        SELECT at.article_id, t.name
        FROM article_tags at
        JOIN tags t ON t.id = at.tag_id
        WHERE at.article_id IN ({placeholders})
        ORDER BY at.article_id, t.name
        """,
        article_ids,
    ).fetchall()
    grouped: dict[int, list[str]] = {}
    for article_id, tag_name in rows:
        name = str(tag_name or "").strip()
        if name:
            grouped.setdefault(int(article_id), []).append(name)
    return {article_id: tuple(names) for article_id, names in grouped.items()}


def _build_monthly_summary(rows: list[tuple[int, int, str, str, tuple[str, ...]]]) -> dict[str, object]:
    interested: list[dict[str, object]] = []
    read: list[dict[str, object]] = []
    not_interested: list[dict[str, object]] = []
    tag_scores: dict[str, float] = {}

    for _article_id, status, title, summary, tags in rows:
        weight = _signal_weight(status)
        for tag in tags:
            tag_scores[tag] = round(tag_scores.get(tag, 0.0) + weight, 4)

        entry = {
            "title": title,
            "summary": summary,
            "tags": list(tags),
        }
        if status == STATUS_INTERESTED and len(interested) < MAX_MONTHLY_TITLES_PER_GROUP:
            interested.append(entry)
        elif status == STATUS_READ and len(read) < MAX_MONTHLY_TITLES_PER_GROUP:
            read.append(entry)
        elif status == STATUS_NOT_INTERESTED and len(not_interested) < MAX_MONTHLY_TITLES_PER_GROUP:
            not_interested.append(entry)

    return {
        "interested": interested,
        "read": read,
        "not_interested": not_interested,
        "tag_scores": tag_scores,
        "count": len(rows),
    }


def _parse_cached_summary(raw_json: str) -> dict[str, object] | None:
    try:
        parsed = json.loads(raw_json)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    required = ("interested", "read", "not_interested", "tag_scores")
    if not all(key in parsed for key in required):
        return None
    return parsed


def _summary_items(entries: object) -> list[FeedbackItem]:
    if not isinstance(entries, list):
        return []
    result: list[FeedbackItem] = []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title", "")).strip()
        summary = str(raw.get("summary", "")).strip()[:MAX_SNIPPET_CHARS]
        raw_tags = raw.get("tags", [])
        tags = tuple(str(t).strip() for t in raw_tags if isinstance(t, str) and t.strip()) if isinstance(raw_tags, list) else ()
        if title:
            result.append(FeedbackItem(title=title, summary=summary, tags=tags))
    return result


def _load_or_compute_month_summary(
    conn: sqlite3.Connection,
    period_month: str,
    month_hash: str,
    rows: list[tuple[int, int, str, str, tuple[str, ...]]],
    *,
    is_past_month: bool,
    now_iso: str,
) -> tuple[dict[str, object], bool]:
    if is_past_month:
        cached_row = conn.execute(
            "SELECT feedback_hash, summary_json FROM interest_period_cache WHERE period_month = ?",
            (period_month,),
        ).fetchone()
        if cached_row is not None and str(cached_row[0]) == month_hash:
            parsed = _parse_cached_summary(str(cached_row[1]))
            if parsed is not None:
                return parsed, True

    summary = _build_monthly_summary(rows)
    if is_past_month:
        conn.execute(
            """
            INSERT INTO interest_period_cache (period_month, feedback_hash, summary_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(period_month) DO UPDATE SET
                feedback_hash = excluded.feedback_hash,
                summary_json = excluded.summary_json,
                updated_at = excluded.updated_at
            """,
            (period_month, month_hash, json.dumps(summary, ensure_ascii=False), now_iso),
        )
    return summary, False


def collect_feedback(
    conn: sqlite3.Connection,
    *,
    now: datetime.datetime | None = None,
    commit_cache: bool = True,
) -> FeedbackSnapshot:
    """Collect evaluated articles with monthly immutable past-month caching and decay weights."""
    was_in_transaction = conn.in_transaction
    current_dt = _utc_now(now)
    current_month = current_dt.strftime("%Y-%m")
    now_iso = current_dt.isoformat(timespec="seconds")

    rows = conn.execute(
        """
        SELECT id, is_read, title, summary, COALESCE(evaluated_at, created_at) AS feedback_at
        FROM articles
        WHERE is_read IN (?, ?, ?)
        ORDER BY COALESCE(evaluated_at, created_at) DESC, id DESC
        """,
        (STATUS_NOT_INTERESTED, STATUS_INTERESTED, STATUS_READ),
    ).fetchall()

    article_ids = [int(row[0]) for row in rows]
    tags_by_article = _fetch_article_tags(conn, article_ids)

    hash_entries: list[tuple[int, int]] = []
    grouped_rows: dict[str, list[tuple[int, int, str, str, tuple[str, ...]]]] = {}
    grouped_hash_entries: dict[str, list[tuple[int, int]]] = {}

    for article_id, is_read, title, summary, feedback_at in rows:
        aid = int(article_id)
        status = int(is_read)
        hash_entries.append((aid, status))
        period_month = _extract_period_month(str(feedback_at) if feedback_at is not None else None)
        grouped_hash_entries.setdefault(period_month, []).append((aid, status))
        grouped_rows.setdefault(period_month, []).append(
            (
                aid,
                status,
                str(title or "").strip(),
                str(summary or "").strip()[:MAX_SNIPPET_CHARS],
                tags_by_article.get(aid, ()),
            )
        )

    digest = _compute_hash(hash_entries)

    recent_interested: list[FeedbackItem] = []
    recent_read: list[FeedbackItem] = []
    recent_not_interested: list[FeedbackItem] = []
    mid_interested: list[FeedbackItem] = []
    mid_read: list[FeedbackItem] = []
    mid_not_interested: list[FeedbackItem] = []
    all_interested: list[FeedbackItem] = []
    all_read: list[FeedbackItem] = []
    all_not_interested: list[FeedbackItem] = []
    weighted_tags: dict[str, float] = {}

    cached_months_used = 0
    recomputed_months = 0
    cache_mutated = False
    active_past_months: set[str] = set()

    # Place UNKNOWN_PERIOD_MONTH at the end after valid YYYY-MM descending
    valid_months = sorted((m for m in grouped_rows if m != UNKNOWN_PERIOD_MONTH), reverse=True)
    if UNKNOWN_PERIOD_MONTH in grouped_rows:
        ordered_months = [*valid_months, UNKNOWN_PERIOD_MONTH]
    else:
        ordered_months = valid_months

    for period_month in ordered_months:
        is_past_month = period_month != UNKNOWN_PERIOD_MONTH and period_month < current_month
        if is_past_month:
            active_past_months.add(period_month)
        month_hash = _compute_hash(grouped_hash_entries[period_month])
        summary, from_cache = _load_or_compute_month_summary(
            conn,
            period_month,
            month_hash,
            grouped_rows[period_month],
            is_past_month=is_past_month,
            now_iso=now_iso,
        )
        if from_cache:
            cached_months_used += 1
        else:
            recomputed_months += 1
            if is_past_month:
                cache_mutated = True

        age_months = _month_age(current_month, period_month)
        decay = _month_decay_weight(age_months)

        raw_tag_scores = summary.get("tag_scores", {})
        if isinstance(raw_tag_scores, dict):
            for tag_name, raw_score in raw_tag_scores.items():
                if isinstance(tag_name, str) and isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool):
                    weighted_tags[tag_name] = weighted_tags.get(tag_name, 0.0) + float(raw_score) * decay

        m_interested = _summary_items(summary.get("interested"))
        m_read = _summary_items(summary.get("read"))
        m_not_interested = _summary_items(summary.get("not_interested"))

        for item in m_interested:
            if len(all_interested) < MAX_FEEDBACK_PER_GROUP:
                all_interested.append(item)
            if age_months <= 1 and len(recent_interested) < MAX_RECENT_ITEMS_PER_GROUP:
                recent_interested.append(item)
            elif 2 <= age_months <= 3 and len(mid_interested) < MAX_MID_ITEMS_PER_GROUP:
                mid_interested.append(item)

        for item in m_read:
            if len(all_read) < MAX_FEEDBACK_PER_GROUP:
                all_read.append(item)
            if age_months <= 1 and len(recent_read) < MAX_RECENT_ITEMS_PER_GROUP:
                recent_read.append(item)
            elif 2 <= age_months <= 3 and len(mid_read) < MAX_MID_ITEMS_PER_GROUP:
                mid_read.append(item)

        for item in m_not_interested:
            if len(all_not_interested) < MAX_FEEDBACK_PER_GROUP:
                all_not_interested.append(item)
            if age_months <= 1 and len(recent_not_interested) < MAX_RECENT_ITEMS_PER_GROUP:
                recent_not_interested.append(item)
            elif 2 <= age_months <= 3 and len(mid_not_interested) < MAX_MID_ITEMS_PER_GROUP:
                mid_not_interested.append(item)

    # Prune stale past-month cache rows that no longer have evaluated articles
    existing_cached = {
        str(r[0])
        for r in conn.execute("SELECT period_month FROM interest_period_cache").fetchall()
    }
    stale_months = existing_cached - active_past_months
    if stale_months:
        conn.executemany(
            "DELETE FROM interest_period_cache WHERE period_month = ?",
            [(month,) for month in stale_months],
        )
        cache_mutated = True

    if cache_mutated and commit_cache and not was_in_transaction:
        conn.commit()

    positive_tags = sorted(
        ((tag, round(score, 2)) for tag, score in weighted_tags.items() if score > 0),
        key=lambda pair: (-pair[1], pair[0]),
    )[:MAX_TAG_RANKING]
    negative_tags = sorted(
        ((tag, round(score, 2)) for tag, score in weighted_tags.items() if score < 0),
        key=lambda pair: (pair[1], pair[0]),
    )[:MAX_TAG_RANKING]

    return FeedbackSnapshot(
        interested=all_interested,
        read=all_read,
        not_interested=all_not_interested,
        total_count=len(rows),
        feedback_hash=digest,
        recent_interested=recent_interested,
        recent_read=recent_read,
        recent_not_interested=recent_not_interested,
        mid_interested=mid_interested,
        mid_read=mid_read,
        mid_not_interested=mid_not_interested,
        positive_tags=positive_tags,
        negative_tags=negative_tags,
        cached_months_used=cached_months_used,
        recomputed_months=recomputed_months,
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
    *,
    now: datetime.datetime | None = None,
) -> bool:
    """Return True when feedback is sufficient and profile is missing or refresh threshold is met."""
    feedback = snapshot if snapshot is not None else collect_feedback(conn, now=now)
    if feedback.total_count < MIN_FEEDBACK_FOR_FILTERING:
        return False
    current = settings if settings is not None else get_interest_settings(conn)
    profile = str(current["profile"]).strip()
    if not profile:
        return True
    stored_hash = str(current["feedback_hash"])
    if stored_hash == feedback.feedback_hash:
        return False

    stored_count = int(current.get("feedback_count", 0))
    if abs(feedback.total_count - stored_count) >= AUTO_REFRESH_MIN_DELTA:
        return True

    updated_at = _parse_iso_timestamp(str(current.get("updated_at", "")))
    if updated_at is None:
        return True
    elapsed_hours = (_utc_now(now) - updated_at).total_seconds() / 3600.0
    return elapsed_hours >= AUTO_REFRESH_MAX_AGE_HOURS


def _format_feedback_group(items: list[FeedbackItem], *, include_summary: bool = True) -> str:
    if not items:
        return "- なし"
    lines: list[str] = []
    for item in items:
        tag_part = f" [タグ: {', '.join(item.tags)}]" if item.tags else ""
        if include_summary and item.summary:
            first_line = item.summary.splitlines()[0].strip()
            lines.append(f"- {item.title}{tag_part}（{first_line}）")
        else:
            lines.append(f"- {item.title}{tag_part}")
    return "\n".join(lines)


def _format_tag_ranking(tags: list[tuple[str, float]]) -> str:
    if not tags:
        return "- なし"
    return "\n".join(f"- {tag}（重みスコア: {score:+.2f}）" for tag, score in tags)


def generate_interest_profile(
    snapshot: FeedbackSnapshot,
    *,
    ollama_url: str | None = None,
    model_name: str | None = None,
) -> str:
    """Generate a concise Japanese user interest profile via Ollama using time-decayed tiers."""
    if snapshot.total_count == 0:
        raise ValueError("評価済みの記事がないため、興味プロファイルを生成できません。")

    has_recent = bool(snapshot.recent_interested or snapshot.recent_read or snapshot.recent_not_interested)
    if has_recent:
        recent_interested = list(snapshot.recent_interested)
        recent_read = list(snapshot.recent_read)
        recent_not_interested = list(snapshot.recent_not_interested)
    elif not (snapshot.mid_interested or snapshot.mid_read or snapshot.mid_not_interested):
        recent_interested = list(snapshot.interested)
        recent_read = list(snapshot.read)
        recent_not_interested = list(snapshot.not_interested)
    else:
        recent_interested = []
        recent_read = []
        recent_not_interested = []

    mid_section = ""
    if snapshot.mid_interested or snapshot.mid_read or snapshot.mid_not_interested:
        mid_section = f"""
【中期（2〜3ヶ月前・中程度の重み）】
▼ 興味あり
{_format_feedback_group(list(snapshot.mid_interested), include_summary=False)}
▼ 既読
{_format_feedback_group(list(snapshot.mid_read), include_summary=False)}
▼ 興味なし
{_format_feedback_group(list(snapshot.mid_not_interested), include_summary=False)}
"""

    prompt = f"""以下のユーザーの記事評価履歴（新しい期間ほど高い重み付け）から、このユーザーの興味・関心の傾向を日本語で簡潔にまとめてください。

【評価と期間の重み付け】
- 期間: 直近（当月〜先月）を最重視、中期（2〜3ヶ月前）を中程度、長期（全期間の減衰タグ傾向）をベースラインとして考慮
- 評価: 「興味あり」は強い関心（最重視）、「既読」は弱い関心（補助）、「興味なし」は避けたい・関心の低いトピック（ネガティブ）

【出力形式】
- 関心が高いトピック・技術・テーマ（箇条書き）
- 関心が低い・避けたいトピック（箇条書き）
- 記事の選定基準のまとめ（2〜3文）

【直近（当月〜先月・最重視）】
▼ 興味あり（強いポジティブ）
{_format_feedback_group(recent_interested, include_summary=True)}

▼ 既読（弱いポジティブ）
{_format_feedback_group(recent_read, include_summary=True)}

▼ 興味なし（ネガティブ）
{_format_feedback_group(recent_not_interested, include_summary=True)}
{mid_section}
【全期間の減衰重み付きタグ傾向（長期ベースライン）】
▼ 関心が高いタグ上位
{_format_tag_ranking(list(snapshot.positive_tags))}

▼ 関心が低い・避けたいタグ上位
{_format_tag_ranking(list(snapshot.negative_tags))}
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
    updated_at: str | None = None,
) -> str:
    """Persist the interest profile and its feedback metadata into settings."""
    timestamp = updated_at or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    values = [
        (SETTING_PROFILE, profile),
        (SETTING_PROFILE_UPDATED_AT, timestamp),
        (SETTING_PROFILE_FEEDBACK_HASH, feedback_hash),
        (SETTING_PROFILE_FEEDBACK_COUNT, str(feedback_count)),
    ]
    conn.executemany(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        values,
    )
    if commit:
        conn.commit()
    return timestamp


def refresh_interest_profile(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    ollama_url: str | None = None,
    model_name: str | None = None,
    now: datetime.datetime | None = None,
) -> dict[str, object] | None:
    """Generate and persist the interest profile when needed (or when forced)."""
    snapshot = collect_feedback(conn, now=now)
    if snapshot.total_count == 0:
        if force:
            raise ValueError("評価済みの記事がないため、興味プロファイルを生成できません。")
        return None

    current = get_interest_settings(conn)
    if not force:
        if snapshot.total_count < MIN_FEEDBACK_FOR_FILTERING:
            return None
        if not needs_profile_refresh(conn, snapshot, current, now=now):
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
        updated_at=_utc_now(now).isoformat(timespec="seconds"),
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

【採点基準】
- 80〜100: プロファイルの強い関心トピックに明確に一致し、優先して読むべき記事
- 60〜79: 関心トピックに関連があり、読む価値が高い記事
- 40〜59: 中立・間接的な関連、またはタイトル・概要から判断材料が限られる記事
- 20〜39: 関心が低いトピック、またはプロファイルとの関連が薄い記事
- 0〜19: 避けたい・興味なしトピックに該当する記事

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
