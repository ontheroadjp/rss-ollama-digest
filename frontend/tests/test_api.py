import sqlite3
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import create_app
import services
import summarize
from worker import RetrievalExecutor


@pytest.fixture
def api(tmp_path):
    path = tmp_path / 'db'
    with TestClient(create_app(path, run_executor=False)) as client:
        yield client, path


def test_api_settings_feed_lifecycle_and_logs(api, monkeypatch):
    client, path = api
    monkeypatch.setattr(services, 'fetch_feed_title', lambda url: 'Example')
    assert client.post('/api/feeds', json={'url': 'https://example.test/feed'}).status_code == 201
    feed = client.get('/api/feeds').json()['items'][0]
    assert feed['title'] == 'Example'
    assert client.put(f"/api/feeds/{feed['id']}", json={'title': '変更', 'article_limit': 3}).status_code == 200
    assert '変更' in client.get('/admin?tab=feeds').text
    assert client.put('/api/settings/schedule', json={'mode': 'interval', 'interval': 30}).status_code == 200
    assert client.get('/api/settings').json()['schedule_interval'] == '30'
    assert client.put('/api/settings/timezone', json={'timezone': 'UTC'}).status_code == 200
    assert client.delete(f"/api/feeds/{feed['id']}").status_code == 200
    events = client.get('/api/logs?category=settings').json()['items']
    assert len(events) == 5
    assert all(event['category'] == 'settings' for event in events)
    assert all(event['event'] == 'changed' for event in events)
    assert '変更' in client.get('/admin?tab=logs').text


def test_api_validation_does_not_mutate_data(api):
    client, path = api
    assert client.post('/api/feeds', json={'url': 'file:///tmp/feed'}).status_code == 400
    assert client.put('/api/settings/schedule', json={'mode': 'interval', 'interval': 0}).status_code == 422
    assert client.put('/api/settings/schedule', json={'mode': 'daily', 'daily_time': '99:00'}).status_code == 400
    assert client.put('/api/settings/timezone', json={'timezone': '../bad'}).status_code == 400
    assert client.put('/api/feeds/99', json={'title': 'missing'}).status_code == 404
    assert client.get('/api/logs?category=bad').status_code == 400
    assert client.get('/api/logs').json()['items'] == []


def test_api_retrieval_conflict_and_stop(api):
    client, path = api
    first = client.post('/api/retrievals', json={})
    assert first.status_code == 202
    assert client.post('/api/retrievals', json={}).status_code == 409
    job_id = first.json()['id']
    assert client.post(f'/api/retrievals/{job_id}/stop').status_code == 202
    assert client.get('/api/retrievals/progress').json()['job']['status'] == 'stopped'
    assert client.post('/api/retrievals/999/stop').status_code == 404


def test_read_api_and_html_share_data_without_schema_writes(api):
    client, path = api
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO articles(url,title,summary,model,created_at) VALUES ('https://example.test','記事','要約','model','2026-01-01')")
    original = path.read_bytes()
    assert client.get('/api/articles').json()['articles'][0]['title'] == '記事'
    assert '記事' in client.get('/').text
    assert client.get('/admin?tab=logs').status_code == 200
    assert client.get('/api/retrievals/progress').status_code == 200
    assert path.read_bytes() == original
    assert client.put('/api/articles/1/state', json={'is_read': 2}).status_code == 200
    assert client.get('/api/articles?status=2').json()['total'] == 1
    assert client.get('/api/articles?status=0').json()['total'] == 0


def test_openapi_documents_json_endpoints(api):
    client, _ = api
    paths = client.get('/openapi.json').json()['paths']
    assert '/api/retrievals' in paths and '/api/logs' in paths
    assert '/admin' not in paths
    assert client.get('/docs').status_code == 200


def test_cli_only_submits_api_request(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, 'argv', ['summarize.py', '-n', '3'])
    monkeypatch.setattr(summarize.requests, 'post', lambda url, **kw: calls.append((url, kw)) or SimpleNamespace(ok=True, json=lambda: {'id': 1}))
    summarize.main()
    assert calls[0][0].endswith('/api/retrievals')
    assert calls[0][1]['json'] == {'limit': 3, 'ignore_history': False}


def test_duplicate_executor_fails_before_recovery(tmp_path):
    path = tmp_path / 'db'
    first = RetrievalExecutor(path)
    second = RetrievalExecutor(path)
    first.start()
    try:
        with pytest.raises(BlockingIOError):
            second.start()
        assert first.available
    finally:
        first.stop()


