import sqlite3
import sys
from types import SimpleNamespace

import summarize
import pytest
from database import init_db
from jobs import enqueue
from worker import process_next
from progress import Progress

def queue_cli_options(path):
    options = {'ignore_history': '--ignore-history' in sys.argv}
    if '-n' in sys.argv:
        options['limit'] = int(sys.argv[sys.argv.index('-n')+1])
    with init_db(path) as connection:
        enqueue(connection, options=options)


real_generate_tags = summarize.generate_tags


@pytest.fixture(autouse=True)
def mock_tags(monkeypatch):
    monkeypatch.setattr(summarize, 'generate_tags', lambda title, summary: ['技術'])
    monkeypatch.setattr(summarize.requests, 'get', lambda url, **kw: SimpleNamespace(content=url, text='html', raise_for_status=lambda: None))


def test_existing_database_migrates_once(tmp_path):
    path = tmp_path / 'articles.db'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE articles (id INTEGER PRIMARY KEY, url TEXT)')
        connection.execute("INSERT INTO articles VALUES (1, 'https://example.com')")
    with init_db(path) as connection:
        assert connection.execute('SELECT url FROM articles').fetchone()[0] == 'https://example.com'
        assert connection.execute('SELECT COUNT(*) FROM feeds').fetchone()[0] == 0
    with init_db(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM feeds').fetchone()[0] == 0


def test_saved_article_has_utc_timestamp_and_preserves_publication_date(tmp_path):
    with init_db(tmp_path / 'articles.db') as connection:
        published = 'Fri, 13 Nov 2026 08:40:24 GMT'
        summarize.save_article_to_db(connection, 'article', 'Title', 'Summary', 'model', published, 'feed', 'Feed')
        saved, created = connection.execute('SELECT published_at, created_at FROM articles').fetchone()
        assert saved == published
        assert created.endswith('+00:00')


def test_multiple_feeds_have_independent_limits(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute('DELETE FROM feeds')
        connection.executemany('INSERT INTO feeds(url) VALUES (?)', [('https://a.test/rss',), ('https://b.test/rss',)])
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))
    monkeypatch.setattr(sys, 'argv', ['summarize.py', '-n', '1'])
    fetched = []
    def parse(url):
        fetched.append(url)
        return SimpleNamespace(feed={'title': 'Feed title'}, entries=[{'link': url + '/article', 'title': url}, {'link': url + '/second', 'title': url}], get=lambda key: False)
    monkeypatch.setattr(summarize.feedparser, 'parse', parse)
    monkeypatch.setattr(summarize.trafilatura, 'fetch_url', lambda url: 'html')
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: 'summary')
    queue_cli_options(path)
    process_next(path, Progress())
    assert len(fetched) == 2
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM articles').fetchone()[0] == 2
        assert connection.execute('SELECT url FROM articles ORDER BY url').fetchall() == [('https://a.test/rss/article',), ('https://b.test/rss/article',)]


def test_web_run_records_progress(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        run_id = enqueue(connection)
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))

    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(feed={}, entries=[], get=lambda key: False))
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT event FROM activity_logs ORDER BY id").fetchall() == [('accepted',), ('started',), ('completed',)]
        assert connection.execute('SELECT status FROM retrieval_jobs WHERE id = ?', (run_id,)).fetchone()[0] == 'completed'


def test_default_has_no_article_limit(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))
    monkeypatch.setattr(sys, 'argv', ['summarize.py'])
    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={}, entries=[{'link': f'https://example.com/{i}', 'title': str(i)} for i in range(7)],
        get=lambda key: False,
    ))
    monkeypatch.setattr(summarize.trafilatura, 'fetch_url', lambda url: 'html')
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: 'summary')
    queue_cli_options(path)
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM articles').fetchone()[0] == 7


