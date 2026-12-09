(() => {
  'use strict';
  const root = document.getElementById('pc-groups');
  if (!root) return;
  const directory = document.getElementById('pc-directory');
  const save = document.getElementById('pc-save'), reset = document.getElementById('pc-discard');
  const status = document.getElementById('pc-save-status');
  const search = document.getElementById('pc-search'), globalSearch = document.getElementById('pc-global-search');
  const tabFilter = document.getElementById('pc-tab'), sourceFilter = document.getElementById('pc-source');
  const groups = [...root.querySelectorAll('.pc-tab-group')];
  let initial = JSON.parse(document.getElementById('pc-initial-keys').textContent);
  let savedRows = groups.map(group => ({list: group.querySelector('tbody'), rows: [...group.querySelectorAll('.pc-card')]}));
  const removed = new Set();
  let dirty = false, saving = false, drag = null, pendingRemove = null;
  const cards = () => [...root.querySelectorAll('.pc-card')];
  const order = () => cards().map(card => card.dataset.positionKey);
  function sync() {
    dirty = removed.size > 0 || JSON.stringify(order()) !== JSON.stringify(initial);
    save.disabled = !dirty || saving; reset.disabled = !dirty || saving;
    status.textContent = dirty ? 'Unsaved changes — save to update the homepage' : 'All changes saved';
    status.parentElement.classList.toggle('is-dirty', dirty);
    groups.forEach(group => group.querySelectorAll('.pc-rank').forEach((cell,index) => { cell.textContent = index + 1; }));
    filter();
  }
  function filter() {
    let count = 0;
    groups.forEach(group => {
      let visible = 0;
      group.querySelectorAll('.pc-card').forEach(card => {
        card.hidden = !card.dataset.search.includes(search.value.toLowerCase().trim()) || Boolean(sourceFilter.value && card.dataset.source !== sourceFilter.value);
        if (!card.hidden) visible++;
      });
      group.hidden = Boolean(tabFilter.value && group.dataset.tab !== tabFilter.value) || (Boolean(search.value || sourceFilter.value) && visible === 0);
      if (!group.hidden) count += visible;
      group.querySelector('.pc-tab-empty').hidden = group.querySelectorAll('.pc-card').length > 0;
      group.querySelector('header h2 span').textContent = `${group.querySelectorAll('.pc-card').length} cards`;
    });
    document.getElementById('pc-count').textContent = `${count} card${count === 1 ? '' : 's'}`;
    document.getElementById('pc-total').textContent = cards().length;
    document.getElementById('pc-no-results').hidden = count > 0 || !(search.value || sourceFilter.value);
    document.querySelectorAll('[data-pc-tab]').forEach(button => {
      button.classList.toggle('is-active', button.dataset.pcTab === tabFilter.value);
      button.setAttribute('aria-pressed', String(button.dataset.pcTab === tabFilter.value));
      const group = groups.find(group => group.dataset.tab === button.dataset.pcTab);
      button.querySelector('span').textContent = group ? group.querySelectorAll('.pc-card').length : cards().length;
    });
  }
  search.addEventListener('input', () => { globalSearch.value = search.value; filter(); });
  globalSearch.addEventListener('input', () => { search.value = globalSearch.value; filter(); });
  tabFilter.addEventListener('change', filter); sourceFilter.addEventListener('change', filter);
  document.getElementById('pc-reset').addEventListener('click', () => { search.value = globalSearch.value = tabFilter.value = sourceFilter.value = ''; filter(); });
  document.querySelectorAll('[data-pc-tab]').forEach(button => button.addEventListener('click', () => { tabFilter.value = button.dataset.pcTab; filter(); }));
  document.querySelectorAll('[data-pc-view]').forEach(button => button.addEventListener('click', () => { directory.classList.toggle('pc-grid', button.dataset.pcView === 'grid'); document.querySelectorAll('[data-pc-view]').forEach(item => item.setAttribute('aria-pressed', String(item === button))); }));
  function move(card, direction) {
    if (saving) return;
    const sibling = direction === 'up' ? card.previousElementSibling : card.nextElementSibling;
    if (!sibling) return;
    direction === 'up' ? sibling.before(card) : sibling.after(card);
    sync(); card.querySelector('.pc-drag').focus();
  }
  cards().forEach(card => {
    card.addEventListener('dragstart', event => { if (saving) { event.preventDefault(); return; } drag = card; card.classList.add('is-dragging'); event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', card.dataset.positionKey); });
    card.addEventListener('dragover', event => { if (!drag || drag === card || drag.parentElement !== card.parentElement) return; event.preventDefault(); const bounds = card.getBoundingClientRect(); event.clientY < bounds.top + bounds.height / 2 ? card.before(drag) : card.after(drag); });
    card.addEventListener('drop', event => { event.preventDefault(); sync(); });
    card.addEventListener('dragend', () => { card.classList.remove('is-dragging'); drag = null; sync(); });
    card.querySelector('.pc-drag').addEventListener('keydown', event => { if (event.altKey && ['ArrowUp','ArrowDown'].includes(event.key)) { event.preventDefault(); move(card, event.key === 'ArrowUp' ? 'up' : 'down'); } });
    card.querySelectorAll('[data-pc-move]').forEach(button => button.addEventListener('click', () => { move(card, button.dataset.pcMove); button.closest('details').open = false; }));
    card.querySelector('.pc-remove').addEventListener('click', () => { if (saving) return; pendingRemove = card; document.getElementById('pc-confirm').showModal(); });
  });
  const confirm = document.getElementById('pc-confirm');
  document.getElementById('pc-cancel-remove').addEventListener('click', () => { confirm.close(); pendingRemove = null; });
  document.getElementById('pc-confirm-remove').addEventListener('click', () => { if (pendingRemove && !saving) { removed.add(pendingRemove.dataset.positionKey); pendingRemove.remove(); sync(); } confirm.close(); pendingRemove = null; });
  reset.addEventListener('click', () => { savedRows.forEach(({list,rows}) => rows.forEach(row => list.append(row))); removed.clear(); sync(); });
  save.addEventListener('click', async () => {
    if (!dirty || saving) return;
    saving = true; sync(); save.textContent = 'Saving…';
    const savingOrder = order();
    try {
      const response = await fetch(root.dataset.saveUrl, {method:'POST', headers:{'Content-Type':'application/json', 'X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value}, body:JSON.stringify({order:savingOrder, removed:[...removed]})});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not save changes.');
      initial = savingOrder; removed.clear(); savedRows = groups.map(group => ({list:group.querySelector('tbody'),rows:[...group.querySelectorAll('.pc-card')]}));
      saving = false; sync(); status.textContent = 'Changes saved';
    } catch (error) { saving = false; sync(); status.textContent = error.message || 'Could not save changes. Try again.'; }
    save.textContent = 'Save changes';
  });
  const addPanel = document.getElementById('pc-add-panel'), addButton = document.getElementById('pc-add-open');
  function toggleAdd(open) { addPanel.hidden = !open; addButton.setAttribute('aria-expanded', String(open)); if (open) addPanel.scrollIntoView({behavior:'smooth', block:'nearest'}); }
  addButton.addEventListener('click', () => toggleAdd(addPanel.hidden)); document.getElementById('pc-add-close').addEventListener('click', () => toggleAdd(false));
  addPanel.querySelector('[data-picker-add-form]')?.addEventListener('submit', event => {
    const tabs = [...addPanel.querySelectorAll('[name=pc_add_tab]:checked')].map(input => input.value);
    if (!tabs.length) { event.preventDefault(); status.textContent = 'Select at least one destination tab.'; return; }
    if (dirty) { event.preventDefault(); status.textContent = 'Save or reset your current changes before adding tournaments.'; return; }
    const form = event.currentTarget; form.querySelectorAll('[name=tabs]').forEach(input => input.remove());
    tabs.forEach(tab => { const input = document.createElement('input'); input.type = 'hidden'; input.name = 'tabs'; input.value = tab; form.append(input); });
  });
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); globalSearch.focus(); } });
  document.addEventListener('click', event => root.querySelectorAll('.pt-row-menu[open]').forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }));
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  root.querySelectorAll('img').forEach(img => { img.addEventListener('error', () => { img.hidden = true; }); if (img.complete && !img.naturalWidth) img.hidden = true; });
  sync();
})();
