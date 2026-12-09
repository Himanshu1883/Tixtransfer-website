(() => {
  const sidebar = document.querySelector('.admin-sidebar');
  if (!sidebar) return;
  const STORE_KEY = 'admin-sidebar-group:v3';
  const groups = Array.from(sidebar.querySelectorAll('details.an-group[data-nav-group]'));

  const toggle = sidebar.querySelector('.an-mobile-toggle');
  if (toggle) {
    toggle.addEventListener('click', event => {
      const open = sidebar.classList.toggle('is-open');
      event.currentTarget.setAttribute('aria-expanded', String(open));
    });
  }

  let stored = '';
  try { stored = localStorage.getItem(STORE_KEY) || ''; } catch (e) { /* storage disabled */ }
  const activeGroup = groups.find(group => group.querySelector('[aria-current=page], .an-link.active'));
  const initialGroup = activeGroup || groups.find(group => group.dataset.navGroup === stored);
  groups.forEach(group => { group.open = group === initialGroup; });

  // Open ancestors of the selected tool, including less frequently used tools.
  sidebar.querySelectorAll('[aria-current=page]').forEach(link => {
    let parent = link.parentElement;
    while (parent && parent !== sidebar) { if (parent.tagName === 'DETAILS') parent.open = true; parent = parent.parentElement; }
  });
  const current = sidebar.querySelector('[aria-current=page]');
  const scroller = sidebar.querySelector('.sidebar-scroll');
  if (current && scroller) {
    window.requestAnimationFrame(() => {
      const top = current.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
      if (top > scroller.clientHeight - 60) scroller.scrollTop += top - scroller.clientHeight / 2;
    });
  }

  let searching = false;
  groups.forEach(group => group.addEventListener('toggle', () => {
    if (searching) return;
    const open = groups.find(row => row.open);
    try { localStorage.setItem(STORE_KEY, open ? open.dataset.navGroup : ''); } catch (e) { /* storage disabled */ }
  }));

  const input = sidebar.querySelector('[data-an-search]');
  const empty = sidebar.querySelector('[data-an-search-empty]');
  if (!input) return;
  const nav = sidebar.querySelector('.admin-nav');
  const leaves = Array.from(nav.querySelectorAll('a.an-link[data-nav-search], details.an-category[data-nav-search]'));
  let snapshot = null;

  function hide(el, hidden) { el.classList.toggle('an-hidden', hidden); }
  function hasVisible(el) {
    return Array.from(el.querySelectorAll('a.an-link[data-nav-search], details.an-category[data-nav-search]'))
      .some(leaf => !leaf.classList.contains('an-hidden'));
  }

  function restore() {
    nav.querySelectorAll('.an-hidden').forEach(el => el.classList.remove('an-hidden'));
    if (snapshot) snapshot.forEach((open, el) => { el.open = open; });
    groups.forEach(group => group.setAttribute('name', 'admin-sections'));
    snapshot = null;
    searching = false;
    if (empty) empty.hidden = true;
  }

  function filter() {
    const q = input.value.trim().toLowerCase();
    if (!q) { restore(); return; }
    searching = true;
    if (!snapshot) {
      snapshot = new Map();
      nav.querySelectorAll('details').forEach(el => snapshot.set(el, el.open));
      groups.forEach(group => group.removeAttribute('name'));
    }
    leaves.forEach(leaf => hide(leaf, !(leaf.dataset.navSearch || '').includes(q)));
    nav.querySelectorAll('details.an-subgroup').forEach(sub => {
      const visible = hasVisible(sub);
      hide(sub, !visible);
      if (visible) sub.open = true;
    });
    nav.querySelectorAll('details.an-category[data-nav-search]:not(.an-hidden)').forEach(cat => { cat.open = true; });
    nav.querySelectorAll('[data-an-section]').forEach(section => hide(section, !hasVisible(section)));
    let any = false;
    nav.querySelectorAll('[data-an-block]').forEach(block => {
      const visible = hasVisible(block);
      hide(block, !visible);
      if (visible) { any = true; if (block.tagName === 'DETAILS') block.open = true; }
    });
    if (empty) empty.hidden = any;
  }

  input.addEventListener('input', filter);
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape') { input.value = ''; restore(); input.blur(); }
    if (event.key === 'Enter') {
      const first = leaves.find(leaf => leaf.tagName === 'A' && !leaf.closest('.an-hidden'));
      if (first) { event.preventDefault(); first.click(); }
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key !== '/' || event.metaKey || event.ctrlKey || event.altKey) return;
    const target = event.target;
    if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return;
    event.preventDefault();
    input.focus();
  });
})();
