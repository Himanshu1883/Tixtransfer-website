(() => {
  const form = document.getElementById('tc-form');
  if (!form) return;
  const value = name => form.elements.namedItem(name)?.value?.trim() || '';
  const categoryChoices = JSON.parse(document.getElementById('tc-category-choices').textContent);
  const accentHex = form.elements.namedItem('accent_color');
  const accentPicker = form.elements.namedItem('accent_color_picker');
  if (accentHex && accentPicker) {
    accentPicker.addEventListener('input', () => { accentHex.value = accentPicker.value.toUpperCase(); });
    accentHex.addEventListener('input', () => { if (/^#[0-9a-f]{6}$/i.test(accentHex.value)) accentPicker.value = accentHex.value; });
  }
  const uploads = new Map();
  const failedImages = new Set();
  let dirty = Boolean(form.querySelector('.errorlist'));
  const imageSource = name => uploads.get(name) || value(name);
  function displayImage(image, source) {
    image.hidden = !source || failedImages.has(source);
    if (source && image.getAttribute('src') !== source) image.src = source;
  }
  function preview() {
    const accent = value('accent_color');
    if (/^#[0-9a-f]{6}$/i.test(accent)) form.style.setProperty('--tournament-accent', accent);
    const category = categoryChoices[value('category')];
    document.getElementById('tc-preview-name').textContent = value('tournament_name') || 'Tournament name';
    document.getElementById('tc-preview-category').textContent = category?.parent || value('parent_category_name') || 'Tournament';
    document.getElementById('tc-preview-subcategory').textContent = category?.name || value('category_name');
    displayImage(document.getElementById('tc-card-background'), imageSource('bg_image'));
    displayImage(document.getElementById('tc-card-logo'), imageSource('tournament_image'));
    form.querySelectorAll('[data-image-for]').forEach(image => displayImage(image, imageSource(image.dataset.imageFor)));
  }
  const changed = () => { dirty = true; document.getElementById('tc-save-state').textContent = 'Unsaved changes'; preview(); };
  form.addEventListener('input', changed);
  form.addEventListener('change', changed);
  form.addEventListener('submit', () => { dirty = false; });
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  form.querySelectorAll('input[type=file]').forEach(input => input.addEventListener('change', () => {
    const key = input.name.replace(/_upload$/, '');
    if (uploads.has(key)) URL.revokeObjectURL(uploads.get(key));
    if (input.files[0]) uploads.set(key, URL.createObjectURL(input.files[0])); else uploads.delete(key);
    preview();
  }));
  form.querySelectorAll('[data-image-for], #tc-card-background, #tc-card-logo').forEach(image => {
    image.addEventListener('error', () => { failedImages.add(image.getAttribute('src')); image.hidden = true; });
    if (image.getAttribute('src') && image.complete && !image.naturalWidth) { failedImages.add(image.getAttribute('src')); image.hidden = true; }
  });
  window.addEventListener('pagehide', () => uploads.forEach(url => URL.revokeObjectURL(url)));
  document.addEventListener('keydown', event => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') { event.preventDefault(); form.requestSubmit(); } });
  const links = [...document.querySelectorAll('.ec-section-nav a')];
  const observer = new IntersectionObserver(entries => {
    const visible = entries.find(entry => entry.isIntersecting);
    if (visible) links.forEach(link => link.classList.toggle('is-active', link.hash === '#' + visible.target.id));
  }, {rootMargin:'-10% 0px -65% 0px'});
  form.querySelectorAll('.ec-fields > section').forEach(section => observer.observe(section));
  preview();
})();
