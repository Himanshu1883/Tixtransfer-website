(() => {
  const root = document.querySelector('.main--company-pages');
  if (!root) return;
  const cards = [...root.querySelectorAll('.cp-card')], rows = [...root.querySelectorAll('tr[data-page]')];
  const search = document.getElementById('cp-search'), status = document.getElementById('cp-status');
  const params = new URLSearchParams(location.search); search.value = params.get('q') || ''; status.value = params.get('status') || '';
  function filter() {
    let count = 0;
    cards.forEach(card => { card.hidden = !card.dataset.search.includes(search.value.toLowerCase().trim()) || (status.value && card.dataset.status !== status.value); if (!card.hidden) count++; rows.find(row => row.dataset.page === card.dataset.page).hidden = card.hidden; });
    document.getElementById('cp-empty').hidden = count > 0; document.getElementById('cp-count').textContent = `Showing ${count} of ${cards.length} pages`;
    const query = new URLSearchParams(location.search); search.value ? query.set('q', search.value) : query.delete('q'); status.value ? query.set('status', status.value) : query.delete('status'); history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
  }
  search.addEventListener('input', filter); status.addEventListener('change', filter); filter();
  root.querySelectorAll('[data-cp-view]').forEach(button => button.addEventListener('click', () => { root.querySelectorAll('[data-cp-view]').forEach(item => item.setAttribute('aria-pressed', String(item === button))); document.getElementById('cp-table').hidden = button.dataset.cpView === 'grid'; }));
  root.querySelectorAll('[data-sort]').forEach(button => button.addEventListener('click', () => { const dir = button.dataset.direction === 'asc' ? -1 : 1; button.dataset.direction = dir === 1 ? 'asc' : 'desc'; rows.sort((a,b) => button.dataset.sort === 'updated' ? dir * (Number(a.dataset.updated) - Number(b.dataset.updated)) : dir * a.dataset.slug.localeCompare(b.dataset.slug)); rows.forEach(row => row.parentNode.append(row)); }));
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.getElementById('cp-global-search').focus(); } if (event.key === 'Escape') root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { menu.open = false; }); });
  document.addEventListener('click', event => root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }));
  root.querySelectorAll('img').forEach(img => { img.addEventListener('error', () => { img.hidden = true; }); if (img.complete && !img.naturalWidth) img.hidden = true; });
})();
