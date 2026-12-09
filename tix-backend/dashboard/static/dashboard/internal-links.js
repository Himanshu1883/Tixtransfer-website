(() => {
  const dialog = document.getElementById('link-check-dialog');
  if (!dialog || !dialog.showModal) return;
  const status = document.getElementById('link-check-status');
  const results = document.getElementById('link-check-results');
  const summary = document.getElementById('link-check-summary');
  let controller;
  document.getElementById('link-check-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => controller?.abort());
  document.querySelectorAll('[data-link-check]').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault();
    controller?.abort();
    controller = new AbortController();
    const current = controller;
    results.replaceChildren(); summary.replaceChildren();
    document.getElementById('link-check-page').textContent = '';
    status.textContent = 'Checking saved links…';
    dialog.showModal();
    try {
      const response = await fetch(form.action || location.href, {
        method: 'POST', body: new FormData(form), credentials: 'same-origin',
        headers: {Accept: 'application/json'}, signal: current.signal,
      });
      if (response.redirected) throw new Error('Your session expired. Refresh the page and sign in again.');
      if (!response.headers.get('Content-Type')?.includes('application/json')) throw new Error('The server could not complete this check. Refresh the page and try again.');
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error?.message || 'The link check could not be completed.');
      const report = payload.data;
      document.getElementById('link-check-page').textContent = report.page_title;
      status.textContent = `${report.total} unique links checked · ${new Date(report.checked_at).toLocaleString()}`;
      const names = {passed: 'Passed', review: 'Needs review', skipped: 'Skipped'};
      Object.entries(names).forEach(([key, label]) => {
        const badge = document.createElement('span'); badge.textContent = `${label}: ${report.summary[key]}`; summary.append(badge);
      });
      for (const kind of ['review', 'passed', 'skipped']) {
        report.links.filter(link => link.result === kind).forEach(link => {
          const row = document.createElement('article'); row.className = 'link-check-result'; row.dataset.result = kind;
          const title = document.createElement('strong'); title.textContent = kind === 'skipped' ? names[kind] : `${names[kind]} · ${link.state}`;
          const href = document.createElement('code'); href.textContent = link.href;
          const detail = document.createElement('p'); detail.textContent = link.detail;
          row.append(title, href, detail);
          if (link.destination) {const target = document.createElement('code'); target.textContent = `Destination: ${link.destination}`; row.append(target);}
          results.append(row);
        });
      }
      if (!report.total) status.textContent = 'No links were found in this page’s saved content.';
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = error.message || 'Unable to check links. Please try again.';
    }
  }));
})();