def test_api_interest_settings_and_profile_regeneration(api, monkeypatch):
    client, path = api
    defaults = client.get('/api/settings').json()
    assert defaults['interest_filter_enabled'] == 'false'
    assert defaults['interest_score_threshold'] == '50'
    assert defaults['interest_profile'] == ''

    assert client.put('/api/settings/interest', json={'enabled': True, 'threshold': 65, 'profile': 'Rust と AI'}).status_code == 200
    updated = client.get('/api/settings').json()
    assert updated['interest_filter_enabled'] == 'true'
    assert updated['interest_score_threshold'] == '65'
    assert updated['interest_profile'] == 'Rust と AI'
    assert updated['interest_profile_updated_at']

    # Validation failures do not mutate settings
    assert client.put('/api/settings/interest', json={'enabled': True, 'threshold': 101}).status_code == 422
    assert client.post('/api/settings/interest/profile/regenerate').status_code == 400

    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO articles(url,title,summary,model,created_at,is_read) VALUES ('https://example.test/1','AI記事','要約','model','2026-01-01',2)")
    monkeypatch.setattr(services.interest, 'generate_interest_profile', lambda snapshot, **kw: '生成されたプロファイル')
    regen = client.post('/api/settings/interest/profile/regenerate')
    assert regen.status_code == 200
    assert regen.json()['profile'] == '生成されたプロファイル'
    assert client.get('/api/settings').json()['interest_profile'] == '生成されたプロファイル'


def test_api_articles_excludes_skipped_entries(api):
    client, path = api
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO articles(url,title,summary,model,created_at,relevance_score,is_skipped) VALUES ('https://example.test/ok','表示記事','要約','model','2026-01-02',80,0)")
        connection.execute("INSERT INTO articles(url,title,summary,model,created_at,relevance_score,is_skipped) VALUES ('https://example.test/skip','スキップ記事','','model','2026-01-03',20,1)")
    payload = client.get('/api/articles').json()
    assert payload['total'] == 1
    assert [item['title'] for item in payload['articles']] == ['表示記事']
    assert payload['articles'][0]['relevance_score'] == 80


def test_api_articles_three_sort_modes_and_unscored(api):
    client, path = api
    rows = [
        ('https://example.test/1', 'old_high', '要約', 'model', '2026-11-10T00:00:00Z', '2026-11-10T00:00:00Z', 95),
        ('https://example.test/2', 'recent_high', '要約', 'model', '2026-11-13T00:00:00Z', '2026-11-13T00:00:00Z', 90),
        ('https://example.test/3', 'newest_low', '要約', 'model', '2026-11-13T12:00:00Z', '2026-11-13T12:00:00Z', 30),
        ('https://example.test/4', 'newest_unscored', '要約', 'model', '2026-11-13T18:00:00Z', '2026-11-13T18:00:00Z', None),
        ('https://example.test/5', 'zero_score', '要約', 'model', '2026-11-12T00:00:00Z', '2026-11-12T00:00:00Z', 0),
        ('https://example.test/6', 'invalid_pub_unscored', '要約', 'model', 'invalid date', '2026-11-09T00:00:00Z', None),
        ('https://example.test/7', 'no_dates_unscored', '要約', 'model', 'invalid date', 'also invalid', None),
    ]
    with sqlite3.connect(path) as connection:
        connection.executemany(
            'INSERT INTO articles(url,title,summary,model,published_at,created_at,relevance_score) VALUES (?,?,?,?,?,?,?)',
            rows,
        )

    default_payload = client.get('/api/articles').json()
    newest_payload = client.get('/api/articles?sort=newest').json()
    invalid_payload = client.get('/api/articles?sort=unknown').json()
    expected_newest = [
        'newest_unscored',
        'newest_low',
        'recent_high',
        'zero_score',
        'old_high',
        'no_dates_unscored',
        'invalid_pub_unscored',
    ]
    for payload in (default_payload, newest_payload, invalid_payload):
        assert payload['sort'] == 'newest'
        assert [item['title'] for item in payload['articles']] == expected_newest

    score_payload = client.get('/api/articles?sort=score').json()
    assert score_payload['sort'] == 'score'
    assert [item['title'] for item in score_payload['articles']] == [
        'old_high',
        'recent_high',
        'newest_low',
        'zero_score',
        'newest_unscored',
        'no_dates_unscored',
        'invalid_pub_unscored',
    ]

    combined_payload = client.get('/api/articles?sort=newest_score').json()
    assert combined_payload['sort'] == 'newest_score'
    assert [item['title'] for item in combined_payload['articles']] == [
        'recent_high',
        'newest_low',
        'newest_unscored',
        'zero_score',
        'old_high',
        'invalid_pub_unscored',
        'no_dates_unscored',
    ]


def test_api_articles_all_unscored_legacy(api):
    client, path = api
    with sqlite3.connect(path) as connection:
        connection.executemany(
            'INSERT INTO articles(url,title,summary,model,published_at,created_at) VALUES (?,?,?,?,?,?)',
            [
                ('https://example.test/a', 'older', '要約', 'model', '2026-11-10T00:00:00Z', '2026-11-10T00:00:00Z'),
                ('https://example.test/b', 'newer', '要約', 'model', '2026-11-12T00:00:00Z', '2026-11-12T00:00:00Z'),
            ],
        )
    for mode in ('newest', 'score', 'newest_score'):
        payload = client.get(f'/api/articles?sort={mode}').json()
        assert payload['sort'] == mode
        assert [item['title'] for item in payload['articles']] == ['newer', 'older']