def test_configured_limits_and_cli_override(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute('DELETE FROM feeds')
        connection.executemany('INSERT INTO feeds(url, title, article_limit) VALUES (?, ?, ?)', [
            ('https://a.test', '', 1), ('https://b.test', 'Custom', 2),
        ])
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))
    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={'title': 'Automatic'}, entries=[{'link': f'{url}/{i}', 'title': str(i)} for i in range(3)], get=lambda key: False,
    ))
    monkeypatch.setattr(summarize.trafilatura, 'fetch_url', lambda url: 'html')
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: 'summary')
    monkeypatch.setattr(sys, 'argv', ['summarize.py'])
    queue_cli_options(path)
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM articles').fetchone()[0] == 3
        assert connection.execute('SELECT title FROM feeds ORDER BY id').fetchall() == [('Automatic',), ('Custom',)]
        assert connection.execute("SELECT feed_title FROM articles WHERE url = 'https://a.test/0'").fetchone()[0] == 'Automatic'
        connection.execute('DELETE FROM articles')
    monkeypatch.setattr(sys, 'argv', ['summarize.py', '-n', '3'])
    queue_cli_options(path)
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM articles').fetchone()[0] == 6


def test_existing_articles_are_linked_to_feed_without_resummarizing(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        connection.execute("INSERT INTO articles(url, title, summary, model, created_at) VALUES ('https://example.com/old', 'old', 'saved', 'model', '2026-01-01')")
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))
    monkeypatch.setattr(sys, 'argv', ['summarize.py'])
    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={'title': 'Source'}, entries=[{'link': 'https://example.com/old', 'title': 'old'}], get=lambda key: False,
    ))
    queue_cli_options(path)
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT summary, feed_url, feed_title FROM articles').fetchone() == ('saved', 'https://example.com/rss', 'Source')


def test_body_guid_tags_and_guid_lookup(tmp_path):
    with init_db(tmp_path / 'articles.db') as connection:
        summarize.save_article_to_db(connection, 'url', 'Title', 'Summary', 'model', '', 'feed', 'Feed', body='全文', guid='guid', tags=['技術'])
        assert connection.execute('SELECT body, guid FROM articles').fetchone() == ('全文', 'guid')
        assert connection.execute('SELECT name FROM tags JOIN article_tags ON tags.id = article_tags.tag_id').fetchall() == [('技術',)]
        assert summarize.is_already_processed(connection, 'changed-url', 'feed', 'guid')
        assert not summarize.is_already_processed(connection, 'changed-url', 'other-feed', 'guid')
        connection.execute('UPDATE articles SET is_read = 1')
        summarize.save_article_to_db(connection, 'url', 'Title', 'Summary', 'model', '', 'feed', 'Feed', overwrite=True, tags=['新タグ'])
        assert connection.execute('SELECT is_read FROM articles').fetchone() == (1,)
        assert connection.execute('SELECT name FROM tags JOIN article_tags ON tags.id = article_tags.tag_id').fetchall() == [('新タグ',)]


def test_stop_requested_before_worker_starts(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds(url) VALUES ('feed')")
        run_id = enqueue(connection)
    from jobs import request_stop
    with init_db(path) as connection:
        request_stop(connection, run_id)
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))

    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: pytest.fail('stopped run fetched feed'))
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'stopped'


def test_tags_are_deduplicated_and_limited(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {'response': '{"tags": ["技術", "技術", "AI", "科学", "経済"]}'}

    monkeypatch.setattr(summarize.requests, 'post', lambda *args, **kwargs: Response())
    assert real_generate_tags('title', 'summary') == ['技術', 'AI', '科学']


def test_stop_during_summary_leaves_article_for_next_run(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds(url) VALUES ('feed')")
        run_id = enqueue(connection)
    monkeypatch.setattr(summarize, 'DB_PATH', str(path))

    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(feed={}, entries=[{'link': 'article'}], get=lambda key: False))
    monkeypatch.setattr(summarize.trafilatura, 'fetch_url', lambda url: 'html')
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)

    def stop_during_summary(title, body):
        with sqlite3.connect(path) as connection:
            connection.execute("UPDATE retrieval_jobs SET status = 'stopping' WHERE id = ?", (run_id,))
        return 'summary'

    monkeypatch.setattr(summarize, 'summarize_text', stop_during_summary)
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT count(*) FROM articles').fetchone()[0] == 0
        assert connection.execute('SELECT status FROM retrieval_jobs').fetchone()[0] == 'stopped'


