(() => {
  'use strict';
  const input = document.getElementById('dashboard-search');
  const menu = document.getElementById('dashboard-search-menu');
  function closeSearch() { menu.hidden = true; input.setAttribute('aria-expanded', 'false'); }
  function openSearch() {
    const query = input.value.trim();
    menu.querySelectorAll('[data-search-base]').forEach(link => { link.href = link.dataset.searchBase + (query ? '?q=' + encodeURIComponent(query) : ''); });
    menu.hidden = false; input.setAttribute('aria-expanded', 'true');
  }
  input.addEventListener('input', openSearch);
  input.addEventListener('focus', openSearch);
  input.addEventListener('keydown', event => { if (event.key === 'ArrowDown') { event.preventDefault(); menu.querySelector('a').focus(); } });
  menu.addEventListener('keydown', event => {
    const links = [...menu.querySelectorAll('a')];
    const index = links.indexOf(document.activeElement);
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); links[(index + (event.key === 'ArrowDown' ? 1 : -1) + links.length) % links.length].focus(); }
  });
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); input.focus(); }
    if (event.key === 'Escape') { event.preventDefault(); closeSearch(); document.querySelector('.dash-updates')?.removeAttribute('open'); }
  });
  document.addEventListener('click', event => {
    if (!event.target.closest('.dash-search-shell')) closeSearch();
    if (!event.target.closest('.dash-updates')) document.querySelector('.dash-updates')?.removeAttribute('open');
  });
  document.getElementById('dashboard-year').addEventListener('change', event => event.target.form.requestSubmit());
  document.querySelector('.dash-year-apply').hidden = true;
  document.querySelectorAll('.dash-thumbnail img').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
})();
