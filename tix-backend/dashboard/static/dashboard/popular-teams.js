(() => {
  'use strict';
  const root = document.querySelector('.main--popular-teams');
  if (!root) return;
  root.classList.add('pt-ready');
  const rows = [...root.querySelectorAll('.pt-team-row')];
  const directory = document.getElementById('pt-directory');
  const fields = {q: 'pt-search', country: 'pt-country', tournament: 'pt-tournament', status: 'pt-status', source: 'pt-source'};
  const params = new URLSearchParams(location.search);
  Object.entries(fields).forEach(([key, id]) => { const el = document.getElementById(id); el.value = params.get(key) || ''; el.addEventListener('input', filter); });
  const hasEvents = document.getElementById('pt-has-events');
  hasEvents.checked = params.get('events') === '1';
  hasEvents.addEventListener('change', filter);
  function selectedState() {
    const displayed = rows.filter(row => !row.hidden);
    const selected = displayed.filter(row => row.querySelector('.pt-select').checked);
    document.getElementById('pt-bulk').hidden = !selected.length;
    document.getElementById('pt-selected-count').textContent = `${selected.length} selected`;
    const all = document.getElementById('pt-select-all');
    all.checked = displayed.length > 0 && selected.length === displayed.length;
    all.indeterminate = selected.length > 0 && selected.length < displayed.length;
  }
  function filter() {
    const values = Object.fromEntries(Object.entries(fields).map(([key, id]) => [key, document.getElementById(id).value]));
    let count = 0;
    rows.forEach(row => {
      row.hidden = !(row.dataset.search.includes(values.q.trim().toLowerCase()) && ['country', 'tournament', 'status', 'source'].every(key => !values[key] || row.dataset[key] === values[key]) && (!hasEvents.checked || Number(row.dataset.events) > 0));
      if (row.hidden) row.querySelector('.pt-select').checked = false;
      else count++;
    });
    document.getElementById('pt-result-count').textContent = `${count} team${count === 1 ? '' : 's'}`;
    document.getElementById('pt-results-summary').textContent = `Showing ${count} of ${rows.length} team cards`;
    document.getElementById('pt-no-results').hidden = count > 0 || !rows.length;
    selectedState();
    const query = new URLSearchParams(location.search);
    Object.entries(values).forEach(([key, value]) => { value ? query.set(key, value) : query.delete(key); });
    hasEvents.checked ? query.set('events', '1') : query.delete('events');
    history.replaceState(null, '', location.pathname + (query.size ? '?' + query.toString() : ''));
  }
  function reset() { Object.values(fields).forEach(id => { document.getElementById(id).value = ''; }); hasEvents.checked = false; filter(); }
  document.getElementById('pt-reset').addEventListener('click', reset);
  document.getElementById('pt-empty-reset').addEventListener('click', reset);
  document.getElementById('pt-more-filters').addEventListener('click', event => {
    const button = event.currentTarget, extra = document.getElementById('pt-extra-filters');
    extra.hidden = !extra.hidden; button.setAttribute('aria-expanded', String(!extra.hidden));
  });
  if (params.get('source') || params.get('events')) { document.getElementById('pt-extra-filters').hidden = false; document.getElementById('pt-more-filters').setAttribute('aria-expanded', 'true'); }
  function view(value) { directory.classList.toggle('pt-grid', value === 'grid'); root.querySelectorAll('[data-view]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.view === value))); }
  root.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => { view(button.dataset.view); const query = new URLSearchParams(location.search); query.set('view', button.dataset.view); history.replaceState(null, '', location.pathname + '?' + query); }));
  view(params.get('view') === 'grid' ? 'grid' : 'list');
  root.querySelectorAll('.pt-select').forEach(input => input.addEventListener('change', selectedState));
  document.getElementById('pt-select-all').addEventListener('change', event => { rows.filter(row => !row.hidden).forEach(row => { row.querySelector('.pt-select').checked = event.target.checked; }); selectedState(); });
  document.getElementById('pt-clear-selection').addEventListener('click', () => { root.querySelectorAll('.pt-select').forEach(input => { input.checked = false; }); selectedState(); });
  root.querySelectorAll('.pt-visibility-form, #pt-bulk').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault();
    const data = new FormData(form); data.set('action', event.submitter.value);
    const buttons = [...form.querySelectorAll('button')]; buttons.forEach(button => { button.disabled = true; });
    const message = document.getElementById('pt-action-message'); message.hidden = true;
    try {
      const response = await fetch(location.pathname, {method: 'POST', body: data, headers: {'Accept': 'application/json'}});
      if (!response.ok || !response.headers.get('Content-Type')?.includes('application/json')) throw new Error('Could not save visibility. Reload the page and try again.');
      await response.json(); location.reload();
    } catch (error) { message.textContent = error.message; message.hidden = false; buttons.forEach(button => { button.disabled = false; }); }
  }));
  document.addEventListener('click', event => { root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }); });
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.getElementById('pt-global-search').focus(); } if (event.key === 'Escape') root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { menu.open = false; }); });
  root.querySelectorAll('img').forEach(img => { img.addEventListener('error', () => { img.hidden = true; }); if (img.complete && !img.naturalWidth) img.hidden = true; });
  filter();
})();