def test_migration_adds_relevance_score_and_is_skipped_idempotently(tmp_path):
    path = tmp_path / 'legacy.db'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE articles (id INTEGER PRIMARY KEY, url TEXT, title TEXT, summary TEXT, model TEXT, published_at TEXT, created_at TEXT)')
        connection.execute("INSERT INTO articles VALUES (1, 'https://example.com/1', 'Old', 'Sum', 'model', NULL, '2026-01-01')")
    with init_db(path) as connection:
        columns = {row[1] for row in connection.execute('PRAGMA table_info(articles)')}
        assert 'relevance_score' in columns
        assert 'is_skipped' in columns
        assert connection.execute('SELECT relevance_score, is_skipped FROM articles WHERE id = 1').fetchone() == (None, 0)
    with init_db(path) as connection:
        assert connection.execute('SELECT relevance_score, is_skipped FROM articles WHERE id = 1').fetchone() == (None, 0)


def _seed_feedback(path, count):
    with init_db(path) as connection:
        for i in range(1, count + 1):
            status = 2 if i % 3 == 1 else 3 if i % 3 == 2 else 1
            connection.execute(
                "INSERT INTO articles(url, title, summary, model, created_at, is_read) VALUES (?, ?, ?, 'model', ?, ?)",
                (f'https://seed.test/{i}', f'Seed {i}', f'Summary {i}', f'2026-01-{i:02d}', status),
            )


def test_retrieval_skips_filtering_during_cold_start(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    _seed_feedback(path, 4)  # below MIN_FEEDBACK_FOR_FILTERING (5)
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds(url) VALUES ('https://example.com/rss')")
        connection.execute("INSERT INTO settings(key, value) VALUES ('interest_filter_enabled', 'true')")
        connection.execute("INSERT INTO settings(key, value) VALUES ('interest_score_threshold', '80')")
        enqueue(connection)

    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={'title': 'Feed'},
        entries=[{'link': 'https://example.com/new', 'title': 'New article', 'summary': 'snippet'}],
        get=lambda key: False,
    ))
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: 'summarized')
    monkeypatch.setattr(summarize, 'score_article', lambda *args, **kwargs: pytest.fail('should not score during cold start'))
    process_next(path, Progress())

    with sqlite3.connect(path) as connection:
        row = connection.execute("SELECT summary, is_skipped, relevance_score FROM articles WHERE url = 'https://example.com/new'").fetchone()
        assert row == ('summarized', 0, None)


def test_retrieval_scores_skips_low_articles_and_does_not_reevaluate_on_next_run(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    _seed_feedback(path, 5)
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds(url) VALUES ('https://example.com/rss')")
        connection.execute("INSERT INTO settings(key, value) VALUES ('interest_filter_enabled', 'true')")
        connection.execute("INSERT INTO settings(key, value) VALUES ('interest_score_threshold', '60')")
        enqueue(connection)

    profile_calls = []
    scored_titles = []
    downloaded_urls = []
    summarized_titles = []

    monkeypatch.setattr(
        summarize.interest,
        'generate_interest_profile',
        lambda snapshot, **kw: profile_calls.append(snapshot.total_count) or 'AI と Python に興味',
    )

    def fake_score(profile, title, rss_summary=''):
        scored_titles.append((profile, title, rss_summary))
        return 85 if 'High' in title else 25

    def fake_get(url, **kw):
        if url != 'https://example.com/rss':
            downloaded_urls.append(url)
        return SimpleNamespace(content=url, text='html', raise_for_status=lambda: None)

    monkeypatch.setattr(summarize, 'score_article', fake_score)
    monkeypatch.setattr(summarize.requests, 'get', fake_get)
    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={'title': 'Feed'},
        entries=[
            {'link': 'https://example.com/high', 'id': 'guid-high', 'title': 'High interest', 'summary': 'AI topic'},
            {'link': 'https://example.com/low', 'id': 'guid-low', 'title': 'Low interest', 'summary': 'Unrelated'},
        ],
        get=lambda key: False,
    ))
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: summarized_titles.append(title) or 'summary')

    process_next(path, Progress())

    assert profile_calls == [5]
    assert len(scored_titles) == 2
    assert downloaded_urls == ['https://example.com/high']
    assert summarized_titles == ['High interest']

    with sqlite3.connect(path) as connection:
        high_row = connection.execute(
            "SELECT summary, is_skipped, relevance_score FROM articles WHERE url = 'https://example.com/high'"
        ).fetchone()
        low_row = connection.execute(
            "SELECT summary, is_skipped, relevance_score, body FROM articles WHERE url = 'https://example.com/low'"
        ).fetchone()
        assert high_row == ('summary', 0, 85)
        assert low_row == ('', 1, 25, None)
        assert summarize.is_already_processed(connection, 'https://example.com/low-moved', 'https://example.com/rss', 'guid-low')

        # Second run with no new evaluations: neither profile refresh nor re-scoring of skipped/saved articles occurs
        enqueue(connection)

    process_next(path, Progress())
    assert profile_calls == [5]
    assert len(scored_titles) == 2


