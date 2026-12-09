(() => {
  const field = document.getElementById('id_content_blocks');
  const list = document.getElementById('content-block-list');
  if (!field || !list) return;
  const BB = window.BlogBlocks;
  let initial;
  try {
    initial = JSON.parse(field.value || '[]');
  } catch {
    return;
  }
  if (!Array.isArray(initial)) return;
  const form = field.form;
  const entries = new Map();
  const preview = document.getElementById('cb-preview');
  const sync = () => {
    field.value = JSON.stringify(Array.from(list.children).map((node) => entries.get(node).read()));
    field.dispatchEvent(new Event('input', { bubbles: true }));
    if (preview) preview.hidden = true;
  };

  function blogKind(block) {
    if (block.type === 'button') return 'cta';
    if (block.type === 'table') return 'table';
    return null;
  }

  function blogValue(block, kind) {
    if (kind === 'cta') {
      return { label: block.label || 'Buy Tickets', href: block.href || '/' };
    }
    if (kind === 'table') {
      return {
        head: Array.isArray(block.head) ? block.head.slice() : [],
        rows: Array.isArray(block.rows) ? block.rows.map((r) => (Array.isArray(r) ? r.slice() : [])) : [],
      };
    }
    return {};
  }

  function normalizeTableBlock(block) {
    if (block.type !== 'table') return block;
    const value = blogValue(block, 'table');
    if (!value.head.length && !value.rows.length && block.html) {
      return block;
    }
    if (!value.head.length && !value.rows.length) {
      value.head = ['Column 1', 'Column 2', 'Column 3'];
      value.rows = [['', ''], ['', '']];
    }
    return { type: 'table', head: value.head, rows: value.rows };
  }

  function paintBlogCard(card, kind, value) {
    if (BB && BB.paint) {
      BB.paint(card, kind, value);
      return;
    }
    card.innerHTML = '<div class="be-block__body blog-prose"><p class="muted">Load blog-editor-blocks.js</p></div>';
  }

  function wireBlogActions(card, kind, getValue, setValue) {
    card.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-be-act]');
      if (!btn) return;
      e.preventDefault();
      const act = btn.dataset.beAct;
      const def = BB && BB.types ? BB.types[kind] : null;
      if (act === 'remove') {
        const label = def ? def.label.toLowerCase() : 'block';
        if (window.confirm('Remove this ' + label + '?')) {
          card.remove();
          entries.delete(card);
          sync();
        }
        return;
      }
      if (act === 'up' && card.previousElementSibling) {
        list.insertBefore(card, card.previousElementSibling);
        sync();
        return;
      }
      if (act === 'down' && card.nextElementSibling) {
        list.insertBefore(card.nextElementSibling, card);
        sync();
        return;
      }
      if (act === 'edit' && BB && BB.openModal) {
        BB.openModal(kind, JSON.parse(JSON.stringify(getValue())), (next) => {
          setValue(next);
          paintBlogCard(card, kind, next);
          sync();
        });
      }
    });
  }

  function addTextChrome(card, body, titleText) {
    const header = document.createElement('div');
    header.className = 'be-block__bar';
    header.innerHTML =
      '<span class="be-block__tag">☰ ' + titleText + '</span>' +
      '<span class="be-block__meta cb-text-meta"></span>' +
      '<span class="be-block__actions">' +
        '<button type="button" data-cb-act="up" title="Move up">↑</button>' +
        '<button type="button" data-cb-act="down" title="Move down">↓</button>' +
        '<button type="button" data-cb-act="remove" title="Remove block" class="is-danger">✕</button>' +
      '</span>';
    card.append(header, body);
    header.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-cb-act]');
      if (!btn) return;
      e.preventDefault();
      const act = btn.dataset.cbAct;
      if (act === 'remove' && window.confirm('Remove this text block?')) {
        card.remove();
        entries.delete(card);
        sync();
      } else if (act === 'up' && card.previousElementSibling) {
        list.insertBefore(card, card.previousElementSibling);
        sync();
      } else if (act === 'down' && card.nextElementSibling) {
        list.insertBefore(card.nextElementSibling, card);
        sync();
      }
    });
  }

  function add(block) {
    const card = document.createElement('article');
    card.className = 'cb-card be-cms-block';
    const kind = blogKind(block);

    if (kind && BB) {
      const state = { value: blogValue(normalizeTableBlock(block), kind) };
      paintBlogCard(card, kind, state.value);
      wireBlogActions(
        card,
        kind,
        () => state.value,
        (next) => {
          state.value = next;
        },
      );
      list.append(card);
      entries.set(card, {
        read: () => {
          if (kind === 'cta') {
            return { type: 'button', label: state.value.label || '', href: state.value.href || '/' };
          }
          return { type: 'table', head: state.value.head || [], rows: state.value.rows || [] };
        },
      });
      return;
    }

    const body = document.createElement('div');
    body.className = 'be-block__body cb-richtext';

    if (['paragraph', 'text'].includes(block.type)) {
      addTextChrome(card, body, 'Text');
      const meta = card.querySelector('.cb-text-meta');
      const textarea = document.createElement('textarea');
      textarea.value = block.html || block.text || '';
      textarea.rows = 5;
      textarea.setAttribute('aria-label', 'Text content');
      textarea.hidden = true;
      body.append(textarea);
      let read = () => ({ ...block, html: textarea.value, text: textarea.value });
      if (window.Quill) {
        const canvas = document.createElement('div');
        canvas.className = 'cb-canvas';
        body.append(canvas);
        const editor = new Quill(canvas, {
          theme: 'snow',
          modules: {
            toolbar: [[{ header: [2, 3, false] }], ['bold', 'italic', 'underline'], [{ list: 'ordered' }, { list: 'bullet' }], ['link', 'blockquote', 'clean']],
          },
        });
        if (block.html) editor.clipboard.dangerouslyPasteHTML(block.html, 'silent');
        else editor.setText(block.text || '', 'silent');
        read = () => ({
          ...block,
          html: editor.getSemanticHTML(),
          text: editor.getText().trim(),
        });
        editor.on('text-change', () => {
          if (meta) meta.textContent = editor.getText().trim().split(/\s+/).filter(Boolean).length + ' words';
          sync();
        });
        if (meta) meta.textContent = editor.getText().trim().split(/\s+/).filter(Boolean).length + ' words';
      } else {
        textarea.hidden = false;
        textarea.addEventListener('input', sync);
      }
      list.append(card);
      entries.set(card, { read });
      return;
    }

    if (block.type === 'image') {
      let state = { url: block.url || '', alt: block.alt || '' };
      body.className = 'be-block__body blog-prose';
      const repaintBody = () => {
        if (state.url) {
          body.innerHTML =
            '<img src="' + state.url.replace(/"/g, '&quot;') + '" alt="' + String(state.alt || '').replace(/"/g, '&quot;') + '">';
        } else {
          body.innerHTML = '<div class="bf-noimg">Add an image URL</div>';
        }
      };
      const header = document.createElement('div');
      header.className = 'be-block__bar';
      header.innerHTML =
        '<span class="be-block__tag">▣ Image</span>' +
        '<span class="be-block__meta cb-image-meta"></span>' +
        '<span class="be-block__actions">' +
        '<button type="button" data-cb-act="library">Upload / choose image</button>' +
        '<button type="button" data-cb-act="edit">Edit</button>' +
        '<button type="button" data-cb-act="up" title="Move up">↑</button>' +
        '<button type="button" data-cb-act="down" title="Move down">↓</button>' +
        '<button type="button" data-cb-act="remove" title="Remove block" class="is-danger">✕</button>' +
        '</span>';
      card.append(header, body);
      const meta = header.querySelector('.cb-image-meta');
      const refreshMeta = () => {
        if (meta) meta.textContent = state.url || 'No URL yet';
        repaintBody();
      };
      refreshMeta();
      header.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-cb-act]');
        if (!btn) return;
        e.preventDefault();
        const act = btn.dataset.cbAct;
        if (act === 'library') {
          window.cmsChooseMedia?.(asset => {state.url=asset.url;state.alt=asset.alt || state.alt;refreshMeta();sync();});
        } else if (act === 'edit') {
          const url = window.prompt('Image URL (https:// or /path)', state.url);
          if (url === null) return;
          const alt = window.prompt('Alternative text', state.alt);
          state.url = url.trim();
          if (alt !== null) state.alt = alt.trim();
          refreshMeta();
          sync();
        } else if (act === 'remove' && window.confirm('Remove this image block?')) {
          card.remove();
          entries.delete(card);
          sync();
        } else if (act === 'up' && card.previousElementSibling) {
          list.insertBefore(card, card.previousElementSibling);
          sync();
        } else if (act === 'down' && card.nextElementSibling) {
          list.insertBefore(card.nextElementSibling, card);
          sync();
        }
      });
      list.append(card);
      entries.set(card, { read: () => ({ type: 'image', url: state.url, alt: state.alt }) });
      return;
    }

    body.className = 'be-block__body blog-prose';
    body.innerHTML = '<p class="muted">Unsupported block type. Remove and add a new block.</p>';
    addTextChrome(card, body, block.type || 'Block');
    list.append(card);
    entries.set(card, { read: () => block });
  }

  initial.forEach((block) => add(normalizeTableBlock(block)));
  document.getElementById('id_body')?.closest('.hp-edit-field')?.setAttribute('hidden', '');
  document.querySelectorAll('[data-add-block]').forEach((button) => {
    button.addEventListener('click', () => {
      const type = button.dataset.addBlock;
      if (type === 'table') add({ type: 'table', head: ['Option', 'Price', 'Notes'], rows: [['', '', ''], ['', '', '']] });
      else if (type === 'button') add({ type: 'button', label: 'Buy Tickets', href: '/' });
      else add({ type });
      sync();
      list.lastElementChild?.scrollIntoView({ block: 'nearest' });
    });
  });
  form.addEventListener('submit', sync);
  document.getElementById('cb-preview-button')?.addEventListener('click', () => {
    const documentPreview = document.implementation.createHTMLDocument('Content preview');
    const style = documentPreview.createElement('style');
    style.textContent =
      'body{font:15px/1.7 system-ui;padding:20px;color:#17211b}img{max-width:100%;height:auto}a.button{display:inline-block;background:#1b7d47;color:white;padding:10px 22px;border-radius:999px;text-decoration:none;font-weight:600}table{border-collapse:collapse;width:100%}td,th{border:1px solid #e5e7eb;padding:8px 10px}thead th{background:#ecfdf3;color:#145c34}.blog-cta{text-align:center}.blog-cta a{display:inline-block;padding:10px 22px;border-radius:999px;background:#1b7d47;color:#fff;font-weight:600;text-decoration:none}';
    documentPreview.head.append(style);
    Array.from(list.children)
      .map((node) => entries.get(node).read())
      .forEach((block) => {
        const kind = blogKind(block);
        if (kind && BB && BB.types) {
          const wrap = documentPreview.createElement('div');
          wrap.innerHTML = BB.types[kind].html(blogValue(block, kind));
          documentPreview.body.append(wrap);
          return;
        }
        if (['paragraph', 'text'].includes(block.type)) {
          const container = documentPreview.createElement('div');
          container.innerHTML = block.html || '';
          container.querySelectorAll('script,iframe,object,style,svg,math').forEach((node) => node.remove());
          documentPreview.body.append(container);
        } else if (block.type === 'image') {
          const img = documentPreview.createElement('img');
          if (/^(https?:\/\/|\/(?!\/))/.test(block.url || '')) img.src = block.url;
          img.alt = block.alt || '';
          documentPreview.body.append(img);
        }
      });
    preview.srcdoc = '<!doctype html>' + documentPreview.documentElement.outerHTML;
    preview.hidden = false;
  });
})();
