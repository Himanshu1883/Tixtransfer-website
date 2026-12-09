(() => {
  const kind = document.getElementById('id_utility_kind');
  if (!kind) return;
  const groups = {
    utility_rating: ['rating'], utility_count: ['rating'],
    utility_code: ['language_option', 'currency_option'], utility_symbol: ['currency_option'],
    parent: ['language_option', 'currency_option'],
  };
  function refresh() {
    for (const [field, types] of Object.entries(groups)) {
      const wrapper = document.querySelector(`[data-utility-field="${field}"]`);
      if (wrapper) wrapper.hidden = !types.includes(kind.value);
    }
  }
  kind.addEventListener('change', () => {
    if (!groups.parent.includes(kind.value)) {
      const parent = document.getElementById('id_parent');
      if (parent) parent.value = '';
    }
    refresh();
  });
  refresh();
})();
