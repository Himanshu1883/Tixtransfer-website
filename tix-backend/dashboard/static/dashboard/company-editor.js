(() => {
  const form = document.getElementById('te-content-form');
  if (!form || !document.querySelector('.ce-workspace')) return;
  const value = name => form.querySelector(`[name="${name}"]`)?.value || '';
  let uploadURL = '';
  const failedImages = new Set();
  function updatePreview() {
    const source = uploadURL || value('background_image_url');
    const textFields = [...form.querySelectorAll('textarea[data-block-kind]')].filter(field => !['image', 'table'].includes(field.dataset.blockKind));
    const body = value('body') || textFields.map(field => field.value).join('\n\n');
    document.querySelectorAll('[data-section-preview]').forEach(preview => {
      preview.querySelector('[data-preview-heading]').textContent = value('heading') || 'Your section title';
      preview.querySelector('[data-preview-subheading]').textContent = value('subheading');
      preview.querySelector('[data-preview-body]').textContent = body.length > 320 ? body.slice(0, 320) + '…' : body;
      const cta = preview.querySelector('[data-preview-cta]'); cta.textContent = value('cta_label'); cta.hidden = !value('cta_label');
      const image = preview.querySelector('img'); image.hidden = !source || failedImages.has(source); if (source && image.getAttribute('src') !== source) image.src = source; preview.classList.toggle('ce-has-image', Boolean(source) && !failedImages.has(source));
    });
    const thumb = document.getElementById('ce-background-thumb'); thumb.hidden = !source || failedImages.has(source); if (source && thumb.getAttribute('src') !== source) thumb.src = source; const placeholder = document.getElementById('ce-image-placeholder'); placeholder.hidden = Boolean(source) && !failedImages.has(source); placeholder.textContent = source ? 'Image preview unavailable' : 'No background image';
    document.querySelectorAll('[data-count-for]').forEach(counter => { const field = document.getElementById(counter.dataset.countFor); counter.textContent = field.value.length + (field.maxLength > 0 ? ` / ${field.maxLength}` : ' characters'); });
  }
  form.addEventListener('input', updatePreview); form.addEventListener('change', updatePreview);
  document.querySelectorAll('[data-content-mode]').forEach(button => button.addEventListener('click', () => { const preview = button.dataset.contentMode === 'preview'; document.querySelectorAll('[data-content-mode]').forEach(item => item.setAttribute('aria-pressed', String(item === button))); document.getElementById('id_body').hidden = preview; document.getElementById('ce-content-preview').hidden = !preview; }));
  document.getElementById('ce-remove-image').addEventListener('click', () => { const input = form.querySelector('[name=background_image_url]'); input.value = ''; const upload = form.querySelector('[name=background_image_url_upload]'); if (upload) upload.value = ''; if (uploadURL) URL.revokeObjectURL(uploadURL); uploadURL = ''; input.dispatchEvent(new Event('input', {bubbles:true})); });
  form.querySelector('[name=background_image_url_upload]')?.addEventListener('change', event => { if (uploadURL) URL.revokeObjectURL(uploadURL); uploadURL = event.target.files[0] ? URL.createObjectURL(event.target.files[0]) : ''; updatePreview(); });
  const dialog = document.getElementById('ce-preview-dialog'); document.getElementById('ce-expand-preview').addEventListener('click', () => dialog.showModal()); document.getElementById('ce-close-preview').addEventListener('click', () => dialog.close());
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.getElementById('cp-global-search').focus(); } });
  document.querySelectorAll('[data-preview-image], #ce-background-thumb').forEach(image => {
    const onError = () => { failedImages.add(image.getAttribute('src')); updatePreview(); };
    image.addEventListener('error', onError);
    if (image.getAttribute('src') && image.complete && !image.naturalWidth) onError();
  });
  updatePreview();
})();
