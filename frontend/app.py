"""HTTP adapters for reader A, administration B, and the shared JSON API."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import services
from database import init_db
from worker import RetrievalExecutor

ROOT = Path(__file__).parent
DB_PATH = Path(os.environ.get('DATABASE_PATH', '/data/summaries.db'))
templates = Jinja2Templates(directory=str(ROOT / 'templates'))


class FeedInput(BaseModel):
    url: str


class FeedSettings(BaseModel):
    title: str = ''
    article_limit: int | None = Field(default=None, ge=1, le=2147483647)


class ScheduleInput(BaseModel):
    mode: Literal['disabled', 'interval', 'daily']
    interval: int = Field(default=60, ge=1, le=10080)
    daily_time: str = '09:00'


class TimezoneInput(BaseModel):
    timezone: str


class SummarySettingsInput(BaseModel):
    enabled: bool


class InterestSettingsInput(BaseModel):
    enabled: bool
    threshold: int = Field(default=50, ge=0, le=100)
    profile: str | None = None


class ReadInput(BaseModel):
    is_read: Literal[0, 1, 2, 3]


class SkippedStateInput(BaseModel):
    is_read: Literal[1, 2, 3]


class RetrievalInput(BaseModel):
    limit: int | None = Field(default=None, ge=1)
    ignore_history: bool = False


def create_app(path: Path | None = None, *, run_executor: bool = True) -> FastAPI:
    database = path or DB_PATH
    executor = RetrievalExecutor(database)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if run_executor:
            # Lock before migration/recovery, so a second instance cannot disturb a live job.
            await run_in_threadpool(executor.start)
        else:
            init_db(database).close()
        try:
            yield
        finally:
            if run_executor:
                await run_in_threadpool(executor.stop)

    application = FastAPI(title='RSS Ollama Digest API', lifespan=lifespan)
    application.state.executor = executor
    application.mount('/static', StaticFiles(directory=str(ROOT / 'static')), name='static')

    @application.exception_handler(services.ServiceError)
    async def service_error(request: Request, exc: services.ServiceError):
        return JSONResponse({'detail': str(exc)}, status_code=exc.status_code)

    def render(request: Request, name: str, context: dict[str, object], status: int = 200):
        return templates.TemplateResponse(request=request, name=name, context=context, status_code=status)

    @application.get('/', name='index', include_in_schema=False)
    def reader(request: Request):
        tab = 'skipped' if request.query_params.get('tab') == 'skipped' else 'articles'
        if tab == 'skipped':
            try:
                context = services.skipped_articles(database, dict(request.query_params))
                context['tab'] = 'skipped'
                return render(request, 'index.html', context)
            except services.ServiceError:
                return render(request, 'index.html', dict(tab='skipped', error=True, error_message=None, feed_id='', status='0',
                    feeds=[], articles=[], page=1, total=0, page_size=services.PAGE_SIZE), 503)
        try:
            context = services.articles(database, dict(request.query_params))
            context['tab'] = 'articles'
            return render(request, 'index.html', context)
        except services.ServiceError:
            return render(request, 'index.html', dict(tab='articles', error=True, query='', feed_id='', tag_id='', status='0',
                sort=services.DEFAULT_SORT, tags=[], feeds=[], articles=[], page=1, total=0, page_size=20), 503)

    @application.get('/skipped', name='skipped_articles', include_in_schema=False)
    def skipped(request: Request):
        params = [('tab', 'skipped')] + [(k, v) for k, v in request.query_params.multi_items() if k != 'tab']
        return RedirectResponse('/?' + urlencode(params), status_code=307)

    @application.get('/admin', name='feeds', include_in_schema=False)
    def admin(request: Request):
        return render(request, 'feeds.html', services.management(database, dict(request.query_params)))

    @application.get('/feeds', include_in_schema=False)
    def old_admin(request: Request):
        return RedirectResponse('/admin' + ('?' + request.url.query if request.url.query else ''), status_code=307)

    @application.get('/api/articles')
    def articles(q: str = '', feed: str = '', tag: str = '', status: str = '0', sort: str = services.DEFAULT_SORT, page: int = 1):
        return services.articles(database, dict(q=q, feed=feed, tag=tag, status=status, sort=sort, page=str(page)))

    @application.put('/api/articles/{article_id}/state')
    def article_state(article_id: int, value: ReadInput):
        services.update_read_status(database, article_id, value.is_read)
        return {'ok': True}

    @application.get('/api/skipped-articles')
    def skipped_articles_api(feed: str = '', status: str = '0', page: int = 1):
        return services.skipped_articles(database, dict(feed=feed, status=status, page=str(page)))

    @application.put('/api/skipped-articles/{article_id}/state')
    def skipped_article_state(article_id: int, value: SkippedStateInput):
        return services.update_skipped_article_state(database, article_id, value.is_read)

    @application.get('/api/feeds')
    def feed_list():
        return {'items': services.list_feeds(database)}

    @application.post('/api/feeds', status_code=201)
    def feed_add(value: FeedInput):
        services.add_feed(database, value.model_dump())
        return {'ok': True}

    @application.put('/api/feeds/{feed_id}')
    def feed_update(feed_id: int, value: FeedSettings):
        services.update_feed(database, feed_id, {'title': value.title, 'article_limit': str(value.article_limit or '')})
        return {'ok': True}

    @application.delete('/api/feeds/{feed_id}')
    def feed_delete(feed_id: int):
        services.delete_feed(database, feed_id)
        return {'ok': True}

    @application.get('/api/settings')
    def settings():
        return services.get_settings(database)

    @application.put('/api/settings/schedule')
    def schedule(value: ScheduleInput):
        services.update_schedule(database, {'mode': value.mode, 'interval': str(value.interval), 'daily_time': value.daily_time})
        return {'ok': True}

    @application.put('/api/settings/timezone')
    def timezone(value: TimezoneInput):
        services.update_timezone(database, value.model_dump())
        return {'ok': True}

    @application.put('/api/settings/summary')
    def summary_settings(value: SummarySettingsInput):
        services.update_summary(database, value.enabled)
        return {"ok": True}

    @application.post('/admin/settings/summary', name='update_summary', include_in_schema=False)
    def summary_form(summary_enabled: bool = Form(False)):
        services.update_summary(database, summary_enabled)
        return destination('basic')

    @application.put('/api/settings/interest')
    def interest_settings(value: InterestSettingsInput):
        services.update_interest_settings(database, value.model_dump())
        return {'ok': True}

    @application.post('/api/settings/interest/profile/regenerate')
    def interest_profile_regenerate():
        return services.regenerate_interest_profile(database)

    @application.get('/api/logs')
    def logs(category: str = '', page: int = 1):
        return services.list_logs(database, category, page)

    @application.post('/api/retrievals', status_code=202)
    def retrieve(value: RetrievalInput = RetrievalInput()):
        return {'id': services.start_retrieval(database, value.model_dump())}

    @application.post('/api/retrievals/{job_id}/stop', status_code=202)
    def stop(job_id: int):
        services.stop_retrieval(database, job_id)
        return {'ok': True}

    @application.get('/api/retrievals/progress', name='retrieval_progress')
    def progress():
        job = services.latest_job(database)
        snapshot = executor.progress.snapshot()
        if job is None or snapshot.get('job_id') != job['id']:
            snapshot = {}
        return JSONResponse({'job': job, 'progress': snapshot, 'available': executor.available},
                            headers={'Cache-Control': 'no-store'})

    # HTML form adapters call the same services; no internal HTTP or duplicated business rules.
    def destination(tab: str, error: str | None = None) -> RedirectResponse:
        params = {'tab': tab}
        if error:
            params['error'] = error
        return RedirectResponse('/admin?' + urlencode(params), status_code=303)

    @application.post('/admin/settings/schedule', name='update_schedule', include_in_schema=False)
    def schedule_form(mode: str = Form(''), interval: str = Form(''), daily_time: str = Form('')):
        try:
            services.update_schedule(database, dict(mode=mode, interval=interval, daily_time=daily_time))
        except services.ServiceError as exc:
            return destination('basic', str(exc))
        return destination('basic')

    @application.post('/admin/settings/timezone', name='update_timezone', include_in_schema=False)
    def timezone_form(timezone: str = Form('')):
        try:
            services.update_timezone(database, {'timezone': timezone})
        except services.ServiceError as exc:
            return destination('basic', str(exc))
        return destination('basic')

    @application.post('/admin/settings/interest', name='update_interest_settings', include_in_schema=False)
    def interest_settings_form(enabled: str = Form('false'), threshold: str = Form('50'), profile: str | None = Form(None)):
        try:
            services.update_interest_settings(database, {'enabled': enabled, 'threshold': threshold, 'profile': profile})
        except services.ServiceError as exc:
            return destination('basic', str(exc))
        return destination('basic')

    @application.post('/admin/settings/interest/regenerate', name='regenerate_interest_profile', include_in_schema=False)
    def interest_profile_regenerate_form():
        try:
            services.regenerate_interest_profile(database)
        except services.ServiceError as exc:
            return destination('basic', str(exc))
        return destination('basic')

    @application.post('/admin/feeds', name='add_feed', include_in_schema=False)
    def feed_form(url: str = Form('')):
        try:
            services.add_feed(database, {'url': url})
        except services.ServiceError as exc:
            return destination('feeds', str(exc))
        return destination('feeds')

    @application.post('/admin/feeds/{feed_id}/settings', name='update_feed', include_in_schema=False)
    def feed_settings_form(feed_id: int, title: str = Form(''), article_limit: str = Form('')):
        try:
            services.update_feed(database, feed_id, dict(title=title, article_limit=article_limit))
        except services.ServiceError as exc:
            return destination('feeds', str(exc))
        return destination('feeds')

    @application.post('/admin/feeds/{feed_id}/delete', name='delete_feed', include_in_schema=False)
    def feed_delete_form(feed_id: int):
        services.delete_feed(database, feed_id)
        return destination('feeds')

    @application.post('/admin/retrievals', name='start_run', include_in_schema=False)
    def retrieval_form():
        try:
            services.start_retrieval(database)
        except services.ServiceError as exc:
            return destination('feeds', str(exc))
        return destination('feeds')

    @application.post('/admin/retrievals/{run_id}/stop', name='stop_run', include_in_schema=False)
    def stop_form(run_id: int):
        services.stop_retrieval(database, run_id)
        return destination('feeds')

    @application.post('/articles/{article_id}/read', name='update_read_status', include_in_schema=False)
    def read_form(request: Request, article_id: int, is_read: str = Form(''), q: str = Form(''),
                  feed: str = Form(''), tag: str = Form(''), status: str = Form('0'),
                  sort: str = Form(services.DEFAULT_SORT), page: str = Form('1')):
        if is_read not in ('0', '1', '2', '3'):
            raise services.ServiceError('有効な記事状態を指定してください。')
        services.update_read_status(database, article_id, int(is_read))
        return RedirectResponse('/?' + urlencode(dict(q=q, feed=feed, tag=tag, status=status, sort=services.normalize_sort(sort), page=page)), status_code=303)

    @application.post('/skipped/{article_id}/state', name='update_skipped_article_state', include_in_schema=False)
    def skipped_state_form(article_id: int, is_read: str = Form(''), feed: str = Form(''),
                           status: str = Form('0'), page: str = Form('1')):
        redirect_params: dict[str, str] = dict(tab='skipped', feed=feed, status=status, page=page)
        if is_read not in ('1', '2', '3'):
            redirect_params['error'] = '有効な記事状態を指定してください。'
            return RedirectResponse('/?' + urlencode(redirect_params), status_code=303)
        try:
            services.update_skipped_article_state(database, article_id, int(is_read))
        except services.ServiceError as exc:
            redirect_params['error'] = str(exc)
        return RedirectResponse('/?' + urlencode(redirect_params), status_code=303)

    return application


app = create_app()
