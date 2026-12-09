(() => {
  const search = document.querySelector('.ws-global-search input');
  if (!search) return;
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); search.focus(); }
  });
})();
