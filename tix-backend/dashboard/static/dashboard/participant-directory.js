(() => {
  document.querySelectorAll('.pd-avatar img').forEach(image => {
    image.addEventListener('error', () => { image.hidden = true; });
    if (image.complete && !image.naturalWidth) image.hidden = true;
  });
})();
