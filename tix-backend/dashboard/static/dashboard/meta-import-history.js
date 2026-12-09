(() => {
  const rows = [...document.querySelectorAll('[data-meta-history-job]')];
  if (!rows.length || document.querySelector('[data-meta-job]')) return;
  async function poll() {
    for (const row of rows) {
      try {
        const url = new URL(location.href);
        url.searchParams.set('download', 'status');
        url.searchParams.set('id', row.dataset.metaHistoryJob);
        const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
        if (!response.ok) continue;
        const data = await response.json();
        if (data.status !== row.dataset.metaInitialStatus || data.rows !== Number(row.dataset.metaInitialRows)) {
          location.reload(); return;
        }
      } catch (_) { /* Retry temporary connection failures. */ }
    }
    setTimeout(poll, document.hidden ? 15000 : 3000);
  }
  setTimeout(poll, 2000);
})();
