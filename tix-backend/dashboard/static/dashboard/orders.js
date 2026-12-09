(() => {
  const page = document.querySelector('.orders-page');
  if (!page) return;
  const form = document.getElementById('orders-filters');
  const toast = document.getElementById('orders-toast');
  const selectedLabel = document.getElementById('orders-selection');
  const selectAll = document.getElementById('orders-select-all');
  const checkboxes = () => [...page.querySelectorAll('[data-select-order]')];
  const exportLink = document.getElementById('orders-export');
  const exportUrl = new URL(exportLink.href);
  const dialog = document.getElementById('orders-detail');
  const detailFields = document.getElementById('orders-detail-fields');
  const orderDetails = () => JSON.parse(document.getElementById('orders-detail-data').textContent);
  let toastTimer;
  function notify(message) {
    clearTimeout(toastTimer);
    toast.textContent = message;
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, 2500);
  }
  function updateSelection() {
    const checked = checkboxes().filter(box => box.checked);
    selectAll.checked = checked.length > 0 && checked.length === checkboxes().length;
    selectAll.indeterminate = checked.length > 0 && checked.length < checkboxes().length;
    selectedLabel.textContent = checked.length ? `${checked.length} selected` : '';
    exportLink.querySelector('span').textContent = checked.length ? 'Export selected' : 'Export';
    const url = new URL(exportUrl);
    checked.forEach(box => url.searchParams.append('selected', box.value));
    exportLink.href = url.toString();
    const topExport = document.getElementById('orders-export-top');
    if (topExport) { topExport.href = url.toString(); topExport.querySelector('span').textContent = checked.length ? 'Export selected' : 'Export'; }
    checkboxes().forEach(box => box.closest('tr').classList.toggle('is-selected', box.checked));
  }
  selectAll.addEventListener('change', () => {
    checkboxes().forEach(box => { box.checked = selectAll.checked; });
    updateSelection();
  });
  page.addEventListener('change', event => { if (event.target.matches('[data-select-order]')) updateSelection(); });
  document.addEventListener('admin:search-updated', () => { checkboxes().forEach(box => { box.checked = false; }); updateSelection(); });
  page.querySelectorAll('[data-submit-filter]').forEach(select => {
    select.addEventListener('change', () => form.requestSubmit());
  });
  page.querySelectorAll('[data-column-toggle]').forEach(box => {
    box.addEventListener('change', () => {
      page.querySelectorAll(`[data-column="${box.dataset.columnToggle}"]`).forEach(cell => {
        cell.hidden = !box.checked;
      });
    });
  });
  const start = form.elements.start_date;
  const end = form.elements.end_date;
  function validateDates() {
    end.setCustomValidity(start.value && end.value && start.value > end.value ? 'The end date must be on or after the start date.' : '');
  }
  start.addEventListener('change', validateDates);
  end.addEventListener('change', validateDates);
  form.addEventListener('invalid', event => {
    const popover = event.target.closest('details');
    if (popover) popover.open = true;
  }, true);
  page.addEventListener('click', async event => {
      const button = event.target.closest('[data-copy]');
      if (!button) return;
      try {
        await navigator.clipboard.writeText(button.dataset.copy);
        notify('Copied to clipboard');
      } catch {
        notify('Copy unavailable. Select and copy the text manually.');
      }
      const menu = button.closest('details');
      if (menu) menu.open = false;
  });
  page.addEventListener('click', event => {
      const button = event.target.closest('[data-view-order]');
      if (!button) return;
      detailFields.replaceChildren();
      Object.entries(orderDetails()[button.dataset.viewOrder]).forEach(([label, value]) => {
        const group = document.createElement('div');
        const term = document.createElement('dt');
        const description = document.createElement('dd');
        term.textContent = label;
        description.textContent = value;
        group.append(term, description);
        detailFields.append(group);
      });
      const menu = button.closest('details');
      if (menu) menu.open = false;
      dialog.showModal();
  });
  page.querySelectorAll('[data-close-dialog]').forEach(button => button.addEventListener('click', () => dialog.close()));
  dialog.addEventListener('click', event => {
    const bounds = dialog.getBoundingClientRect();
    if (event.target === dialog && (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom)) dialog.close();
  });
  const popovers = [...page.querySelectorAll('[data-popover]')];
  popovers.forEach(popover => popover.addEventListener('toggle', () => {
    if (popover.open) popovers.forEach(other => { if (other !== popover) other.open = false; });
  }));
  document.addEventListener('click', event => popovers.forEach(popover => {
    if (!popover.contains(event.target)) popover.open = false;
  }));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') popovers.forEach(popover => { popover.open = false; });
  });
  page.querySelectorAll('.orders-event__image img').forEach(img => {
    img.addEventListener('error', () => { img.hidden = true; });
    if (img.complete && !img.naturalWidth) img.hidden = true;
  });
})();
