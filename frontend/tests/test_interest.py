import datetime
import sqlite3
from types import SimpleNamespace

import pytest

from database import init_db
import interest


def _seed_articles(conn: sqlite3.Connection, statuses: list[int]) -> None:
    for idx, status in enumerate(statuses, start=1):
        conn.execute(
            """
            INSERT INTO articles (url, title, summary, model, created_at, is_read)
            VALUES (?, ?, ?, 'model', ?, ?)
            """,
            (f"https://example.com/{idx}", f"Title {idx}", f"Summary {idx}", f"2026-01-{idx:02d}", status),
        )
    conn.commit()


def _attach_tag(conn: sqlite3.Connection, article_id: int, tag_name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
    conn.execute(
        "INSERT OR IGNORE INTO article_tags (article_id, tag_id) SELECT ?, id FROM tags WHERE name = ?",
        (article_id, tag_name),
    )


def test_collect_feedback_groups_signals_and_hashes_deterministically(tmp_path):
    now = datetime.datetime(2026, 1, 20, 0, 0, tzinfo=datetime.timezone.utc)
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [0, 2, 3, 1, 2])
        first = interest.collect_feedback(conn, now=now)
        second = interest.collect_feedback(conn, now=now)
        assert first.total_count == 4
        assert len(first.interested) == 2
        assert len(first.read) == 1
        assert len(first.not_interested) == 1
        assert first.feedback_hash == second.feedback_hash

        conn.execute("UPDATE articles SET is_read = 1 WHERE id = 2")
        conn.commit()
        third = interest.collect_feedback(conn, now=now)
        assert third.feedback_hash != first.feedback_hash


def test_monthly_period_cache_reuses_past_months_across_days_and_invalidates_on_change(tmp_path):
    with init_db(tmp_path / "db") as conn:
        rows = [
            ("https://example.com/old", "Old Article", "Old summary", "2026-07-10T00:00:00+00:00", 2, "Rust"),
            ("https://example.com/mid", "Mid Article", "Mid summary", "2026-10-10T00:00:00+00:00", 2, "Python"),
            ("https://example.com/prev", "Prev Article", "Prev summary", "2026-11-10T00:00:00+00:00", 1, "Crypto"),
            ("https://example.com/cur", "Cur Article", "Cur summary", "2026-12-05T00:00:00+00:00", 2, "AI"),
        ]
        for url, title, summary, evaluated_at, status, tag in rows:
            cursor = conn.execute(
                """
                INSERT INTO articles (url, title, summary, model, created_at, evaluated_at, is_read)
                VALUES (?, ?, ?, 'model', ?, ?, ?)
                """,
                (url, title, summary, evaluated_at, evaluated_at, status),
            )
            _attach_tag(conn, int(cursor.lastrowid), tag)
        conn.commit()

        day1 = datetime.datetime(2026, 12, 10, 0, 0, tzinfo=datetime.timezone.utc)
        first = interest.collect_feedback(conn, now=day1)
        assert first.cached_months_used == 0
        assert first.recomputed_months == 4
        cached_months = {
            row[0] for row in conn.execute("SELECT period_month FROM interest_period_cache").fetchall()
        }
        assert cached_months == {"2026-07", "2026-10", "2026-11"}

        # Advancing days within the same month must reuse all 3 past-month caches
        day2 = datetime.datetime(2026, 12, 20, 0, 0, tzinfo=datetime.timezone.utc)
        second = interest.collect_feedback(conn, now=day2)
        assert second.cached_months_used == 3
        assert second.recomputed_months == 1

        # Verify month-age decay weights on tag scores (AI=2.0*1.0, Python=2.0*0.4, Rust=2.0*0.2, Crypto=-2.0*0.7)
        pos_map = dict(second.positive_tags)
        neg_map = dict(second.negative_tags)
        assert pos_map["AI"] == pytest.approx(2.0)
        assert pos_map["Python"] == pytest.approx(0.8)
        assert pos_map["Rust"] == pytest.approx(0.4)
        assert neg_map["Crypto"] == pytest.approx(-1.4)
        assert [item.title for item in second.recent_interested] == ["Cur Article"]
        assert [item.title for item in second.mid_interested] == ["Mid Article"]

        # Mutating an article in 2026-11 invalidates only 2026-11 cache
        conn.execute("UPDATE articles SET is_read = 2 WHERE url = 'https://example.com/prev'")
        conn.commit()
        third = interest.collect_feedback(conn, now=day2)
        assert third.cached_months_used == 2
        assert third.recomputed_months == 2


def test_needs_profile_refresh_cold_start_and_debouncing(tmp_path):
    t0 = datetime.datetime(2026, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [2, 3, 1, 2])  # 4 < MIN_FEEDBACK_FOR_FILTERING (5)
        assert not interest.has_sufficient_feedback(conn)
        assert not interest.needs_profile_refresh(conn, now=t0)

        conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES ('https://example.com/5', 'T5', 'S5', 'model', '2026-01-05', 2)"
        )
        conn.commit()
        assert interest.has_sufficient_feedback(conn)
        assert interest.needs_profile_refresh(conn, now=t0)

        snapshot = interest.collect_feedback(conn, now=t0)
        interest.save_interest_profile(
            conn,
            "AI と Python に関心",
            snapshot.feedback_hash,
            snapshot.total_count,
            updated_at=t0.isoformat(timespec="seconds"),
        )
        assert not interest.needs_profile_refresh(conn, now=t0)

        # Single change within 24h is debounced
        conn.execute("UPDATE articles SET is_read = 3 WHERE url = 'https://example.com/5'")
        conn.commit()
        assert not interest.needs_profile_refresh(conn, now=t0 + datetime.timedelta(hours=2))

        # Same single change after 24h triggers refresh
        assert interest.needs_profile_refresh(conn, now=t0 + datetime.timedelta(hours=24))

        # Adding 3 new evaluations within 24h triggers refresh via count delta
        for idx in (6, 7, 8):
            conn.execute(
                "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES (?, ?, 'S', 'model', '2026-01-09', 2)",
                (f"https://example.com/{idx}", f"T{idx}"),
            )
        conn.commit()
        assert interest.needs_profile_refresh(conn, now=t0 + datetime.timedelta(hours=1))