def test_retrieval_continues_without_skipping_when_filtering_disabled(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    _seed_feedback(path, 5)
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds(url) VALUES ('https://example.com/rss')")
        connection.execute("INSERT INTO settings(key, value) VALUES ('interest_filter_enabled', 'false')")
        enqueue(connection)

    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={'title': 'Feed'},
        entries=[{'link': 'https://example.com/a', 'title': 'Article A'}],
        get=lambda key: False,
    ))
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 201)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: 'summary')
    monkeypatch.setattr(summarize, 'score_article', lambda *args, **kwargs: pytest.fail('should not score when disabled'))

    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT summary, is_skipped FROM articles WHERE url = 'https://example.com/a'").fetchone() == ('summary', 0)


def test_fetch_and_summarize_article_returns_summary_and_tags(monkeypatch):
    monkeypatch.setattr(
        summarize.requests,
        'get',
        lambda url, **kw: SimpleNamespace(text='<html>article</html>', raise_for_status=lambda: None),
    )
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 250)
    monkeypatch.setattr(summarize, 'summarize_text', lambda title, body: f'要約:{title}')
    monkeypatch.setattr(summarize, 'generate_tags', lambda title, summary: ['AI', 'Python'])

    result = summarize.fetch_and_summarize_article('https://example.test/post', 'Test Post')
    assert result == {
        'body': 'x' * 250,
        'summary': '要約:Test Post',
        'tags': ['AI', 'Python'],
        'model': summarize.MODEL_NAME,
    }


def test_fetch_and_summarize_article_rejects_short_extraction(monkeypatch):
    monkeypatch.setattr(
        summarize.requests,
        'get',
        lambda url, **kw: SimpleNamespace(text='<html>short</html>', raise_for_status=lambda: None),
    )
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'short')

    with pytest.raises(ValueError, match='抽出'):
        summarize.fetch_and_summarize_article('https://example.test/short', 'Short Post')


def test_summary_disabled_preserves_body(tmp_path, monkeypatch):
    path = tmp_path / 'articles.db'
    with init_db(path) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        connection.execute("INSERT INTO settings VALUES ('summary_enabled','false')")
        summarize.save_article_to_db(connection, "https://example.com/old", "Old", "Summary", "model", "", "feed", "Feed", tags=["AI"])
        enqueue(connection, options={"ignore_history": True})
    monkeypatch.setattr(summarize.feedparser, 'parse', lambda url: SimpleNamespace(
        feed={}, entries=[{"link": "https://example.com/old", "title": "Old"}, {'link': 'https://example.com/post', 'title': 'Post'}], get=lambda key: False))
    monkeypatch.setattr(summarize.trafilatura, 'fetch_url', lambda url: 'html')
    monkeypatch.setattr(summarize.trafilatura, 'extract', lambda *args, **kwargs: 'x' * 250)
    for name in ('summarize_text', 'generate_tags', 'send_notification'):
        monkeypatch.setattr(summarize, name, lambda *args: pytest.fail('unexpected generation or notification'))
    process_next(path, Progress())
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT body, summary, model FROM articles WHERE title="Post"').fetchall() == [('x' * 250, '', '')]
        assert connection.execute("SELECT summary, model, name FROM articles a JOIN article_tags t ON a.id=t.article_id JOIN tags ON tags.id=t.tag_id WHERE title='Old'").fetchone() == ("Summary", "model", "AI")
    monkeypatch.setattr(summarize.requests, 'get', lambda *args, **kw: SimpleNamespace(
        text='html', raise_for_status=lambda: None))
    assert summarize.fetch_and_summarize_article('https://example.com/post', 'Post', enabled=False) == {
        'body': 'x' * 250, 'summary': '', 'model': '', 'tags': []}
