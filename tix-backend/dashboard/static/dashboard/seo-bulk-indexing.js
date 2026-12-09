(() => {
  const form = document.getElementById('seo-bulk-form');
  if (!form) return;
  const rows = [...form.querySelectorAll('input[name="page_ids"]')];
  const all = form.querySelector('#seo-select-visible');
  const selected = new Set(rows.filter(row => row.checked).map(row => row.value));
  const scopes = [...form.querySelectorAll('input[name="selection_scope"]')];
  const update = () => {
    const matching = form.querySelector('input[name="selection_scope"]:checked').value === 'all_matching';
    const count = selected.size;
    form.querySelector('#seo-selected-count').textContent = `(${count})`;
    all.checked = matching || (rows.length > 0 && count === rows.length);
    all.indeterminate = !matching && count > 0 && count < rows.length;
    all.disabled = matching || rows.length === 0;
    rows.forEach(row => { row.disabled = matching; row.checked = matching || selected.has(row.value); });
  };
  all.addEventListener('change', () => { rows.forEach(row => { if (all.checked) selected.add(row.value); else selected.delete(row.value); }); update(); });
  rows.forEach(row => row.addEventListener('change', () => { if (row.checked) selected.add(row.value); else selected.delete(row.value); update(); }));
  scopes.forEach(scope => scope.addEventListener('change', update));
  const operation = form.querySelector('#seo-bulk-operation');
  const valueField = form.querySelector('#seo-bulk-value-field');
  const valueInput = valueField.querySelector('input');
  const updateAction = () => {
    const option = operation.selectedOptions[0];
    const label = option.dataset.valueLabel;
    valueField.hidden = !label;
    valueInput.disabled = !label;
    valueInput.required = Boolean(label);
    form.querySelector('#seo-bulk-value-label').textContent = label || 'Preview limit';
    form.querySelector('#seo-action-help').textContent = option.dataset.help;
  };
  operation.addEventListener('change', updateAction);
  updateAction();
  update();
})();
