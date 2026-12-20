const panel = document.getElementById('retrieval-progress');
const labels = {queued: '開始待ち', running: '実行中', stopping: '中止中', completed: '完了', failed: '失敗', stopped: '中止', interrupted: '中断'};
async function refreshProgress() {
  try {
    const response = await fetch(panel.dataset.endpoint, {cache: 'no-store'});
    if (!response.ok) throw new Error('進捗を取得できません');
    const {job, progress, available} = await response.json();
    document.getElementById('run-status').textContent = job ? labels[job.status] : '待機中';
    document.getElementById('worker-status').textContent = available ? (progress.phase ?? 'ワーカー待機中') : 'ワーカーに接続できません。進捗を取得できません。';
    const active = job && ['queued', 'running', 'stopping'].includes(job.status);
    const button = document.getElementById('run-button');
    document.getElementById('run-form').action = active ? `/admin/retrievals/${job.id}/stop` : '/admin/retrievals';
    button.textContent = job?.status === 'stopping' ? '中止中' : active ? '中止' : 'すぐに実行';
    button.disabled = job?.status === 'stopping';
    button.className = active ? 'stop-button' : '';
    const bar = document.getElementById('progress-bar');
    bar.hidden = !available || !active || !progress.total;
    if (!bar.hidden) { bar.max = progress.total; bar.value = progress.current; }
    document.getElementById('progress-detail').textContent = available && progress.job_id ?
      `${progress.target ?? ''} ${progress.current ?? 0} / ${progress.total ?? '—'} · 保存 ${progress.saved ?? 0} 件 · 経過 ${progress.elapsed_seconds} 秒` : '';
  } catch (error) {
    document.getElementById('worker-status').textContent = '進捗を取得できません。再接続を試みます。';
    document.getElementById('progress-bar').hidden = true;
    document.getElementById('progress-detail').textContent = '';
    console.warn(error);
  }
  setTimeout(refreshProgress, 3000);
}
refreshProgress();

document.getElementById('run-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const stopping = form.action.match(/retrievals\/(\d+)\/stop$/);
  const url = stopping ? `/api/retrievals/${stopping[1]}/stop` : '/api/retrievals';
  try {
    const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: stopping ? undefined : '{}'});
    if (!response.ok) throw new Error((await response.json()).detail);
    window.location.reload();
  } catch (error) { alert(error.message); }
});
