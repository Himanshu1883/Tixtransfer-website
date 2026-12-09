(() => {
  const box = document.querySelector('[data-meta-job]');
  if (!box) return;
  const url = new URL(location.href);
  url.searchParams.set('download', 'status');
  url.searchParams.set('id', box.dataset.metaJob);
  const pending = new Set(['queued_preview', 'validating', 'queued_publish', 'publishing']);
  async function poll() {
    try {
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error('Status unavailable');
      const data = await response.json();
      if (!pending.has(data.status)) { location.reload(); return; }
      box.querySelector('[data-meta-status]').textContent = `${data.status.replaceAll('_', ' ')}${data.rows ? ` · ${data.rows} rows` : ''}`;
    } catch (_) {
      box.querySelector('[data-meta-status]').textContent = 'Reconnecting to job status…';
    }
    setTimeout(poll, document.hidden ? 10000 : 2000);
  }
  setTimeout(poll, 1000);
})();
