(() => {
  const directory = document.getElementById('tc-directory');
  if (!directory) return;
  const buttons = [...directory.querySelectorAll('[data-catalog-view]')];
  function setView(view) {
    directory.classList.toggle('is-grid', view === 'grid');
    buttons.forEach(button => {
      const selected = button.dataset.catalogView === view;
      button.classList.toggle('is-active', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
  }
  let saved;
  try { saved = localStorage.getItem('tournament-catalog-view'); } catch (_) { /* Optional display preference. */ }
  setView(saved === 'grid' || (!saved && matchMedia('(max-width:650px)').matches) ? 'grid' : 'list');
  buttons.forEach(button => button.addEventListener('click', () => {
    setView(button.dataset.catalogView);
    try { localStorage.setItem('tournament-catalog-view', button.dataset.catalogView); } catch (_) { /* Optional preference. */ }
  }));
  document.getElementById('tc-per-page').addEventListener('change', event => event.target.form.requestSubmit());
  directory.querySelectorAll('[data-catalog-image]').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
  document.addEventListener('click', event => directory.querySelectorAll('.tm-row-menu[open]').forEach(menu => {
    if (!menu.contains(event.target)) menu.open = false;
  }));
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.getElementById('tc-quick-search').focus(); }
    if (event.key === 'Escape') directory.querySelectorAll('.tm-row-menu[open]').forEach(menu => { menu.open = false; });
  });
})();
