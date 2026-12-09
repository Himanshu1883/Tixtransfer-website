document.querySelectorAll('[data-storefront-preview]').forEach(panel => {
  if (panel.dataset.initialized) return;
  panel.dataset.initialized = 'true';
  const frame = panel.querySelector('iframe');
  const load = () => { const url = new URL(frame.dataset.storefrontSrc, location.href); url.searchParams.set('cms_preview', '1'); frame.src = url.toString(); };
  if (panel.open) load();
  document.querySelectorAll('[data-focus-preview]').forEach(button => button.addEventListener('click', () => {
    panel.open = true;
    frame.contentWindow?.postMessage({type:'cms-preview-section', key:button.closest('[data-section-key]')?.dataset.sectionKey}, new URL(frame.dataset.storefrontSrc, location.href).origin);
  }));
  panel.addEventListener('toggle', () => {
    if (panel.open && !frame.getAttribute('src')) load();
  });
  panel.querySelector('[data-storefront-refresh]').addEventListener('click', load);
});
