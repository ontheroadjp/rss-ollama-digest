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


def test_collect_feedback_groups_signals_and_hashes_deterministically(tmp_path):
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [0, 2, 3, 1, 2])
        first = interest.collect_feedback(conn)
        second = interest.collect_feedback(conn)
        assert first.total_count == 4
        assert len(first.interested) == 2
        assert len(first.read) == 1
        assert len(first.not_interested) == 1
        assert first.feedback_hash == second.feedback_hash

        conn.execute("UPDATE articles SET is_read = 1 WHERE id = 2")
        conn.commit()
        third = interest.collect_feedback(conn)
        assert third.feedback_hash != first.feedback_hash


def test_needs_profile_refresh_cold_start_and_change_detection(tmp_path):
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [2, 3, 1, 2])  # 4 < MIN_FEEDBACK_FOR_FILTERING (5)
        assert not interest.has_sufficient_feedback(conn)
        assert not interest.needs_profile_refresh(conn)

        conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES ('https://example.com/5', 'T5', 'S5', 'model', '2026-01-05', 2)"
        )
        conn.commit()
        assert interest.has_sufficient_feedback(conn)
        assert interest.needs_profile_refresh(conn)

        snapshot = interest.collect_feedback(conn)
        interest.save_interest_profile(conn, "AI と Python に関心", snapshot.feedback_hash, snapshot.total_count)
        assert not interest.needs_profile_refresh(conn)

        conn.execute("UPDATE articles SET is_read = 3 WHERE url = 'https://example.com/5'")
        conn.commit()
        assert interest.needs_profile_refresh(conn)


def test_generate_interest_profile_includes_all_feedback_groups(tmp_path, monkeypatch):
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
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [2, 3, 1])
        snapshot = interest.collect_feedback(conn)
    profile = interest.generate_interest_profile(snapshot)
    assert profile == "Python と分散システムに強い関心がある。"
    assert "Title 1" in captured["prompt"]
    assert "Title 2" in captured["prompt"]
    assert "Title 3" in captured["prompt"]


def test_refresh_interest_profile_skips_when_unchanged_and_regenerates_on_change_or_force(tmp_path, monkeypatch):
    calls = []

    def fake_generate(snapshot, *, ollama_url=None, model_name=None):
        calls.append(snapshot.total_count)
        return f"profile-{len(calls)}"

    monkeypatch.setattr(interest, "generate_interest_profile", fake_generate)
    with init_db(tmp_path / "db") as conn:
        _seed_articles(conn, [2, 2, 3, 3, 1])
        first = interest.refresh_interest_profile(conn)
        assert first is not None
        assert first["profile"] == "profile-1"
        assert first["regenerated"] is True

        second = interest.refresh_interest_profile(conn)
        assert second is not None
        assert second["profile"] == "profile-1"
        assert second["regenerated"] is False
        assert len(calls) == 1

        forced = interest.refresh_interest_profile(conn, force=True)
        assert forced is not None
        assert forced["profile"] == "profile-2"
        assert forced["regenerated"] is True
        assert len(calls) == 2

        conn.execute(
            "INSERT INTO articles (url, title, summary, model, created_at, is_read) VALUES ('https://example.com/6', 'T6', 'S6', 'model', '2026-01-06', 2)"
        )
        conn.commit()
        third = interest.refresh_interest_profile(conn)
        assert third is not None
        assert third["profile"] == "profile-3"
        assert third["regenerated"] is True
        assert len(calls) == 3


def test_refresh_interest_profile_force_raises_without_feedback(tmp_path):
    with init_db(tmp_path / "db") as conn:
        assert interest.refresh_interest_profile(conn) is None
        with pytest.raises(ValueError):
            interest.refresh_interest_profile(conn, force=True)


def test_score_article_parses_clamps_and_rejects_invalid_responses(monkeypatch):
    monkeypatch.setattr(
        interest.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"response": '{"score": 82}'}),
    )
    assert interest.score_article("AI に興味", "LLM article", "summary") == 82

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
