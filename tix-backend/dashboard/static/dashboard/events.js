(() => {
  const dialog = document.getElementById('event-add-dialog');
  if (!dialog) return;
  const closeDialog = () => {
    dialog.close();
    const url = new URL(location.href);
    if (url.searchParams.has('add')) { url.searchParams.delete('add'); history.replaceState({}, '', url.pathname + url.search); }
  };
  document.getElementById('event-add-open').addEventListener('click', () => dialog.showModal());
  document.getElementById('event-add-close').addEventListener('click', closeDialog);
  document.getElementById('event-add-cancel').addEventListener('click', closeDialog);
  dialog.addEventListener('cancel', closeDialog);
  if (dialog.dataset.open === '1') dialog.showModal();
  document.getElementById('ev-per-page').addEventListener('change', event => event.target.form.requestSubmit());
  document.querySelectorAll('[data-event-image]').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && !dialog.open) {
      event.preventDefault(); document.getElementById('ev-quick-search').focus();
    }
  });
})();
