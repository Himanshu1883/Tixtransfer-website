(() => {
  document.querySelectorAll('[data-default-card]').forEach(card => {
    const input = card.querySelector('input[type=file]');
    const frame = card.querySelector('[data-default-preview]');
    const save = card.querySelector('[data-default-save]');
    if (!input || !frame || !save) return;
    let previewUrl = '';
    const showPreview = file => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      if (!file || !file.type.startsWith('image/')) {
        save.disabled = true;
        return;
      }
      previewUrl = URL.createObjectURL(file);
      let image = frame.querySelector('img');
      if (!image) {
        frame.replaceChildren();
        image = document.createElement('img');
        image.alt = '';
        frame.appendChild(image);
      }
      image.src = previewUrl;
      save.disabled = false;
    };
    input.addEventListener('change', () => showPreview(input.files[0]));
  });
})();
