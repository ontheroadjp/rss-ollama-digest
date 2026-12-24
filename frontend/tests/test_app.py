import sqlite3

import pytest

import app as browser
import services
from fastapi.testclient import TestClient
from database import init_db
from jobs import enqueue
from activity import record


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "summaries.db"
    monkeypatch.setattr(browser, "DB_PATH", database)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, url TEXT, title TEXT, summary TEXT, model TEXT, published_at TEXT, created_at TEXT)")
        connection.executemany(
            "INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(i, "https://example.com/" + str(i), "記事 " + str(i), "要約 100%", "model", None, f"2026-01-{i:02}") for i in range(1, 23)],
        )
    init_db(database).close()
    with TestClient(browser.create_app(database, run_executor=False)) as test_client:
        yield test_client


def test_search_pagination_and_escaping(client):
    first = client.get("/?q=100%25")
    assert first.status_code == 200
    assert "22 件の記事" in first.text
    assert "次へ" in first.text
    assert "記事 22" in first.text
    second = client.get("/?q=100%25&page=2")
    assert "記事 1" in second.text
    assert "前へ" in second.text
    assert "0 件の記事" in client.get("/?q=missing").text


def test_run_stop_control_and_database_size(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        run_id = enqueue(connection)
        connection.execute("UPDATE retrieval_jobs SET status='running'")
    page = client.get('/feeds?tab=feeds')
    assert 'class="stop-button"' in page.text
    assert '中止' in page.text
    assert 'DB容量:' in client.get('/feeds?tab=basic').text
    client.post(f'/admin/retrievals/{run_id}/stop')
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT status FROM retrieval_jobs WHERE id = ?', (run_id,)).fetchone()[0] == 'stopping'
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO retrieval_jobs(status) VALUES ('queued')")


def test_missing_database_is_not_created(tmp_path, monkeypatch):
    path = tmp_path / "missing.db"
    monkeypatch.setattr(browser, "DB_PATH", path)
    response = TestClient(browser.create_app(path, run_executor=False)).get("/")
    assert response.status_code == 503
    assert not path.exists()


def test_unsafe_links_are_not_rendered(client, monkeypatch):
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("UPDATE articles SET url = 'javascript:alert(1)' WHERE id = 22")
    assert 'href="javascript:' not in client.get("/").text


def test_feed_registration_deletion_and_validation(client, monkeypatch):
    assert '管理画面' in client.get('/').text
    assert 'フィードは登録されていません' in client.get('/feeds?tab=feeds').text
    assert '入力してください' in client.post('/admin/feeds', data={'url': 'file:///etc/passwd'}, follow_redirects=True).text
    monkeypatch.setattr(services.requests, 'get', lambda *args, **kwargs: FakeResponse(b'<?xml version="1.0"?><rss version="2.0"><channel><title>Example feed</title><link>https://example.com</link><description>News</description></channel></rss>'))
    url = 'https://example.com/rss'
    registered = client.post('/admin/feeds', data={'url': url}, follow_redirects=True).text
    assert url in registered
    assert 'Example feed' in registered
    assert '登録済み' in client.post('/admin/feeds', data={'url': url}, follow_redirects=True).text
    with sqlite3.connect(browser.DB_PATH) as connection:
        feed_id = connection.execute('SELECT id FROM feeds WHERE url = ?', (url,)).fetchone()[0]
    assert url not in client.post(f'/admin/feeds/{feed_id}/delete', follow_redirects=True).text


class FakeResponse:
    def __init__(self, body, status_error=None):
        self.body = body
        self.status_error = status_error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        if self.status_error:
            raise self.status_error

    def iter_content(self, chunk_size):
        yield self.body


@pytest.mark.parametrize('response', [
    FakeResponse(b'<html><title>Not a feed</title></html>'),
    FakeResponse(b'<rss><broken>'),
    FakeResponse(b'', services.requests.HTTPError('404')),
    FakeResponse(b'<rss version="2.0"><channel></channel></rss>'),
])
def test_feed_registration_rejects_invalid_responses(client, monkeypatch, response):
    monkeypatch.setattr(services.requests, 'get', lambda *args, **kwargs: response)
    result = client.post('/admin/feeds', data={'url': 'https://example.com/bad'}, follow_redirects=True)
    assert 'フィードを取得または解析できません' in result.text
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute("SELECT COUNT(*) FROM feeds WHERE url = 'https://example.com/bad'").fetchone()[0] == 0


def test_feed_registration_rejects_connection_error(client, monkeypatch):
    def fail(*args, **kwargs):
        raise services.requests.Timeout('timeout')
    monkeypatch.setattr(services.requests, 'get', fail)
    assert 'フィードを取得または解析できません' in client.post('/admin/feeds', data={'url': 'https://example.com/timeout'}, follow_redirects=True).text


def test_run_prevents_duplicate(client):
    assert '開始待ち' in client.post('/admin/retrievals', follow_redirects=True).text
    assert '既に実行中' in client.post('/admin/retrievals', follow_redirects=True).text


def test_deleted_feed_is_not_recreated(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        connection.execute('DELETE FROM feeds')
    assert 'フィードは登録されていません' in client.get('/feeds?tab=feeds').text


def test_run_progress_is_ephemeral(client, monkeypatch):
    client.post('/admin/retrievals')
    client.app.state.executor.progress.start(1)
    client.app.state.executor.progress.update(phase='<script>progress</script>')
    response = client.get('/api/retrievals/progress')
    assert response.json()['progress']['phase'] == '<script>progress</script>'
    assert not response.json()['available']
    assert 'progress.js' in client.get('/feeds?tab=feeds').text


def test_feed_settings_and_validation(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        feed_id = connection.execute('SELECT id FROM feeds').fetchone()[0]
    path = f'/admin/feeds/{feed_id}/settings'
    response = client.post(path, data={'title': 'ニュース', 'article_limit': '3'}, follow_redirects=True)
    assert 'ニュース' in response.text
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT title, article_limit FROM feeds').fetchone() == ('ニュース', 3)
    assert '整数を入力' in client.post(path, data={'article_limit': '-1'}, follow_redirects=True).text
    client.post(path, data={'title': '', 'article_limit': ''})
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT title, article_limit FROM feeds').fetchone() == ('', None)


def test_article_order_uses_publication_time_and_shows_feed(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url, title) VALUES ('https://example.com/rss', 'Feed & News')")
        feed_url = connection.execute('SELECT url FROM feeds').fetchone()[0]
        connection.execute("UPDATE articles SET published_at = 'Fri, 13 Nov 2026 04:00:00 GMT', feed_url = ? WHERE id = 1", (feed_url,))
        connection.execute("UPDATE articles SET published_at = '2026-11-13T15:00:00+09:00' WHERE id = 2")
        connection.execute("UPDATE articles SET published_at = 'invalid date' WHERE id = 22")
    text = client.get('/').text
    assert text.index('記事 2 ↗') < text.index('記事 1 ↗') < text.index('記事 22 ↗')
    assert 'Feed &amp; News' in text
    assert '2026/11/13 13:00:00 JST' in text
    assert 'invalid date' in text


def test_timezone_setting_changes_display_without_changing_stored_rss_date(client):
    basic = client.get('/feeds?tab=basic').text
    assert '基本設定' in basic
    assert 'value="Asia/Tokyo" selected' in basic
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("UPDATE articles SET published_at = 'Fri, 13 Nov 2026 08:40:24 GMT' WHERE id = 22")
    assert '2026/11/13 17:40:24 JST' in client.get('/').text
    client.post('/admin/settings/timezone', data={'timezone': 'America/New_York'})
    assert '2026/11/13 03:40:24 EST' in client.get('/').text
    assert 'value="America/New_York" selected' in client.get('/feeds?tab=basic').text
    assert '有効なタイムゾーン' in client.post('/admin/settings/timezone', data={'timezone': '../invalid'}, follow_redirects=True).text
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT published_at FROM articles WHERE id = 22').fetchone()[0] == 'Fri, 13 Nov 2026 08:40:24 GMT'
        assert connection.execute("SELECT value FROM settings WHERE key = 'timezone'").fetchone()[0] == 'America/New_York'


def test_feed_name_falls_back_after_deletion(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("UPDATE articles SET feed_url = 'https://deleted.test/rss', feed_title = '旧フィード' WHERE id = 22")
    assert '旧フィード' in client.get('/').text


def test_filter_by_feed_combines_with_search_and_pagination(client):
    client.get('/feeds?tab=feeds')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url) VALUES ('https://example.com/rss')")
        feed_id, feed_url = connection.execute('SELECT id, url FROM feeds').fetchone()
        connection.execute("UPDATE feeds SET title = '主要ニュース'")
        connection.execute('UPDATE articles SET feed_url = ? WHERE id <= 21', (feed_url,))
    page = client.get(f'/?feed={feed_id}&q=100%25')
    assert '21 件の記事' in page.text
    assert '記事 22 ↗' not in page.text
    assert f'value="{feed_id}" selected' in page.text
    assert f'feed={feed_id}' in page.text
    assert '記事 1 ↗' in client.get(f'/?feed={feed_id}&q=100%25&page=2').text
    assert '0 件の記事' in client.get(f'/?feed={feed_id}&q=missing').text
    assert '22 件の記事' in client.get('/').text


def test_read_status_and_tag_filter(client):
    client.get('/')
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.executemany('INSERT INTO tags(name) VALUES (?)', [('頻出',), ('少数',)])
        connection.executemany('INSERT INTO article_tags VALUES (?, ?)', [(22, 1), (21, 1), (22, 2)])
    page = client.get('/').text
    assert page.index('頻出 (2)') < page.index('少数 (1)')
    assert '>興味あり</button>' in page
    assert '>興味なし</button>' in page
    assert '>既読</button>' in page
    assert '>未読</option>' in page
    assert "fetch(`/api/articles/" in page
    assert 'setTimeout(updateResults, 350)' in page
    assert "if (tag) tag.remove()" in page
    assert '2 件の記事' in client.get('/?tag=1').text
    client.post('/articles/22/read', data={'is_read': '1'})
    assert '記事 22 ↗' not in client.get('/').text
    read_page = client.get('/?status=all&tag=1').text
    assert '記事 22 ↗' in read_page
    assert 'aria-pressed="true">興味なし</button>' in read_page
    assert client.put('/api/articles/22/state', json={'is_read': 2}).json() == {'ok': True}
    assert '記事 22 ↗' in client.get('/?status=2').text
    assert '記事 22 ↗' not in client.get('/?status=1').text
    assert client.put('/api/articles/22/state', json={'is_read': 3}).json() == {'ok': True}
    assert '記事 22 ↗' in client.get('/?status=3').text
    assert '記事 22 ↗' not in client.get('/?status=2').text
    assert client.post('/articles/22/read', data={'is_read': '9'}, headers={'Accept': 'application/json'}).status_code == 400
    assert client.post('/articles/999/read', data={'is_read': '1'}, headers={'Accept': 'application/json'}).status_code == 404


def test_legacy_tags_migrate_once(client):
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute('ALTER TABLE articles ADD COLUMN tags TEXT')
        connection.execute('UPDATE articles SET tags = ? WHERE id = 22', ('["共通", "共通", "技術"]',))
    init_db(browser.DB_PATH).close()
    assert client.get('/').status_code == 200
    assert client.get('/').status_code == 200
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert 'tags' not in [row[1] for row in connection.execute('PRAGMA table_info(articles)')]
        assert connection.execute('SELECT COUNT(*) FROM article_tags').fetchone()[0] == 2


def test_default_tab_schedule_and_last_success(client):
    page = client.get('/feeds').text
    assert '基本設定</a>' in page and 'RSS フィードの自動取得' in page
    assert 'まだ正常に完了した取得はありません' in page
    assert '次回の更新予定時刻: 自動取得は無効です' in page
    assert 'RSS フィードの登録' in client.get('/feeds?tab=feeds').text
    assert '取得間隔' in client.post('/admin/settings/schedule', data={'mode': 'interval', 'interval': '0'}, follow_redirects=True).text
    client.post('/admin/settings/schedule', data={'mode': 'interval', 'interval': '30'})
    with sqlite3.connect(browser.DB_PATH) as connection:
        settings = dict(connection.execute('SELECT key, value FROM settings'))
        assert settings['schedule_mode'] == 'interval' and settings['schedule_interval'] == '30'
        assert services.display_timestamp(settings['schedule_next'], services.ZoneInfo('Asia/Tokyo')) in client.get('/feeds').text
        record(connection, 'manual', 'completed', '完了', occurred_at='2026-11-13 08:40:24')
        record(connection, 'manual', 'failed', '失敗', occurred_at='2026-11-14 08:40:24')
    assert '2026/11/13 17:40:24 JST' in client.get('/feeds').text
    assert '有効な定時刻' in client.post('/admin/settings/schedule', data={'mode': 'daily', 'daily_time': '99:00'}, follow_redirects=True).text
    client.post('/admin/settings/schedule', data={'mode': 'daily', 'daily_time': '09:30'})
    assert 'value="09:30"' in client.get('/feeds').text
    client.post('/admin/settings/schedule', data={'mode': 'disabled'})
    assert 'value="disabled" checked' in client.get('/feeds').text


def test_logs_show_settings_and_both_origins(client):
    client.post('/admin/settings/schedule', data={'mode': 'daily', 'daily_time': '09:00'})
    client.post('/admin/settings/schedule', data={'mode': 'disabled'})
    with sqlite3.connect(browser.DB_PATH) as connection:
        record(connection, 'automatic', 'completed', '自動完了', duration_ms=1234, details={'saved': 3, 'fetched': 10})
        record(connection, 'manual', 'completed', '手動完了')
    page = client.get('/feeds?tab=logs').text
    assert '自動取得が毎日 09:00（Asia/Tokyo）に設定されました。' in page
    assert '自動完了' in page and '手動完了' in page
    assert '要約: 3 件' in page and '1.2 秒' in page
    assert '自動完了' not in client.get('/feeds').text
    assert '手動完了' not in client.get('/feeds?tab=logs&category=automatic').text


def test_noop_settings_are_not_logged(client):
    client.post('/admin/settings/timezone', data={'timezone': 'Asia/Tokyo'})
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT COUNT(*) FROM activity_logs').fetchone()[0] == 0
    client.post('/admin/settings/timezone', data={'timezone': 'UTC'})
    client.post('/admin/settings/timezone', data={'timezone': 'UTC'})
    with sqlite3.connect(browser.DB_PATH) as connection:
        assert connection.execute('SELECT COUNT(*) FROM activity_logs').fetchone()[0] == 1


def test_admin_interest_settings_ui_and_regeneration(client, monkeypatch):
    page = client.get('/admin?tab=basic').text
    assert '興味フィルタリング設定' in page
    assert '興味プロファイルを再生成' in page

    updated = client.post(
        '/admin/settings/interest',
        data={'enabled': 'true', 'threshold': '70', 'profile': '手動編集プロファイル'},
        follow_redirects=True,
    ).text
    assert '手動編集プロファイル' in updated
    assert 'value="70"' in updated

    # Unchecked checkbox submits without 'enabled' -> disables filtering
    disabled = client.post(
        '/admin/settings/interest',
        data={'threshold': '70', 'profile': '手動編集プロファイル'},
        follow_redirects=True,
    ).text
    assert 'name="enabled" value="true" checked' not in disabled

    # Invalid threshold redirects with error message
    err_page = client.post(
        '/admin/settings/interest',
        data={'enabled': 'true', 'threshold': '150'},
        follow_redirects=True,
    ).text
    assert '0〜100' in err_page

    # Regeneration with evaluated article succeeds
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute('UPDATE articles SET is_read = 2 WHERE id = 1')
    monkeypatch.setattr(services.interest, 'generate_interest_profile', lambda snapshot, **kw: '再生成プロファイル')
    regen_page = client.post('/admin/settings/interest/regenerate', follow_redirects=True).text
    assert '再生成プロファイル' in regen_page


def test_reader_excludes_skipped_articles(client):
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("UPDATE articles SET is_skipped = 1 WHERE id = 22")
    page = client.get('/?q=100%25').text
    assert '21 件の記事' in page
    assert '記事 22' not in page


def test_sort_selector_score_display_and_persistence(client):
    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url, title) VALUES ('https://example.test/rss', '主要ニュース')")
        feed_id, feed_url = connection.execute('SELECT id, url FROM feeds').fetchone()
        connection.execute('UPDATE articles SET feed_url = ?', (feed_url,))
        connection.execute('UPDATE articles SET relevance_score = 95 WHERE id = 1')
        connection.execute('UPDATE articles SET relevance_score = 0 WHERE id = 2')
        connection.execute("INSERT INTO tags(name) VALUES ('技術')")
        tag_id = connection.execute("SELECT id FROM tags WHERE name = '技術'").fetchone()[0]
        connection.execute('INSERT INTO article_tags VALUES (1, ?)', (tag_id,))

    page = client.get(f'/?sort=score&q=100%25&feed={feed_id}&status=0').text
    assert 'value="score" selected' in page
    assert "select[name=\"sort\"]" in page
    assert page.index('記事 1 ↗') < page.index('記事 2 ↗') < page.index('記事 22 ↗')
    assert 'おすすめ度 95' in page
    assert 'おすすめ度 0' in page
    assert 'おすすめ度 未採点' in page
    assert page.count('class="score-badge"') == 2
    assert page.count('class="score-badge score-badge-unscored"') == 18
    assert f'sort=score&amp;tag={tag_id}' in page
    assert 'sort=score&amp;page=2' in page
    assert '<input type="hidden" name="sort" value="score">' in page

    page2 = client.get(f'/?sort=score&q=100%25&feed={feed_id}&status=0&page=2').text
    assert 'sort=score&amp;page=1' in page2
    assert '記事 3 ↗' in page2

    tag_filtered = client.get(f'/?sort=score&q=100%25&feed={feed_id}&status=0&tag={tag_id}').text
    assert '1 件の記事' in tag_filtered
    assert 'sort=score">すべてのタグ</a>' in tag_filtered

    combined_page = client.get('/?sort=newest_score').text
    assert 'value="newest_score" selected' in combined_page

    redirect = client.post(
        '/articles/1/read',
        data={'is_read': '3', 'q': '100%', 'feed': str(feed_id), 'tag': '', 'status': '0', 'sort': 'newest_score', 'page': '1'},
        follow_redirects=False,
    )
    assert redirect.status_code == 303
    assert 'sort=newest_score' in redirect.headers['location']


def test_skipped_page_navigation_listing_and_form_actions(client, monkeypatch):
    import summarize

    reader_home = client.get('/').text
    assert 'class="settings-tabs"' in reader_home
    assert 'tab=skipped' in reader_home
    assert 'スキップ済み記事' in reader_home
    assert 'tab=skipped' in client.get('/admin').text

    redirect = client.get('/skipped?status=1', follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers['location'] == '/?tab=skipped&status=1'

    with sqlite3.connect(browser.DB_PATH) as connection:
        connection.execute("INSERT INTO feeds (url, title) VALUES ('https://example.test/rss', 'Tech Feed')")
        connection.execute(
            """UPDATE articles
               SET is_skipped = 1, summary = '', relevance_score = 22, feed_url = 'https://example.test/rss', feed_title = 'Tech Feed'
               WHERE id = 22"""
        )
        connection.execute(
            """UPDATE articles
               SET is_skipped = 1, summary = '', relevance_score = 18, url = 'javascript:alert(1)'
               WHERE id = 21"""
        )

    page = client.get('/?tab=skipped').text
    assert '2 件のスキップ済み記事' in page
    assert '記事 22 ↗' in page
    assert 'おすすめ度 22' in page
    assert 'Tech Feed' in page
    assert 'href="javascript:' not in page
    assert '興味なし' in page and '既読' in page and '興味あり（要約する）' in page

    # Form submission: mark id=21 as not interested (no summarization)
    monkeypatch.setattr(summarize, 'fetch_and_summarize_article', lambda *args, **kwargs: pytest.fail('must not summarize'))
    mark_response = client.post('/skipped/21/state', data={'is_read': '1', 'feed': '', 'status': '0', 'page': '1'}, follow_redirects=False)
    assert mark_response.status_code == 303
    assert 'tab=skipped' in mark_response.headers['location']
    after_mark = client.get(mark_response.headers['location']).text
    assert '1 件のスキップ済み記事' in after_mark
    assert '記事 21' not in after_mark

    # Form submission: promote id=22 as interested
    monkeypatch.setattr(
        summarize,
        'fetch_and_summarize_article',
        lambda url, title, *, enabled=True: {'body': '本文' * 120, 'summary': '救済された要約', 'tags': ['昇格'], 'model': 'qwen3.5:4b'},
    )
    after_promote = client.post('/skipped/22/state', data={'is_read': '2', 'feed': '', 'status': '0', 'page': '1'}, follow_redirects=True).text
    assert '0 件のスキップ済み記事' in after_promote
    reader_interested = client.get('/?status=2').text
    assert '記事 22 ↗' in reader_interested
    assert '救済された要約' in reader_interested


def test_skipped_page_missing_database_returns_503(tmp_path, monkeypatch):
    path = tmp_path / 'missing.db'
    monkeypatch.setattr(browser, 'DB_PATH', path)
    app_client = TestClient(browser.create_app(path, run_executor=False))
    assert app_client.get('/?tab=skipped').status_code == 503
    assert app_client.get('/skipped').status_code == 503
    assert not path.exists()


def test_interest_settings_form_layout_and_styles(client):
    admin_page = client.get('/admin?tab=basic').text
    assert 'id="interest-profile" name="profile" rows="10"' in admin_page
    css = client.get('/static/style.css').text
    assert '.interest-settings input { flex: none;' in css
    assert '.interest-settings textarea {' in css and 'min-height: 14rem;' in css
    assert '.score-badge-unscored {' in css


def test_summary_switch(client):
    assert 'AI要約を有効にする' in client.get('/admin?tab=basic').text
    client.post('/admin/settings/summary')
    assert client.get('/api/settings').json()['summary_enabled'] == 'false'
    client.post('/admin/settings/summary', data={'summary_enabled': 'true'})
    assert client.get('/api/settings').json()['summary_enabled'] == 'true'
