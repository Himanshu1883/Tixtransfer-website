(() => {
  const directory = document.getElementById('tm-directory');
  if (!directory) return;
  const viewButtons = [...document.querySelectorAll('[data-team-view]')];
  function setView(view) {
    directory.classList.toggle('is-grid', view === 'grid');
    viewButtons.forEach(button => {
      const active = button.dataset.teamView === view;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    directory.querySelectorAll('details[open]').forEach(menu => { menu.open = false; });
  }
  let preferredView;
  try { preferredView = localStorage.getItem('team-pages-view'); } catch (_) { /* Storage may be disabled. */ }
  setView(preferredView === 'grid' || (!preferredView && matchMedia('(max-width: 650px)').matches) ? 'grid' : 'list');
  viewButtons.forEach(button => button.addEventListener('click', () => {
    setView(button.dataset.teamView);
    try { localStorage.setItem('team-pages-view', button.dataset.teamView); } catch (_) { /* Optional preference. */ }
  }));

  const dialog = document.getElementById('tm-add-dialog');
  document.getElementById('tm-add-page').addEventListener('click', () => dialog.showModal());
  document.getElementById('tm-close-dialog').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
  });
  document.getElementById('tm-team-choice')?.addEventListener('change', event => {
    document.getElementById('tm-create-selected').href = event.target.value;
  });
  document.getElementById('tm-per-page').addEventListener('change', event => event.target.form.requestSubmit());

  const menus = [...directory.querySelectorAll('.tm-row-menu')];
  menus.forEach(menu => menu.addEventListener('toggle', () => {
    if (menu.open) menus.filter(other => other !== menu).forEach(other => { other.open = false; });
  }));
  document.addEventListener('click', event => menus.forEach(menu => {
    if (!menu.contains(event.target)) menu.open = false;
  }));
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && !dialog.open) {
      event.preventDefault();
      document.getElementById('tm-quick-search').focus();
    }
    if (event.key === 'Escape') menus.forEach(menu => { menu.open = false; });
  });
  document.querySelectorAll('[data-team-image]').forEach(img => {
    const hideBrokenImage = () => { img.hidden = true; };
    img.addEventListener('error', hideBrokenImage);
    if (img.complete && !img.naturalWidth) hideBrokenImage();
  });
})();
