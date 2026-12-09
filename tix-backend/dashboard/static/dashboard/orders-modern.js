(() => {
  const panel = document.querySelector('.orders-panel');
  const buttons = [...document.querySelectorAll('[data-orders-view]')];
  const form = document.getElementById('orders-filters');
  if (!panel || !form) return;
  const key = 'orders-filter:' + form.dataset.userId;
  function view(mode) {
    panel.classList.toggle('is-cards', mode === 'cards');
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.ordersView === mode)));
  }
  let preferred;
  try { preferred = localStorage.getItem('orders-display'); } catch (_) { /* Optional preference. */ }
  view(preferred || (matchMedia('(max-width:650px)').matches ? 'cards' : 'table'));
  buttons.forEach(button => button.addEventListener('click', () => {
    view(button.dataset.ordersView);
    try { localStorage.setItem('orders-display', button.dataset.ordersView); } catch (_) { /* Optional preference. */ }
  }));
  const save = document.getElementById('om-save-filter');
  const load = document.getElementById('om-load-filter');
  const clear = document.getElementById('om-clear-filter');
  function refreshSaved() {
    let saved;
    try { saved = localStorage.getItem(key); } catch (_) { /* Optional preference. */ }
    load.hidden = clear.hidden = !saved;
    if (saved) load.href = location.pathname + '?' + new URLSearchParams(saved).toString();
  }
  save.addEventListener('click', () => {
    try {
      const params = new URLSearchParams(new FormData(form));
      const bucket = new URLSearchParams(location.search).get('bucket');
      if (bucket && !params.get('status')) params.set('bucket', bucket);
      localStorage.setItem(key, params.toString());
      save.textContent = 'Filter saved';
      refreshSaved();
    } catch (_) { save.textContent = 'Browser storage unavailable'; }
  });
  clear.addEventListener('click', () => {
    try { localStorage.removeItem(key); } catch (_) { /* Optional preference. */ }
    save.textContent = 'Save current filter'; refreshSaved();
  });
  refreshSaved();
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault(); document.getElementById('om-quick-search').focus();
    }
  });
})();
