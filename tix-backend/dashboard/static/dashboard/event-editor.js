(() => {
  const form = document.getElementById('ec-form');
  if (!form) return;
  let dirty = Boolean(form.querySelector('.errorlist'));
  const value = name => form.elements.namedItem(name)?.value?.trim() || '';
  const urls = new Map();
  const failed = new Set();
  const imageSource = name => urls.get(name) || value(name);
  function displayImage(image, source) {
    if (!image) return;
    image.hidden = !source || failed.has(source);
    if (source && image.getAttribute('src') !== source) image.src = source;
  }
  function updatePreview() {
    document.getElementById('ec-preview-title').textContent = value('match_name') || 'Your event title';
    document.getElementById('ec-preview-location').textContent = [value('stadium_name'), value('city_name')].filter(Boolean).join(', ') || 'Venue to be confirmed';
    document.getElementById('ec-preview-date').textContent = value('event_date_formatted') || value('match_date').replace('T', ' · ') || 'Date to be confirmed';
    document.getElementById('ec-preview-category').textContent = value('parent_category_name') || value('category_name') || 'Event';
    document.getElementById('ec-preview-tournament').textContent = value('tournament_name');
    document.getElementById('ec-preview-price').textContent = value('price_with_symbol') || (Number(value('price_start_from')) > 0 ? `${value('currency')} ${value('price_start_from')}` : 'Price not set');
    displayImage(document.getElementById('ec-card-image'), imageSource('bg_image') || imageSource('stadium_image') || imageSource('team_image_a'));
    document.querySelectorAll('[data-image-for]').forEach(img => displayImage(img, imageSource(img.dataset.imageFor)));
  }
  const changed = () => { dirty = true; document.getElementById('ec-save-state').textContent = 'Unsaved changes'; updatePreview(); };
  form.addEventListener('input', changed);
  form.addEventListener('change', changed);
  form.addEventListener('submit', () => { dirty = false; });
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  form.querySelectorAll('input[type=file]').forEach(input => input.addEventListener('change', () => {
    const key = input.name.replace(/_upload$/, '');
    if (urls.has(key)) URL.revokeObjectURL(urls.get(key));
    if (input.files[0]) urls.set(key, URL.createObjectURL(input.files[0])); else urls.delete(key);
    updatePreview();
  }));
  document.querySelectorAll('[data-image-for], #ec-card-image').forEach(img => img.addEventListener('error', () => { failed.add(img.getAttribute('src')); img.hidden = true; }));
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') { event.preventDefault(); form.requestSubmit(); }
  });
  const links = [...document.querySelectorAll('.ec-section-nav a')];
  const observer = new IntersectionObserver(entries => {
    const visible = entries.find(entry => entry.isIntersecting);
    if (visible) links.forEach(link => link.classList.toggle('is-active', link.hash === '#' + visible.target.id));
  }, {rootMargin: '-10% 0px -70% 0px'});
  document.querySelectorAll('.ec-fields > section, #ec-sync').forEach(section => observer.observe(section));
  updatePreview();
})();
