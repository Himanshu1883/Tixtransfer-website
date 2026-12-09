/* Menu order workspace: switch menus, open the matching preview, show save state. */
document.addEventListener('DOMContentLoaded', () => {
  const page = document.querySelector('[data-menu-order]');
  if (!page) return;
  const tabs = [...page.querySelectorAll('[data-menu-tab]')];
  const panels = [...page.querySelectorAll('[data-menu-panel]')];
  const status = page.querySelector('[data-preview-status]');
  const preview = page.querySelector('[data-topbar-preview]');
  if (preview) preview.dataset.menuPreviewPinned = '1';

  function openPreview(slug) {
    if (!preview) return;
    preview.querySelectorAll('[data-nav-item]').forEach(link => link.classList.toggle('is-edit-focus', link.dataset.navItem === slug));
    const link = preview.querySelector('[data-nav-item="' + slug + '"]');
    if (!link) return;
    link.dispatchEvent(new MouseEvent('mouseenter'));
    link.scrollIntoView({block: 'nearest', inline: 'nearest'});
  }

  function showPreviewRow(row) {
    const panel = row.closest('[data-menu-panel]');
    const column = row.closest('[data-column]');
    if (!preview || !panel || !column || row.hidden) return;
    const slug = panel.dataset.menuPanel;
    openPreview(slug);
    const depth = Number(column.dataset.column);
    const rows = [...column.querySelectorAll('.sports-row:not([hidden])')];
    const index = rows.indexOf(row);
    if (index < 0) return;
    const mega = preview.querySelector('[data-mega-panel="' + slug + '"]');
    if (!mega) return;
    if (depth === 0) {
      const link = mega.querySelector('[data-cascade-tournament-index="' + index + '"], [data-music-category-index="' + index + '"], [data-cascade-performer-index="' + index + '"]');
      if (link) link.dispatchEvent(new MouseEvent('mouseenter'));
    } else if (depth === 1) {
      const links = mega.querySelectorAll('[data-cascade-teams] a, [data-music-performers] a, [data-cascade-events] a');
      if (links[index]) links[index].dispatchEvent(new MouseEvent('mouseenter'));
    }
  }

  page.addEventListener('mouseover', event => {
    const row = event.target.closest('.sports-row');
    if (row) showPreviewRow(row);
  });
  page.addEventListener('click', event => {
    const row = event.target.closest('.sports-row');
    if (row) showPreviewRow(row);
  });

  function select(slug, push) {
    tabs.forEach(tab => {
      const on = tab.dataset.menuTab === slug;
      tab.classList.toggle('is-active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    panels.forEach(panel => { panel.hidden = panel.dataset.menuPanel !== slug; });
    openPreview(slug);
    if (push) {
      const url = new URL(location.href);
      url.searchParams.set('menu', slug);
      history.replaceState(null, '', url);
    }
  }

  tabs.forEach(tab => tab.addEventListener('click', () => select(tab.dataset.menuTab, true)));

  // Open the selected menu in the preview once the page has settled.
  const active = tabs.find(tab => tab.classList.contains('is-active')) || tabs[0];
  if (active) setTimeout(() => openPreview(active.dataset.menuTab), 60);

  page.querySelectorAll('[data-sports-editor]').forEach(editor => {
    const save = editor.querySelector('[data-save-status]');
    if (!save || !status) return;
    new MutationObserver(() => {
      const saving = /Saving/.test(save.textContent);
      status.textContent = saving ? 'Saving…' : save.classList.contains('is-error') ? 'Not saved' : 'Updating preview…';
      status.classList.toggle('is-saving', saving);
    }).observe(save, {childList: true, characterData: true, subtree: true, attributes: true});
  });

  document.addEventListener('menu-preview-updated', event => {
    if (!status) return;
    status.textContent = 'Up to date';
    status.classList.remove('is-saving');
    const slug = event.detail && event.detail.slug;
    if (!slug) return;
    const state = page.querySelector('[data-order-state="' + slug + '"]');
    if (state) state.textContent = 'Custom';
    const tab = tabs.find(t => t.dataset.menuTab === slug);
    const meta = tab && tab.querySelector('.mo-tab__meta');
    if (meta) meta.textContent = meta.textContent.replace('Default order', 'Custom order');
    openPreview(slug);
  });

  // "Use default order" on the first column puts the menu back to its default order.
  // Reload so the order labels and the preview come from the server again.
  page.querySelectorAll('[data-reset-order]').forEach(button => button.addEventListener('click', () => {
    const editor = button.closest('[data-sports-editor]');
    const save = editor && editor.querySelector('[data-save-status]');
    if (!save) return;
    const watcher = new MutationObserver(() => {
      if (/Default order restored/.test(save.textContent)) { watcher.disconnect(); location.reload(); }
      else if (save.classList.contains('is-error')) watcher.disconnect();
    });
    watcher.observe(save, {childList: true, characterData: true, subtree: true, attributes: true});
  }));
});
