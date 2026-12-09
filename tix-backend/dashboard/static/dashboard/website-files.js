(() => {
  const content = document.getElementById('id_content');
  const mode = document.getElementById('id_mode');
  const defaults = document.getElementById('file-defaults');
  if (!content || !mode || !defaults) return;
  let custom = mode.value === 'custom' ? content.value : null;
  content.addEventListener('input', () => { mode.value = 'custom'; custom = content.value; });
  mode.addEventListener('change', () => {
    if (mode.value === 'default') {
      custom = content.value;
      content.value = JSON.parse(defaults.textContent);
    } else if (custom !== null) {
      content.value = custom;
    }
  });
})();
