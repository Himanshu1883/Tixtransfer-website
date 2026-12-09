(() => {
  const root = document.querySelector('.main--tournament-pages');
  if (!root) return;
  const dialog = document.getElementById('tp-create-dialog');
  document.getElementById('tp-add-open').addEventListener('click', event => { event.preventDefault(); dialog.showModal(); });
  document.getElementById('tp-add-close').addEventListener('click', () => dialog.close());
  document.getElementById('tp-create-choice')?.addEventListener('change', event => { document.getElementById('tp-create-selected').href = event.target.value; });
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.getElementById('tp-global-search').focus(); } if (event.key === 'Escape') root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { menu.open = false; }); });
  document.addEventListener('click', event => root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }));
  root.querySelectorAll('img').forEach(img => { img.addEventListener('error', () => { img.hidden = true; }); if (img.complete && !img.naturalWidth) img.hidden = true; });
})();
