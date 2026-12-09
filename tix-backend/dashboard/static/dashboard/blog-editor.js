(function () {
  'use strict';

  var form = document.getElementById('be-form');
  if (!form) return;

  var $ = function (id) { return document.getElementById(id); };
  var all = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var uploadUrl = form.dataset.mediaUploadUrl;
  var storefrontBase = form.dataset.storefrontBase || '/blog/';
  var isNew = form.dataset.isNew === '1';

  var title = $('id_title');
  var slug = $('id_slug');
  var excerpt = $('id_excerpt');
  var imageUrl = $('id_image_url');
  var imageFile = $('id_image_url_upload');
  var badge = $('id_category_label');
  var catSlug = $('id_category_slug');
  var topic = $('id_topic_label');
  var author = $('id_author_name');
  var date = $('id_published_at');
  var featured = $('id_is_featured');
  var bodyField = $('id_content_html');
  var seoTitle = $('id_seo_title');
  var seoDesc = $('id_seo_description');
  var authorBio = $('id_author_bio');
  var saveState = $('be-save-state');

  function csrfToken() {
    var input = form.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function slugify(value) {
    return (value || '')
      .toString()
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9\s-]/g, '')
      .trim()
      .replace(/[\s-]+/g, '-')
      .slice(0, 120);
  }

  function formatDate(value) {
    if (!value) return '';
    var parts = value.split('-');
    if (parts.length !== 3) return value;
    return parseInt(parts[2], 10) + ' ' + MONTHS[parseInt(parts[1], 10) - 1] + ' ' + parts[0];
  }

  document.addEventListener('keydown', function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      form.requestSubmit(form.querySelector('[data-be-save]'));
    }
  });

  // Keep the server-rendered HTML editor usable if external scripts are blocked.
  if (!window.Quill || !window.BlogBlocks) return;

  // ---------- Editor ----------
  window.BlogBlocks.register(Quill);
  var quill = new Quill('#be-editor', {
    theme: 'snow',
    placeholder: $('be-editor').dataset.placeholder,
    modules: {
      toolbar: { container: '#be-toolbar', handlers: { image: pickImage } },
      clipboard: { matchVisual: false },
    },
  });
  var blocks = window.BlogBlocks.attach(quill, Quill);
  if (bodyField.value) quill.clipboard.dangerouslyPasteHTML(bodyField.value, 'silent');
  quill.history.clear();
  form.classList.remove('be-basic-editor');
  $('be-body-fallback').hidden = true;

  all('[data-be-insert]').forEach(function (button) {
    button.addEventListener('mousedown', function (e) { e.preventDefault(); });
    button.addEventListener('click', function () { blocks.insert(button.dataset.beInsert); });
  });

  function editorHtml() {
    if (quill.getText().trim().length === 0 && !quill.root.querySelector('img, [data-be-type]')) return '';
    return quill.getSemanticHTML()
      .replace(/&nbsp;/g, ' ')
      .replace(/<p>(\s|<br\s*\/?>)*<\/p>/gi, '')
      .trim();
  }

  function plainText(html) {
    var tmp = document.createElement('div');
    tmp.innerHTML = html;
    return tmp.textContent.replace(/\s+/g, ' ').trim();
  }

  function toast(message, isError) {
    var el = $('be-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'be-toast';
      el.className = 'be-toast';
      el.setAttribute('role', 'status');
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.toggle('is-error', !!isError);
    el.classList.add('is-visible');
    clearTimeout(el._timer);
    el._timer = setTimeout(function () { el.classList.remove('is-visible'); }, 2600);
  }

  function uploadImage(file) {
    var data = new FormData();
    data.append('file', file);
    toast('Uploading ' + file.name + '…');
    return fetch(uploadUrl, {
      method: 'POST',
      body: data,
      headers: { 'X-CSRFToken': csrfToken() },
      credentials: 'same-origin',
    }).then(function (res) {
      return res.json().then(function (json) {
        if (!res.ok || !json.url) throw new Error(json.error || 'Upload failed');
        toast('Image uploaded');
        return json.url;
      });
    });
  }

  function insertImages(files) {
    var range = quill.getSelection(true) || { index: quill.getLength() };
    var index = range.index;
    Array.prototype.forEach.call(files, function (file) {
      if (!/^image\//.test(file.type)) return;
      uploadImage(file)
        .then(function (url) {
          quill.insertEmbed(index, 'image', url, 'user');
          quill.insertText(index + 1, '\n', 'user');
          index += 2;
          quill.setSelection(index, 0, 'silent');
        })
        .catch(function (err) { toast(err.message, true); });
    });
  }

  function pickImage() {
    var input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/*';
    input.multiple = true;
    input.onchange = function () { if (input.files.length) insertImages(input.files); };
    input.click();
  }

  quill.root.addEventListener('drop', function (event) {
    var files = event.dataTransfer && event.dataTransfer.files;
    if (files && files.length) {
      event.preventDefault();
      event.stopPropagation();
      insertImages(files);
    }
  }, true);
  quill.root.addEventListener('paste', function (event) {
    var files = event.clipboardData && event.clipboardData.files;
    if (files && files.length) {
      event.preventDefault();
      event.stopPropagation();
      insertImages(files);
    }
  }, true);

  // ---------- Title autosize + slug ----------
  function autosize() {
    title.style.height = 'auto';
    title.style.height = title.scrollHeight + 'px';
  }
  var slugTouched = !isNew || !!slug.value;
  slug.addEventListener('input', function () { slugTouched = true; });
  slug.addEventListener('blur', function () { slug.value = slugify(slug.value); render(); });
  title.addEventListener('input', function () {
    autosize();
    if (!slugTouched) slug.value = slugify(title.value);
  });
  title.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') { event.preventDefault(); quill.focus(); }
  });

  // ---------- Category select ----------
  var catSelect = $('be-category');
  var catCustom = $('be-category-custom');
  (function initCategory() {
    var match = all('option', catSelect).find(function (o) { return o.dataset.slug && o.dataset.slug === catSlug.value; });
    if (match) catSelect.value = match.value;
    else if (badge.value || catSlug.value) { catSelect.value = '__custom'; catCustom.hidden = false; }
    else catSelect.value = '';
  })();
  catSelect.addEventListener('change', function () {
    var opt = catSelect.options[catSelect.selectedIndex];
    if (catSelect.value === '__custom') {
      catCustom.hidden = false;
      badge.focus();
    } else {
      catCustom.hidden = true;
      badge.value = opt.dataset.label || '';
      catSlug.value = opt.dataset.slug || '';
    }
    markDirty();
    render();
  });

  // ---------- Featured image ----------
  var drop = $('be-drop');
  var thumb = $('be-image-thumb');
  var dropEmpty = $('be-drop-empty');
  var objectUrl = '';

  function currentImage() {
    if (imageFile && imageFile.files && imageFile.files[0]) {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = URL.createObjectURL(imageFile.files[0]);
      return objectUrl;
    }
    return (imageUrl.value || '').trim();
  }

  function syncThumb(src) {
    thumb.hidden = !src;
    dropEmpty.hidden = !!src;
    if (src) thumb.src = src;
  }

  drop.addEventListener('click', function () { imageFile && imageFile.click(); });
  drop.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); imageFile && imageFile.click(); } });
  ['dragenter', 'dragover'].forEach(function (name) {
    drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.add('is-over'); });
  });
  ['dragleave', 'drop'].forEach(function (name) {
    drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.remove('is-over'); });
  });
  drop.addEventListener('drop', function (e) {
    var files = e.dataTransfer && e.dataTransfer.files;
    if (!files || !files.length || !imageFile) return;
    var transfer = new DataTransfer();
    transfer.items.add(files[0]);
    imageFile.files = transfer.files;
    imageFile.dispatchEvent(new Event('change', { bubbles: true }));
  });
  if (imageFile) imageFile.addEventListener('change', function () { markDirty(); render(); });
  $('be-image-remove').addEventListener('click', function () {
    imageUrl.value = '';
    if (imageFile) imageFile.value = '';
    markDirty();
    render();
  });

  // ---------- Excerpt ----------
  $('be-gen-excerpt').addEventListener('click', function () {
    var text = plainText(editorHtml());
    if (!text) { toast('Write some of the article first', true); return; }
    if (text.length > 180) text = text.slice(0, 180).replace(/\s+\S*$/, '').replace(/[.,;:]$/, '') + '…';
    excerpt.value = text;
    markDirty();
    render();
  });

  // ---------- Preview ----------
  var activeTab = 'card';
  function setTab(name) {
    activeTab = name;
    all('[data-pv-tab]').forEach(function (b) { b.classList.toggle('is-active', b.dataset.pvTab === name); });
    all('[data-pv-pane]').forEach(function (p) { p.hidden = p.dataset.pvPane !== name; });
  }
  all('[data-pv-tab]').forEach(function (b) { b.addEventListener('click', function () { setTab(b.dataset.pvTab); }); });
  all('[data-pv-device]').forEach(function (b) {
    b.addEventListener('click', function () {
      all('[data-pv-device]').forEach(function (x) { x.classList.toggle('is-active', x === b); });
      $('be-frame').classList.toggle('is-mobile', b.dataset.pvDevice === 'mobile');
    });
  });

  function setAll(key, fn) { all('[data-pv="' + key + '"]').forEach(fn); }

  function whereText() {
    var where = $('be-where');
    var status = form.dataset.wasPublished === '1';
    if (featured && featured.checked) {
      return '★ Featured slot — the large card at the top of /blog page 1' + (status ? '.' : ' once published.');
    }
    if (!status) return 'Draft — not on /blog yet. Click Publish to place it in the grid (newest first).';
    if (where.dataset.slotPage) {
      return 'Live on /blog page ' + where.dataset.slotPage + ', card ' + where.dataset.slotPos + ' of ' + where.dataset.slotPer + ' (newest first).';
    }
    return 'Live in the /blog grid, ordered by publish date.';
  }

  function slugId(text, used) {
    var base = slugify(text) || 'section';
    var id = base;
    var n = 2;
    while (used[id]) id = base + '-' + n++;
    used[id] = true;
    return id;
  }

  function renderToc(bodyEl) {
    var heads = Array.prototype.slice.call(bodyEl.querySelectorAll('h2'));
    var used = {};
    var items = heads.map(function (h) {
      h.id = slugId(h.textContent, used);
      return '<li><a href="#' + h.id + '">' + h.textContent.replace(/[<>&]/g, '') + '</a></li>';
    });
    setAll('toc', function (el) {
      el.hidden = items.length < 2;
      var list = el.querySelector('ol');
      if (list) list.innerHTML = items.join('');
    });
  }

  function render() {
    var t = title.value.trim() || 'Your post title';
    var html = editorHtml();
    var bodyText = plainText(html);
    var ex = excerpt.value.trim() || bodyText.slice(0, 180) || 'Your excerpt appears here — a one or two sentence teaser for the card.';
    var img = currentImage();
    var b = badge.value.trim();
    var tp = topic.value.trim();
    var d = formatDate(date.value) || formatDate(form.dataset.today);
    var a = author.value.trim();
    var bio = authorBio ? authorBio.value.trim() : '';
    var words = bodyText ? bodyText.split(/\s+/).length : 0;
    var read = words ? Math.max(1, Math.round(words / 200)) : 0;
    setAll('standfirst', function (el) { el.hidden = !excerpt.value.trim(); el.textContent = excerpt.value.trim(); });
    setAll('author-box', function (el) { el.hidden = !a; });
    setAll('author-initials', function (el) {
      el.textContent = a.split(/\s+/).map(function (w) { return w.charAt(0); }).join('').slice(0, 2).toUpperCase();
    });
    setAll('author-bio', function (el) { el.hidden = !bio; el.textContent = bio; });

    setAll('title', function (el) { el.textContent = t; });
    setAll('excerpt', function (el) { el.textContent = ex; });
    setAll('image', function (el) { el.hidden = !img; if (img) el.src = img; });
    setAll('noimage', function (el) { el.hidden = !!img; });
    setAll('badge', function (el) { el.hidden = !b; el.textContent = b; });
    setAll('topic', function (el) { el.hidden = !tp; el.textContent = tp; });
    setAll('date', function (el) { el.textContent = d; });
    setAll('author', function (el) { el.textContent = a; });
    setAll('author-wrap', function (el) { el.hidden = !a; });
    setAll('read', function (el) { el.textContent = (read || 1) + ' min read'; });
    setAll('url', function (el) { el.textContent = storefrontBase + (slug.value || slugify(title.value) || 'your-post'); });
    setAll('body', function (el) {
      el.innerHTML = html || '<p class="ba-empty">Start writing — your article body renders here exactly as readers will see it.</p>';
      renderToc(el);
    });

    syncThumb(img);
    $('be-words').textContent = words + (words === 1 ? ' word' : ' words');
    $('be-read').textContent = (read || 0) + ' min read';
    $('be-excerpt-count').textContent = excerpt.value.length;
    $('be-seo-title-count').textContent = (seoTitle.value || t).length;
    $('be-seo-desc-count').textContent = (seoDesc.value || ex).length;
    $('be-serp-url').textContent = storefrontBase + (slug.value || slugify(title.value) || 'your-post');
    $('be-serp-title').textContent = (seoTitle.value.trim() || t) + ' | 1BoxOffice';
    $('be-serp-desc').textContent = seoDesc.value.trim() || ex;
    $('be-where').textContent = whereText();
    $('be-where').classList.toggle('is-featured', !!(featured && featured.checked));
  }

  // ---------- Dirty state + save ----------
  var dirty = false;
  function markDirty() {
    if (!dirty) {
      dirty = true;
      saveState.textContent = 'Unsaved changes';
      saveState.classList.add('is-dirty');
    }
  }
  form.addEventListener('input', function () { markDirty(); render(); });
  form.addEventListener('change', function () { markDirty(); render(); });
  if (featured) featured.addEventListener('change', function () { if (featured.checked) setTab('featured'); });
  // Show the preview that matches the field being edited: card fields -> card, body/author -> article page.
  all('[data-pv-focus]').forEach(function (section) {
    section.addEventListener('focusin', function () {
      var want = section.dataset.pvFocus;
      if (want === 'card' && featured && featured.checked) want = 'featured';
      if (want !== activeTab) setTab(want);
    });
  });
  quill.on('selection-change', function (range) { if (range && activeTab !== 'article') setTab('article'); });
  var renderTimer;
  quill.on('text-change', function (_d, _o, source) {
    if (source === 'user') markDirty();
    clearTimeout(renderTimer);
    renderTimer = setTimeout(render, 120);
  });

  form.addEventListener('submit', function (event) {
    bodyField.value = editorHtml();
    if (!title.value.trim()) {
      event.preventDefault();
      title.focus();
      toast('Add a title before saving', true);
      return;
    }
    dirty = false;
    saveState.textContent = 'Saving…';
  });
  window.addEventListener('beforeunload', function (event) {
    if (dirty) { event.preventDefault(); event.returnValue = ''; }
  });


  autosize();
  render();
  if (featured && featured.checked) setTab('featured');
  if (isNew) title.focus();
})();
