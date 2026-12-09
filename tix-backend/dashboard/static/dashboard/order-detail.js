(() => {
  const page = document.querySelector('.od-page');
  if (!page) return;
  const workspace = page.querySelector('.od-workspace');
  const sections = [...page.querySelectorAll('[data-order-section]')];
  const links = [...page.querySelectorAll('[data-section-link]')];
  const valid = new Set(['overview', ...sections.map(section => section.id)]);
  function selectSection(id) {
    if (!valid.has(id)) id = 'overview';
    workspace.classList.toggle('is-focused', id !== 'overview');
    sections.forEach(section => { section.hidden = id === 'overview' ? section.hasAttribute('data-detail-only') : section.id !== id; });
    links.filter(link => link.closest('.od-tabs')).forEach(link => {
      if (link.dataset.sectionLink === id) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }
  links.forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    const id = link.dataset.sectionLink;
    selectSection(id);
    history.replaceState(null, '', '#' + id);
    if (!link.closest('.od-tabs')) workspace.scrollIntoView({behavior: 'smooth', block: 'start'});
  }));
  addEventListener('hashchange', () => selectSection(location.hash.slice(1)));
  selectSection(location.hash.slice(1));
  const toast = document.getElementById('od-toast');
  let timer;
  function notify(message) {
    toast.textContent = message; toast.hidden = false;
    clearTimeout(timer); timer = setTimeout(() => { toast.hidden = true; }, 2400);
  }
  page.querySelectorAll('[data-copy], [data-copy-target]').forEach(button => button.addEventListener('click', async () => {
    const value = button.dataset.copy ?? document.getElementById(button.dataset.copyTarget).textContent;
    try { await navigator.clipboard.writeText(value); notify('Copied to clipboard'); }
    catch (_) { notify('Copy unavailable. Select the text and copy it manually.'); }
  }));
  page.querySelector('[data-print]').addEventListener('click', () => window.print());
  page.querySelectorAll('form[data-order-action]').forEach(form => form.addEventListener('submit', event => {
    // Preserve the explicit confirmation for financial actions and avoid duplicate submissions.
    if (form.elements.action.value !== 'check_supplier' && !window.confirm(form.dataset.orderAction)) {
      event.preventDefault(); return;
    }
    const button = form.querySelector('button[type=submit]');
    button.disabled = true; button.textContent = 'Processing…';
  }));
  document.addEventListener('click', event => page.querySelectorAll('.od-more[open]').forEach(menu => {
    if (!menu.contains(event.target)) menu.open = false;
  }));
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault(); document.getElementById('od-search').focus();
    }
    if (event.key === 'Escape') page.querySelectorAll('.od-more[open]').forEach(menu => { menu.open = false; });
  });
})();
