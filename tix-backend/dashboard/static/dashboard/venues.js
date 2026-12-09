(() => {
  const directory = document.getElementById('vd-directory');
  if (!directory) return;
  const buttons = [...document.querySelectorAll('[data-venue-view]')];
  function setView(view) {
    directory.classList.toggle('is-grid', view === 'grid');
    buttons.forEach(button => {
      const selected = button.dataset.venueView === view;
      button.classList.toggle('is-active', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
  }
  let savedView;
  try { savedView = localStorage.getItem('venues-view'); } catch (_) { /* Optional preference. */ }
  setView(savedView === 'grid' || (!savedView && matchMedia('(max-width:650px)').matches) ? 'grid' : 'list');
  buttons.forEach(button => button.addEventListener('click', () => {
    setView(button.dataset.venueView);
    try { localStorage.setItem('venues-view', button.dataset.venueView); } catch (_) { /* Optional preference. */ }
  }));
  document.getElementById('vd-per-page').addEventListener('change', event => event.target.form.requestSubmit());
  document.querySelectorAll('[data-venue-image]').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      document.getElementById('vd-quick-search').focus();
    }
  });
})();
