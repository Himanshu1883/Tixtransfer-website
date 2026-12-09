(() => {
  document.querySelectorAll('.epm-logo img').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
  document.querySelectorAll('[data-confirm-reset]').forEach(form => form.addEventListener('submit', event => {
    if (!window.confirm('Reset this team’s section template? This replaces custom sections and their content. This cannot be undone.')) event.preventDefault();
  }));
  const menu = document.querySelector('.epm-tools');
  document.addEventListener('click', event => { if (menu && !menu.contains(event.target)) menu.open = false; });
  document.addEventListener('keydown', event => { if (menu && event.key === 'Escape') menu.open = false; });
})();
