/* Menu editing uses server-validated overlays; catalog records remain the source. */
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('[data-sports-editor]').forEach(editor => {
    let tree = JSON.parse(document.getElementById(editor.dataset.treeId).textContent);
    const columns = [...editor.querySelectorAll('[data-column]')];
    const status = editor.querySelector('[data-save-status]');
    const dialog = editor.querySelector('[data-edit-dialog]');
    const form = editor.querySelector('[data-edit-form]');
    const removed = editor.querySelector('[data-show-removed]');
    const keyOf = row => row.extra.management_key;
    const football = ['football_cascade', 'tournament_cascade'].includes(editor.dataset.mega);
    const music = ['music_category_cascade', 'performer_cascade'].includes(editor.dataset.mega);
    const labels = football ? ['Tournaments', 'Teams', 'Events'] : music ? ['Categories', 'Performers', 'Events'] : ['Categories', 'Tournaments', 'Events & links'];
    const types = football ? ['tournament', 'team'] : music ? ['category', 'performer'] : ['category', 'tournament'];
    columns.forEach((column, depth) => {
      column.querySelector('h4').textContent = labels[depth];
      column.querySelector('[data-add]').textContent = '+ Add';
      column.querySelector('[data-add]').setAttribute('aria-label', 'Add ' + labels[depth].toLowerCase() + ' from catalogue');
      column.querySelector('[data-search]').placeholder = 'Find ' + labels[depth].toLowerCase();
      const select = document.createElement('input'); select.type = 'checkbox'; select.setAttribute('aria-label', 'Select all ' + labels[depth]);
      select.onchange = () => { column.querySelectorAll('.sports-row:not([hidden]) [data-bulk-key]').forEach(input => input.checked = select.checked); updateSelection(column); };
      const toolbar = document.createElement('div'); toolbar.className = 'sports-column__actions';
      column.querySelector('header').after(toolbar);
      const selectLabel = document.createElement('label'); selectLabel.className = 'sports-select-all';
      selectLabel.append(select, document.createTextNode('Select all')); toolbar.appendChild(selectLabel);
      column.querySelector('.sports-column__actions').appendChild(actionButton('Hide selected', () => {
        const order = [...column.querySelectorAll('[data-bulk-key]:checked')].map(input => input.dataset.bulkKey);
        if (order.length) save({action:'bulk_remove', order}).catch(() => {});
      }));
    });
    function updateSelection(column) {
      const count = column.querySelectorAll('[data-bulk-key]:checked').length;
      const button = column.querySelector('.sports-column__actions button');
      button.hidden = count === 0;
      button.textContent = 'Hide (' + count + ')';
      const inputs = [...column.querySelectorAll('.sports-row:not([hidden]) [data-bulk-key]')];
      const select = column.querySelector('.sports-select-all input');
      select.checked = inputs.length > 0 && inputs.every(input => input.checked);
      select.indeterminate = count > 0 && !select.checked;
    }
    columns.forEach(column => column.addEventListener('change', event => {
      if (event.target.matches('[data-bulk-key]')) updateSelection(column);
    }));
    let catalogDepth = 0, catalogSequence = 0;
    const catalogDialog = editor.querySelector('[data-catalog-dialog]');
    const catalogQuery = editor.querySelector('[data-catalog-query]');
    const catalogResults = editor.querySelector('[data-catalog-results]');
    const catalogStatus = editor.querySelector('[data-catalog-status]');
    const selectedCatalog = new Map();
    function openCatalog(depth) {
      if (busy || (depth > 0 && !parentFor(depth))) return;
      catalogSequence++;
      catalogDepth = depth; selectedCatalog.clear(); catalogResults.replaceChildren(); catalogQuery.value = '';
      catalogStatus.textContent = 'Type at least 2 characters to find ' + labels[depth].toLowerCase() + '. Select one or more to add.';
      catalogDialog.showModal(); catalogQuery.focus();
    }
    columns.forEach((column, depth) => column.querySelector('header').appendChild(
      actionButton(editor.closest('[data-menu-order]') ? 'Link' : 'Custom link', () => openEditor(depth))
    ));
    let searchTimer;
    catalogQuery.addEventListener('input', () => {
      clearTimeout(searchTimer); const sequence = ++catalogSequence;
      searchTimer = setTimeout(async () => {
        if (catalogQuery.value.trim().length < 2) { catalogResults.replaceChildren(); catalogStatus.textContent = 'Type at least 2 characters to search.'; return; }
        catalogStatus.textContent = 'Searching…';
        const url = new URL(editor.dataset.searchUrl, location.origin);
        url.searchParams.set('kind', catalogDepth < 2 ? types[catalogDepth] : 'event'); url.searchParams.set('q', catalogQuery.value);
        try {
          const response = await fetch(url, {credentials:'same-origin'}); if (!response.ok) throw new Error('Search failed');
          const data = await response.json(); if (sequence !== catalogSequence) return;
          catalogResults.replaceChildren();
          data.results.forEach(row => {
            const key = row.entity_type + ':' + row.entity_id;
            const label = document.createElement('label'), input = document.createElement('input');
            const existing = lists()[catalogDepth].find(node => {
              const extra = node.extra || {};
              return extra.entity_type === row.entity_type && String(extra.entity_id) === String(row.entity_id);
            });
            const present = existing && existing.is_visible;
            input.type = 'checkbox'; input.checked = !present && selectedCatalog.has(key);
            input.disabled = Boolean(present);
            if (present) selectedCatalog.delete(key);
            if (existing) {
              const badge = document.createElement('span'); badge.className = 'sports-catalog-badge';
              badge.textContent = present ? 'Already present' : 'Removed · add to restore';
              label.appendChild(badge);
              if (present) label.classList.add('is-present');
            }
            input.onchange = () => input.checked ? selectedCatalog.set(key, {entity_type:row.entity_type, entity_id:row.entity_id}) : selectedCatalog.delete(key);
            label.append(input, document.createTextNode(' ' + row.title)); catalogResults.appendChild(label);
          });
          catalogStatus.textContent = data.results.length ? '' : 'No matching catalogue items';
        } catch (error) { catalogStatus.textContent = error.message; }
      }, 250);
    });
    editor.querySelector('[data-catalog-close]').onclick = () => catalogDialog.close();
    editor.querySelector('[data-catalog-save]').onclick = async () => {
      if (!selectedCatalog.size) return;
      try { await save({action:'bulk_add', parent:parentFor(catalogDepth), order:[...selectedCatalog.values()]}); catalogDialog.close(); }
      catch (error) { catalogStatus.textContent = error.message; }
    };
    let activeLevel = 0;
    const steps = [...editor.querySelectorAll('[data-level]')];
    steps.forEach((step, depth) => step.textContent = (depth + 1) + ' ' + labels[depth]);
    let categoryKey = '', tournamentKey = '', busy = false, editing = null, lastRemoved = null;
    const storageKey = editor.dataset.treeId + ':selection';
    try { [categoryKey, tournamentKey] = JSON.parse(sessionStorage.getItem(storageKey) || '["", ""]'); } catch (_) {}
    function selected(rows, key) { return rows.find(row => keyOf(row) === key && (removed.checked || row.is_visible)) || rows.find(row => removed.checked || row.is_visible); }
    function context() {
      const category = selected(tree, categoryKey);
      const tournament = selected(category?.children || [], tournamentKey);
      categoryKey = category ? keyOf(category) : '';
      tournamentKey = tournament ? keyOf(tournament) : '';
      return [category, tournament];
    }
    function lists() {
      const [category, tournament] = context();
      return [tree, category?.children || [], tournament?.children || []];
    }
    function parentFor(depth) { context(); return depth === 0 ? '' : depth === 1 ? categoryKey : tournamentKey; }
    function setStatus(text, error = false) { status.textContent = text; status.classList.toggle('is-error', error); }
    async function save(payload) {
      if (busy) throw new Error('Wait for the current save to finish.');
      busy = true; editor.setAttribute('aria-busy', 'true'); setStatus('Saving…');
      editor.querySelectorAll('button').forEach(button => { button.disabled = true; });
      const data = new FormData();
      Object.entries(payload).forEach(([key, value]) => data.set(key, Array.isArray(value) ? JSON.stringify(value) : value));
      const token = document.querySelector('#topbar-nav-action [name=csrfmiddlewaretoken]').value;
      try {
        const response = await fetch(editor.dataset.saveUrl, {method:'POST', credentials:'same-origin', headers:{'X-CSRFToken':token, Accept:'application/json'}, body:data});
        let result;
        try { result = await response.json(); } catch (_) { throw new Error('Your session may have expired. Refresh and sign in again.'); }
        if (!response.ok) { const error = new Error(result.error || 'Could not save. Please try again.'); error.fields = result.fields; throw error; }
        tree = result.tree;
        setStatus('All changes saved');
        // Keep the header preview synchronized without reloading the page.
        editor.dispatchEvent(new CustomEvent('sports-navigation-saved', {bubbles:true, detail:{tree}}));
        return result;
      } catch (error) { setStatus(error.message, true); throw error; }
      finally { busy = false; editor.removeAttribute('aria-busy'); editor.querySelectorAll('button').forEach(button => { button.disabled = false; }); render(); }
    }
    function actionButton(text, handler, label) {
      const button = document.createElement('button'); button.type = 'button'; button.textContent = text;
      if (label) button.setAttribute('aria-label', label);
      button.addEventListener('click', event => { event.stopPropagation(); handler(); }); return button;
    }
    function render() {
      const [category, tournament] = context();
      const rowsByColumn = lists();
      steps.forEach((step, depth) => {
        step.disabled = busy || (depth > 0 && !parentFor(depth));
        if (depth === activeLevel) step.setAttribute('aria-current', 'step');
        else step.removeAttribute('aria-current');
      });
      try { sessionStorage.setItem(storageKey, JSON.stringify([categoryKey, tournamentKey])); } catch (_) {}
      columns.forEach((column, depth) => {
        column.classList.toggle('is-active', depth === activeLevel);
        const rows = rowsByColumn[depth];
        const list = column.querySelector('[data-rows]');
        const query = column.querySelector('[data-search]').value.trim().toLowerCase();
        column.querySelector('[data-context]').textContent = depth === 0 ? editor.dataset.title : depth === 1 ? category?.label || 'Choose a category' : tournament?.label || ('Choose ' + labels[1].toLowerCase());
        column.querySelector('[data-add]').disabled = busy || (depth > 0 && !parentFor(depth));
        column.querySelector('[data-count]').textContent = rows.filter(row => row.is_visible).length;
        list.replaceChildren();
        updateSelection(column);
        let visible = 0;
        rows.forEach(row => {
          const key = keyOf(row);
          const li = document.createElement('li'); li.className = 'sports-row'; li.dataset.key = key;
          li.classList.toggle('is-selected', depth === 0 ? key === categoryKey : depth === 1 && key === tournamentKey);
          li.classList.toggle('is-removed', !row.is_visible);
          li.hidden = (!removed.checked && !row.is_visible) || !row.label.toLowerCase().includes(query);
          if (!li.hidden) visible++;
          const handle = actionButton('⠿', () => {}, 'Reorder ' + row.label + '. Press Space, then arrow keys, then Enter to save.');
          handle.className = 'sports-row__handle'; handle.title = 'Drag to reorder'; handle.disabled = busy || !!query;
          li.appendChild(handle);
          const check = document.createElement('input'); check.type = 'checkbox'; check.dataset.bulkKey = key; check.setAttribute('aria-label', 'Select ' + row.label); li.appendChild(check);
          // Position: type a number and press Enter to move the link there (1 = first).
          const shown = rows.filter(other => removed.checked || other.is_visible);
          const position = document.createElement('input');
          position.type = 'number'; position.min = '1'; position.max = String(shown.length); position.className = 'sports-row__position';
          position.value = String(shown.indexOf(row) + 1); position.disabled = busy || !!query || !row.is_visible && !removed.checked;
          position.setAttribute('aria-label', 'Position of ' + row.label + '. Type a number and press Enter.');
          position.title = 'Position in this list';
          const moveHere = () => {
            if (busy) return;
            const target = Math.max(1, Math.min(shown.length, parseInt(position.value, 10) || 0));
            const current = shown.indexOf(row);
            if (!target || target - 1 === current) { position.value = String(current + 1); return; }
            // Place it before the link now at that position; when moving down, after it.
            const anchor = keyOf(shown[target - 1]);
            const order = rows.map(keyOf).filter(k => k !== key);
            const at = order.indexOf(anchor);
            order.splice(target - 1 > current ? at + 1 : at, 0, key);
            save({action:'reorder', parent:parentFor(depth), order}).catch(() => render());
          };
          position.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); moveHere(); } });
          position.addEventListener('change', moveHere);
          li.appendChild(position);
          const select = actionButton('', () => {
            if (depth === 0) { categoryKey = key; tournamentKey = ''; activeLevel = 1; render(); }
            else if (depth === 1) { tournamentKey = key; activeLevel = 2; render(); }
            else openEditor(depth, row);
          });
          select.className = 'sports-row__select';
          const title = document.createElement('span'); title.textContent = row.label; title.title = row.label;
          const meta = document.createElement('small');
          meta.textContent = (!row.is_visible ? 'Removed · ' : '') + (row.extra.source === 'custom' ? 'Custom' : 'Catalog') + (depth < 2 ? ' · ' + row.children.filter(child => child.is_visible).length + (depth === 0 ? ' ' + labels[1].toLowerCase() : ' events / links') : ' · ' + row.extra.entity_type);
          select.append(title, meta); li.appendChild(select);
          const actions = document.createElement('div'); actions.className = 'sports-row__actions';
          actions.appendChild(actionButton('Edit', () => openEditor(depth, row), 'Edit ' + row.label));
          const visibilityLabel = document.createElement('label');
          const visibility = document.createElement('input'); visibility.type = 'checkbox'; visibility.checked = row.is_visible;
          visibility.setAttribute('aria-label', 'Show ' + row.label + ' in navigation');
          visibility.addEventListener('change', async () => {
            visibility.disabled = true;
            try { await save({action:visibility.checked ? 'restore' : 'remove', key}); }
            catch (_) { visibility.checked = row.is_visible; }
            finally { visibility.disabled = false; }
          });
          visibilityLabel.append(visibility, document.createTextNode(editor.closest('[data-menu-order]') ? 'Show' : 'Show in navigation'));
          actions.appendChild(visibilityLabel);

          actions.appendChild(actionButton(row.is_visible ? 'Remove' : 'Restore', async () => {
            try {
              await save({action:row.is_visible ? 'remove' : 'restore', key});
              if (row.is_visible) {
                lastRemoved = key;
                editor.querySelector('[data-notice-text]').textContent = '“' + row.label + '” removed from this menu.';
                editor.querySelector('[data-notice]').hidden = false;
              }
            } catch (_) {}
          }, (row.is_visible ? 'Remove ' : 'Restore ') + row.label));
          li.appendChild(actions); list.appendChild(li);
          wireDrag(handle, li, list, depth);
        });
        const empty = column.querySelector('[data-empty]'); empty.hidden = visible > 0;
        empty.textContent = query ? 'No matches. Try another name.' : depth > 0 && !parentFor(depth) ? (depth === 1 ? 'Select a ' + labels[0].toLowerCase() + ' entry to see its ' + labels[1].toLowerCase() + '.' : 'Select a ' + labels[1].toLowerCase() + ' entry to see its events and links.') : 'No links yet. Add a custom link above, or show hidden links to restore one.';
      });
    }
    function openEditor(depth, row = null) {
      if (busy) return;
      editing = {depth, row, parent:parentFor(depth)};
      form.reset();
      form.querySelectorAll('[data-field-error]').forEach(el => { el.textContent = ''; });
      form.querySelector('[data-dialog-error]').textContent = '';
      form.querySelector('[data-dialog-title]').textContent = row ? 'Edit menu link' : 'Add ' + labels[depth].toLowerCase();
      form.querySelector('[data-dialog-context]').textContent = row ? 'Changes affect this navigation only.' : 'Adding to ' + columns[depth].querySelector('[data-context]').textContent;
      form.elements.label.value = row?.label || ''; form.elements.href.value = row?.href || '';
      form.querySelector('[data-type-label]').hidden = depth !== 2 || !!row;
      form.querySelector('[data-submit]').textContent = row ? 'Save changes' : 'Add link';
      dialog.showModal(); form.elements.label.focus();
    }
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const {depth, row, parent} = editing;
      const payload = {action:row ? 'edit' : 'add', key:row ? keyOf(row) : '', parent, label:form.elements.label.value, href:form.elements.href.value, entity_type:depth < 2 ? types[depth] : form.elements.entity_type.value};
      form.querySelectorAll('[data-field-error]').forEach(el => { el.textContent = ''; });
      try { await save(payload); dialog.close(); }
      catch (error) {
        form.querySelector('[data-dialog-error]').textContent = error.message;
        Object.entries(error.fields || {}).forEach(([key, errors]) => { const target = form.querySelector('[data-field-error="' + key + '"]'); if (target) target.textContent = errors.join(' '); });
      }
    });
    form.querySelectorAll('[data-cancel]').forEach(button => button.addEventListener('click', () => { if (!busy) dialog.close(); }));
    dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
    function wireDrag(handle, row, list, depth) {
      let startOrder, active = false;
      const order = () => [...list.children].map(item => item.dataset.key);
      function begin() { if (busy || handle.disabled) return false; startOrder = order(); active = true; row.classList.add('is-dragging'); handle.setAttribute('aria-pressed', 'true'); return true; }
      async function finish(cancel = false) {
        if (!active) return;
        active = false; row.classList.remove('is-dragging'); handle.setAttribute('aria-pressed', 'false');
        if (cancel) { render(); return; }
        const updated = order();
        if (JSON.stringify(updated) === JSON.stringify(startOrder)) return;
        try { await save({action:'reorder', parent:parentFor(depth), order:updated}); } catch (_) { render(); }
      }
      handle.addEventListener('pointerdown', event => {
        if (event.button !== 0 || !begin()) return;
        event.preventDefault(); event.stopPropagation(); handle.setPointerCapture(event.pointerId);
      });
      handle.addEventListener('pointermove', event => {
        if (!active || !handle.hasPointerCapture(event.pointerId)) return;
        const hit = document.elementFromPoint(event.clientX, event.clientY)?.closest('.sports-row');
        if (hit && hit !== row && hit.parentElement === list) {
          const bounds = hit.getBoundingClientRect();
          if (event.clientY > bounds.top + bounds.height / 2) hit.after(row); else hit.before(row);
          handle.setPointerCapture(event.pointerId);
        }
        const bounds = list.getBoundingClientRect();
        if (event.clientY < bounds.top + 35) list.scrollTop -= 15;
        if (event.clientY > bounds.bottom - 35) list.scrollTop += 15;
      });
      handle.addEventListener('pointerup', () => finish());
      handle.addEventListener('pointercancel', () => finish(true));
      handle.addEventListener('keydown', event => {
        if (event.key === ' ' && !active) { event.preventDefault(); begin(); }
        else if (active && ['ArrowUp','ArrowDown','Enter','Escape'].includes(event.key)) {
          event.preventDefault();
          if (event.key === 'Enter') finish();
          else if (event.key === 'Escape') finish(true);
          else {
            let sibling = event.key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling;
            while (sibling?.hidden) sibling = event.key === 'ArrowUp' ? sibling.previousElementSibling : sibling.nextElementSibling;
            if (sibling) { if (event.key === 'ArrowUp') sibling.before(row); else sibling.after(row); handle.focus(); }
          }
        }
      });
    }
    columns.forEach((column, depth) => {
      column.querySelector('[data-search]').addEventListener('input', render);
      column.querySelector('[data-add]').addEventListener('click', () => openCatalog(depth));
    });
    steps.forEach(step => step.addEventListener('click', () => { activeLevel = Number(step.dataset.level); render(); }));
    editor.querySelector('[data-reset-order]')?.addEventListener('click', async () => {
      try { await save({action:'reset_order', parent:parentFor(activeLevel)}); setStatus('Default order restored'); } catch (_) {}
    });
    removed.addEventListener('change', render);
    editor.querySelector('[data-undo]').addEventListener('click', async () => {
      if (!lastRemoved) return;
      try { await save({action:'restore', key:lastRemoved}); editor.querySelector('[data-notice]').hidden = true; lastRemoved = null; } catch (_) {}
    });
    render();
  });
});