def test_generate_interest_profile_includes_all_feedback_groups_and_tags(tmp_path, monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "Python と分散システムに強い関心がある。"}

    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["prompt"] = json["prompt"]
        return FakeResponse()

    monkeypatch.setattr(interest.requests, "post", fake_post)
    now = datetime.datetime(2026, 3, 15, 0, 0, tzinfo=datetime.timezone.utc)
    with init_db(tmp_path / "db") as conn:
        cursor1 = conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, evaluated_at, is_read) VALUES ('https://example.com/1', 'Title 1', 'Summary 1', 'm', '2026-03-01', '2026-03-01', 2)"
        )
        _attach_tag(conn, int(cursor1.lastrowid), "Python")
        conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, evaluated_at, is_read) VALUES ('https://example.com/2', 'Title 2', 'Summary 2', 'm', '2026-03-02', '2026-03-02', 3)"
        )
        cursor3 = conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, evaluated_at, is_read) VALUES ('https://example.com/3', 'Title 3', 'Summary 3', 'm', '2026-01-03', '2026-01-03', 1)"
        )
        _attach_tag(conn, int(cursor3.lastrowid), "Ads")
        conn.commit()
        snapshot = interest.collect_feedback(conn, now=now)
    profile = interest.generate_interest_profile(snapshot)
    assert profile == "Python と分散システムに強い関心がある。"
    assert "Title 1" in captured["prompt"]
    assert "Title 2" in captured["prompt"]
    assert "Title 3" in captured["prompt"]
    assert "Python" in captured["prompt"]
    assert "Ads" in captured["prompt"]
    assert "【中期（2〜3ヶ月前・中程度の重み）】" in captured["prompt"]


def test_refresh_interest_profile_skips_when_debounced_and_regenerates_on_threshold_or_force(tmp_path, monkeypatch):
    calls = []

    def fake_generate(snapshot, *, ollama_url=None, model_name=None):
        calls.append(snapshot.total_count)
        return f"profile-{len(calls)}"

    monkeypatch.setattr(interest, "generate_interest_profile", fake_generate)
    t0 = datetime.datetime(2026, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [2, 2, 3, 3, 1])
        first = interest.refresh_interest_profile(conn, now=t0)
        assert first is not None
        assert first["profile"] == "profile-1"
        assert first["regenerated"] is True

        second = interest.refresh_interest_profile(conn, now=t0)
        assert second is not None
        assert second["profile"] == "profile-1"
        assert second["regenerated"] is False
        assert len(calls) == 1

        # 1 new evaluation within 24h is debounced
        conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES ('https://example.com/6', 'T6', 'S6', 'model', '2026-01-06', 2)"
        )
        conn.commit()
        debounced = interest.refresh_interest_profile(conn, now=t0 + datetime.timedelta(hours=1))
        assert debounced is not None
        assert debounced["regenerated"] is False
        assert len(calls) == 1

        # Forced refresh runs immediately
        forced = interest.refresh_interest_profile(conn, force=True, now=t0 + datetime.timedelta(hours=1))
        assert forced is not None
        assert forced["profile"] == "profile-2"
        assert forced["regenerated"] is True
        assert len(calls) == 2

        # Adding 3 more evaluations triggers automatic refresh
        for idx in (7, 8, 9):
            conn.execute(
                "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES (?, ?, 'S', 'model', '2026-01-07', 2)",
                (f"https://example.com/{idx}", f"T{idx}"),
            )
        conn.commit()
        third = interest.refresh_interest_profile(conn, now=t0 + datetime.timedelta(hours=2))
        assert third is not None
        assert third["profile"] == "profile-3"
        assert third["regenerated"] is True
        assert len(calls) == 3


def test_refresh_interest_profile_force_raises_without_feedback(tmp_path):
    with init_db(tmp_path / "db") as conn:
        assert interest.refresh_interest_profile(conn) is None
        with pytest.raises(ValueError):
            interest.refresh_interest_profile(conn, force=True)


def test_score_article_parses_clamps_includes_rubric_and_rejects_invalid_responses(monkeypatch):
    captured = {}

    def fake_post(url, json, timeout):
        captured["prompt"] = json["prompt"]
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"response": '{"score": 82}'})

    monkeypatch.setattr(interest.requests, "post", fake_post)
    assert interest.score_article("AI に興味", "LLM article", "summary") == 82
    for band in ("80〜100", "60〜79", "40〜59", "20〜39", "0〜19"):
        assert band in captured["prompt"]

    monkeypatch.setattr(
        interest.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"response": '{"score": 150}'}),
    )
    assert interest.score_article("AI に興味", "LLM article") == 100

    monkeypatch.setattr(
        interest.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"response": '{"score": "bad"}'}),
    )
    with pytest.raises(ValueError):
        interest.score_article("AI に興味", "LLM article")
