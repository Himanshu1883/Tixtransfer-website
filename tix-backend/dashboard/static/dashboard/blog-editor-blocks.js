/* Article blocks for the blog writer: table, summary box, buy button, steps, FAQs, sources.
 * Each block is a Quill block embed holding JSON; html() emits the markup /blog/<slug> styles
 * (div.blog-summary, p.blog-cta, ol.blog-steps, div.blog-faq, p.blog-sources, table). */
(function () {
  'use strict';

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function textOf(node) { return node ? node.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function paragraphs(value) {
    return String(value || '').split(/\n\s*\n/).map(function (p) { return p.trim(); }).filter(Boolean);
  }
  function lines(value) {
    return String(value || '').split('\n').map(function (l) { return l.trim(); }).filter(Boolean);
  }
  function cleanCell(html) {
    return String(html || '')
      .replace(/&nbsp;/g, ' ')
      .replace(/<div>/gi, '<br>').replace(/<\/div>/gi, '')
      .replace(/(<br\s*\/?>\s*)+$/i, '')
      .trim();
  }
  function restAfter(node, lead) {
    var all = textOf(node);
    return lead && all.indexOf(lead) === 0 ? all.slice(lead.length).trim() : all;
  }
  function el(tag, attrs, html) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'class') node.className = attrs[k];
      else if (k === 'text') node.textContent = attrs[k];
      else node.setAttribute(k, attrs[k]);
    });
    if (html != null) node.innerHTML = html;
    return node;
  }
  function field(label, input, hint) {
    var wrap = el('label', { class: 'be-mfield' });
    wrap.appendChild(el('span', { class: 'be-label', text: label }));
    wrap.appendChild(input);
    if (hint) wrap.appendChild(el('small', { class: 'be-hint', text: hint }));
    return wrap;
  }
  function input(value, placeholder) {
    var node = el('input', { type: 'text', class: 'input', placeholder: placeholder || '' });
    node.value = value || '';
    return node;
  }
  function textarea(value, rows, placeholder) {
    var node = el('textarea', { class: 'input', rows: String(rows || 3), placeholder: placeholder || '' });
    node.value = value || '';
    return node;
  }

  /* Repeating rows (steps, FAQs) with add / remove / reorder. */
  function repeater(items, fields, addLabel, onChange) {
    var root = el('div', { class: 'be-rep' });
    var list = el('div', { class: 'be-rep__list' });
    var state = items.map(function (item) { return Object.assign({}, item); });
    function draw() {
      list.innerHTML = '';
      state.forEach(function (item, i) {
        var row = el('div', { class: 'be-rep__row' });
        var head = el('div', { class: 'be-rep__head' });
        head.appendChild(el('span', { class: 'be-rep__num', text: String(i + 1) }));
        var tools = el('span', { class: 'be-rep__tools' });
        [['↑', 'Move up', -1], ['↓', 'Move down', 1]].forEach(function (cfg) {
          var b = el('button', { type: 'button', title: cfg[1], text: cfg[0] });
          b.disabled = (cfg[2] < 0 && i === 0) || (cfg[2] > 0 && i === state.length - 1);
          b.onclick = function () {
            var j = i + cfg[2];
            var tmp = state[i]; state[i] = state[j]; state[j] = tmp;
            draw(); onChange();
          };
          tools.appendChild(b);
        });
        var del = el('button', { type: 'button', title: 'Remove', class: 'is-danger', text: '✕' });
        del.onclick = function () { state.splice(i, 1); draw(); onChange(); };
        tools.appendChild(del);
        head.appendChild(tools);
        row.appendChild(head);
        fields.forEach(function (f) {
          var control = f.rows ? textarea(item[f.key], f.rows, f.placeholder) : input(item[f.key], f.placeholder);
          control.oninput = function () { item[f.key] = control.value; onChange(); };
          row.appendChild(field(f.label, control));
        });
        list.appendChild(row);
      });
    }
    var add = el('button', { type: 'button', class: 'btn secondary btn--compact', text: '+ ' + addLabel });
    add.onclick = function () {
      var blank = {};
      fields.forEach(function (f) { blank[f.key] = ''; });
      state.push(blank);
      draw(); onChange();
      var last = list.lastElementChild && list.lastElementChild.querySelector('input,textarea');
      if (last) last.focus();
    };
    draw();
    root.appendChild(list);
    root.appendChild(add);
    return { el: root, read: function () { return state.map(function (item) { return Object.assign({}, item); }); } };
  }

  /* Spreadsheet-style grid for tables; paste tab-separated rows straight from Excel / Sheets. */
  function tableEditor(value, onChange) {
    var state = {
      head: (value.head || []).slice(),
      rows: (value.rows || []).map(function (r) { return r.slice(); }),
    };
    var root = el('div', { class: 'be-tbl' });
    var wrap = el('div', { class: 'be-tbl__scroll' });
    var grid = el('table', { class: 'be-tbl__grid' });
    function width() {
      return Math.max(1, state.head.length, state.rows.reduce(function (m, r) { return Math.max(m, r.length); }, 0));
    }
    function sync() {
      var w = width();
      while (state.head.length < w) state.head.push('');
      state.rows.forEach(function (r) { while (r.length < w) r.push(''); });
    }
    function read() {
      Array.prototype.forEach.call(grid.querySelectorAll('[data-r]'), function (cell) {
        var r = parseInt(cell.dataset.r, 10);
        var c = parseInt(cell.dataset.c, 10);
        var html = cleanCell(cell.innerHTML);
        if (r < 0) state.head[c] = html; else state.rows[r][c] = html;
      });
    }
    function cell(tag, html, r, c) {
      var node = el(tag, { contenteditable: 'true', 'data-r': String(r), 'data-c': String(c) }, html);
      node.oninput = function () { read(); onChange(); };
      node.onpaste = function (event) {
        var text = event.clipboardData && event.clipboardData.getData('text/plain');
        if (!text || (text.indexOf('\t') < 0 && text.indexOf('\n') < 0)) return;
        event.preventDefault();
        read();
        var pasted = text.replace(/\r/g, '').replace(/\n$/, '').split('\n').map(function (l) { return l.split('\t'); });
        pasted.forEach(function (cols, i) {
          var rr = r + i;
          cols.forEach(function (val, j) {
            var cc = c + j;
            while (state.head.length <= cc) state.head.push('');
            if (rr < 0) { state.head[cc] = esc(val.trim()); return; }
            while (state.rows.length <= rr) state.rows.push([]);
            state.rows[rr][cc] = esc(val.trim());
          });
        });
        sync(); draw(); onChange();
      };
      return node;
    }
    function draw() {
      sync();
      grid.innerHTML = '';
      var w = width();
      var thead = el('thead');
      var hr = el('tr');
      for (var c = 0; c < w; c++) hr.appendChild(cell('th', state.head[c], -1, c));
      hr.appendChild(el('th', { class: 'be-tbl__corner' }));
      thead.appendChild(hr);
      var tools = el('tr', { class: 'be-tbl__coltools' });
      for (var k = 0; k < w; k++) {
        var td = el('td');
        var del = el('button', { type: 'button', title: 'Delete column', class: 'is-danger', text: '✕ col' });
        del.disabled = w === 1;
        (function (col) {
          del.onclick = function () {
            read();
            state.head.splice(col, 1);
            state.rows.forEach(function (r) { r.splice(col, 1); });
            draw(); onChange();
          };
        })(k);
        td.appendChild(del);
        tools.appendChild(td);
      }
      tools.appendChild(el('td'));
      thead.appendChild(tools);
      grid.appendChild(thead);
      var tbody = el('tbody');
      state.rows.forEach(function (row, r) {
        var tr = el('tr');
        for (var c2 = 0; c2 < w; c2++) tr.appendChild(cell('td', row[c2], r, c2));
        var tdx = el('td', { class: 'be-tbl__rowtool' });
        var delr = el('button', { type: 'button', title: 'Delete row', class: 'is-danger', text: '✕' });
        delr.onclick = function () { read(); state.rows.splice(r, 1); draw(); onChange(); };
        tdx.appendChild(delr);
        tr.appendChild(tdx);
        tbody.appendChild(tr);
      });
      grid.appendChild(tbody);
    }
    var actions = el('div', { class: 'be-tbl__actions' });
    var addRow = el('button', { type: 'button', class: 'btn secondary btn--compact', text: '+ Row' });
    addRow.onclick = function () { read(); state.rows.push([]); draw(); onChange(); };
    var addCol = el('button', { type: 'button', class: 'btn secondary btn--compact', text: '+ Column' });
    addCol.onclick = function () { read(); state.head.push(''); draw(); onChange(); };
    actions.appendChild(addRow);
    actions.appendChild(addCol);
    actions.appendChild(el('span', { class: 'be-hint', text: 'Top row is the header. Tip: copy cells from Excel or Google Sheets and paste into any cell.' }));
    draw();
    wrap.appendChild(grid);
    root.appendChild(wrap);
    root.appendChild(actions);
    return { el: root, read: function () { read(); return { head: state.head.slice(), rows: state.rows.map(function (r) { return r.slice(); }) }; } };
  }

  var TYPES = {
    table: {
      label: 'Table', icon: '▦', selector: 'table',
      hint: 'Comparison tables, price lists, schedules.',
      defaults: function () { return { head: ['Option', 'Price', 'Notes'], rows: [['', '', ''], ['', '', '']] }; },
      parse: function (node) {
        var trs = Array.prototype.slice.call(node.querySelectorAll('tr'));
        var headRow = node.querySelector('thead tr');
        if (!headRow && trs.length && trs[0].querySelectorAll('td').length === 0) headRow = trs[0];
        var cells = function (tr) {
          return Array.prototype.map.call(tr.querySelectorAll('th,td'), function (c) { return cleanCell(c.innerHTML); });
        };
        return {
          head: headRow ? cells(headRow) : [],
          rows: trs.filter(function (tr) { return tr !== headRow; }).map(cells),
        };
      },
      html: function (v) {
        var head = (v.head || []);
        var hasHead = head.some(function (h) { return String(h || '').trim(); });
        var out = '<table>';
        if (hasHead) out += '<thead><tr>' + head.map(function (h) { return '<th>' + (h || '') + '</th>'; }).join('') + '</tr></thead>';
        out += '<tbody>' + (v.rows || []).filter(function (r) {
          return r.some(function (c) { return String(c || '').trim(); });
        }).map(function (r) {
          return '<tr>' + r.map(function (c) { return '<td>' + (c || '') + '</td>'; }).join('') + '</tr>';
        }).join('') + '</tbody></table>';
        return out;
      },
      meta: function (v) {
        var cols = Math.max((v.head || []).length, (v.rows || [])[0] ? v.rows[0].length : 0);
        return cols + ' columns × ' + (v.rows || []).length + ' rows';
      },
      form: function (v, onChange) { return tableEditor(v, onChange); },
    },
    summary: {
      label: 'Summary box', icon: '☰', selector: 'div.blog-summary',
      hint: 'Highlighted “Article Summary” box with key facts.',
      defaults: function () { return { title: 'Article Summary:', body: '', items: [] }; },
      parse: function (node) {
        var ps = Array.prototype.slice.call(node.querySelectorAll('p'));
        var strong = ps[0] && ps[0].querySelector('strong');
        var title = textOf(strong);
        var body = [ps[0] ? restAfter(ps[0], title) : ''].concat(ps.slice(1).map(textOf)).filter(Boolean).join('\n\n');
        return {
          title: title,
          body: body,
          items: Array.prototype.map.call(node.querySelectorAll('li'), textOf).filter(Boolean),
        };
      },
      html: function (v) {
        var parts = paragraphs(v.body);
        var out = '<div class="blog-summary">';
        if (v.title || parts.length) {
          out += '<p>' + (v.title ? '<strong>' + esc(v.title) + '</strong> ' : '') + esc(parts.shift() || '') + '</p>';
        }
        parts.forEach(function (p) { out += '<p>' + esc(p) + '</p>'; });
        var items = (v.items || []).filter(Boolean);
        if (items.length) out += '<ul>' + items.map(function (i) { return '<li>' + esc(i) + '</li>'; }).join('') + '</ul>';
        return out + '</div>';
      },
      meta: function (v) { return (v.items || []).length + ' key points'; },
      form: function (v, onChange) {
        var title = input(v.title, 'Article Summary:');
        var body = textarea(v.body, 4, 'One or two sentences that answer the reader’s question.');
        var items = textarea((v.items || []).join('\n'), 6, 'One key fact per line');
        [title, body, items].forEach(function (c) { c.oninput = onChange; });
        var root = el('div');
        root.appendChild(field('Heading', title));
        root.appendChild(field('Summary', body, 'Blank line = new paragraph.'));
        root.appendChild(field('Key points', items, 'Each line becomes a bullet.'));
        return { el: root, read: function () { return { title: title.value.trim(), body: body.value.trim(), items: lines(items.value) }; } };
      },
    },
    cta: {
      label: 'Buy button', icon: '➜', selector: 'p.blog-cta',
      hint: 'Green call-to-action button linking to an event or team page.',
      defaults: function () { return { label: 'Buy Tickets', href: '/' }; },
      parse: function (node) {
        var a = node.querySelector('a');
        return { label: textOf(a || node), href: a ? a.getAttribute('href') || '' : '' };
      },
      html: function (v) {
        return '<p class="blog-cta"><a href="' + esc(v.href || '/') + '">' + esc(v.label || 'Buy Tickets') + '</a></p>';
      },
      meta: function (v) { return v.href || ''; },
      form: function (v, onChange) {
        var label = input(v.label, 'Buy Arsenal Tickets');
        var href = input(v.href, '/arsenal-tickets');
        label.oninput = onChange; href.oninput = onChange;
        var root = el('div');
        root.appendChild(field('Button text', label));
        root.appendChild(field('Link', href, 'Site path like /arsenal-tickets, or a full https:// URL.'));
        return { el: root, read: function () { return { label: label.value.trim(), href: href.value.trim() }; } };
      },
    },
    steps: {
      label: 'Steps', icon: '①', selector: 'ol.blog-steps',
      hint: 'Numbered how-to steps shown as cards.',
      defaults: function () { return { items: [{ title: 'Find your event', text: '' }, { title: 'Choose your seats', text: '' }, { title: 'Checkout', text: '' }] }; },
      parse: function (node) {
        return {
          items: Array.prototype.map.call(node.querySelectorAll('li'), function (li) {
            var title = textOf(li.querySelector('strong'));
            return { title: title, text: restAfter(li, title) };
          }),
        };
      },
      html: function (v) {
        return '<ol class="blog-steps">' + (v.items || []).filter(function (s) { return s.title || s.text; }).map(function (s) {
          return '<li>' + (s.title ? '<strong>' + esc(s.title) + '</strong>' + (s.text ? ' ' : '') : '') + esc(s.text || '') + '</li>';
        }).join('') + '</ol>';
      },
      meta: function (v) { return (v.items || []).length + ' steps'; },
      form: function (v, onChange) {
        return repeater(v.items || [], [
          { key: 'title', label: 'Step title', placeholder: 'Find your fixture' },
          { key: 'text', label: 'Details', rows: 2, placeholder: 'What the reader does in this step' },
        ], 'Add step', onChange);
      },
      wrap: function (items) { return { items: items }; },
    },
    faq: {
      label: 'FAQs', icon: '?', selector: 'div.blog-faq',
      hint: 'Expandable questions and answers.',
      defaults: function () { return { items: [{ q: '', a: '' }] }; },
      parse: function (node) {
        return {
          items: Array.prototype.map.call(node.querySelectorAll('details'), function (d) {
            var q = textOf(d.querySelector('summary'));
            var ps = Array.prototype.map.call(d.querySelectorAll('p'), textOf).filter(Boolean);
            return { q: q, a: ps.length ? ps.join('\n\n') : restAfter(d, q) };
          }),
        };
      },
      html: function (v) {
        return '<div class="blog-faq">' + (v.items || []).filter(function (f) { return f.q; }).map(function (f) {
          return '<details><summary>' + esc(f.q) + '</summary>' + paragraphs(f.a).map(function (p) { return '<p>' + esc(p) + '</p>'; }).join('') + '</details>';
        }).join('') + '</div>';
      },
      meta: function (v) { return (v.items || []).length + ' questions'; },
      form: function (v, onChange) {
        return repeater(v.items || [], [
          { key: 'q', label: 'Question', placeholder: 'Can I buy tickets without membership?' },
          { key: 'a', label: 'Answer', rows: 3, placeholder: 'Blank line = new paragraph' },
        ], 'Add question', onChange);
      },
      wrap: function (items) { return { items: items }; },
    },
    sources: {
      label: 'Sources', icon: '❝', selector: 'p.blog-sources',
      hint: 'Small print citing where facts and prices came from.',
      defaults: function () { return { text: 'Sources: ' }; },
      parse: function (node) { return { text: textOf(node) }; },
      html: function (v) { return '<p class="blog-sources">' + esc(v.text || '') + '</p>'; },
      meta: function () { return ''; },
      form: function (v, onChange) {
        var text = textarea(v.text, 3, 'Sources: club price list, official statements…');
        text.oninput = onChange;
        var root = el('div');
        root.appendChild(field('Sources note', text));
        return { el: root, read: function () { return { text: text.value.trim() }; } };
      },
    },
  };

  function paint(node, type, value) {
    var def = TYPES[type];
    node.innerHTML =
      '<div class="be-block__bar">' +
        '<span class="be-block__tag">' + def.icon + ' ' + esc(def.label) + '</span>' +
        '<span class="be-block__meta">' + esc(def.meta(value)) + '</span>' +
        '<span class="be-block__actions">' +
          '<button type="button" data-be-act="edit">Edit</button>' +
          '<button type="button" data-be-act="up" title="Move up">↑</button>' +
          '<button type="button" data-be-act="down" title="Move down">↓</button>' +
          '<button type="button" data-be-act="remove" title="Remove block" class="is-danger">✕</button>' +
        '</span>' +
      '</div>' +
      '<div class="be-block__body blog-prose">' + def.html(value) + '</div>';
  }

  function register(Quill) {
    var BlockEmbed = Quill.import('blots/block/embed');
    Object.keys(TYPES).forEach(function (type) {
      var def = TYPES[type];
      class Block extends BlockEmbed {
        static create(value) {
          var node = super.create();
          var data = value && typeof value === 'object' ? value : def.defaults();
          node.setAttribute('contenteditable', 'false');
          node.dataset.beType = type;
          node.dataset.value = JSON.stringify(data);
          paint(node, type, data);
          return node;
        }
        static value(node) {
          try { return JSON.parse(node.dataset.value || ''); } catch (e) { return def.defaults(); }
        }
        html() { return def.html(Block.value(this.domNode)); }
      }
      Block.blotName = 'be-' + type;
      Block.tagName = 'DIV';
      Block.className = 'be-block--' + type;
      Quill.register(Block, true);
    });
  }

  function addMatchers(quill, Quill) {
    var Delta = Quill.import('delta');
    Object.keys(TYPES).forEach(function (type) {
      quill.clipboard.addMatcher(TYPES[type].selector, function (node) {
        var insert = {};
        insert['be-' + type] = TYPES[type].parse(node);
        return new Delta().insert(insert);
      });
    });
  }

  /* Modal with the block form on top and a live preview of the final markup below. */
  var modal;
  function openModal(type, value, onSave) {
    var def = TYPES[type];
    if (!modal) {
      modal = el('div', { class: 'be-modal', hidden: '' });
      modal.innerHTML =
        '<div class="be-modal__panel" role="dialog" aria-modal="true" aria-labelledby="be-modal-title">' +
          '<header class="be-modal__head"><div><h3 id="be-modal-title"></h3><p class="be-muted" data-m="hint"></p></div>' +
          '<button type="button" class="be-modal__x" data-m="close" aria-label="Close">✕</button></header>' +
          '<div class="be-modal__body" data-m="body"></div>' +
          '<div class="be-modal__pv"><span class="be-label">Preview on the article page</span><div class="blog-prose" data-m="preview"></div></div>' +
          '<footer class="be-modal__foot"><button type="button" class="btn secondary" data-m="close">Cancel</button>' +
          '<button type="button" class="btn" data-m="save">Save block</button></footer>' +
        '</div>';
      document.body.appendChild(modal);
      modal.addEventListener('click', function (e) {
        if (e.target === modal || e.target.closest('[data-m="close"]')) closeModal();
      });
      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && modal && !modal.hidden) closeModal();
      });
    }
    var body = modal.querySelector('[data-m="body"]');
    var preview = modal.querySelector('[data-m="preview"]');
    modal.querySelector('#be-modal-title').textContent = def.icon + ' ' + def.label;
    modal.querySelector('[data-m="hint"]').textContent = def.hint;
    body.innerHTML = '';
    var form;
    var read = function () {
      var out = form.read();
      return def.wrap ? def.wrap(out) : out;
    };
    var refresh = function () { preview.innerHTML = def.html(read()); };
    form = def.form(JSON.parse(JSON.stringify(value)), function () { refresh(); });
    body.appendChild(form.el);
    refresh();
    modal.querySelector('[data-m="save"]').onclick = function () {
      onSave(read());
      closeModal();
    };
    modal.hidden = false;
    document.body.classList.add('be-modal-open');
    var first = body.querySelector('input,textarea,[contenteditable]');
    if (first) setTimeout(function () { first.focus(); }, 30);
  }
  function closeModal() {
    if (!modal) return;
    modal.hidden = true;
    document.body.classList.remove('be-modal-open');
  }

  function attach(quill, Quill) {
    addMatchers(quill, Quill);

    function lineStart(index) {
      var line = quill.getLine(index)[0];
      return line ? quill.getIndex(line) : index;
    }
    function move(index, type, value, dir) {
      if (dir < 0) {
        if (index === 0) return;
        var target = lineStart(index - 1);
        quill.deleteText(index, 1, 'user');
        quill.insertEmbed(target, 'be-' + type, value, 'user');
      } else {
        var next = quill.getLine(index + 1)[0];
        if (!next || index + 1 >= quill.getLength() - 1) return;
        var len = next.length();
        quill.deleteText(index, 1, 'user');
        quill.insertEmbed(index + len, 'be-' + type, value, 'user');
      }
    }

    quill.root.addEventListener('mousedown', function (e) {
      if (e.target.closest('[data-be-type]')) e.preventDefault();
    });
    quill.root.addEventListener('click', function (e) {
      var node = e.target.closest('[data-be-type]');
      if (!node) return;
      e.preventDefault();
      var blot = Quill.find(node);
      if (!blot) return;
      var index = quill.getIndex(blot);
      var type = node.dataset.beType;
      var value = JSON.parse(node.dataset.value || '{}');
      var btn = e.target.closest('[data-be-act]');
      var act = btn ? btn.dataset.beAct : 'edit';
      if (act === 'remove') {
        if (window.confirm('Remove this ' + TYPES[type].label.toLowerCase() + '?')) quill.deleteText(index, 1, 'user');
      } else if (act === 'up' || act === 'down') {
        move(index, type, value, act === 'up' ? -1 : 1);
      } else {
        openModal(type, value, function (next) {
          quill.deleteText(index, 1, 'user');
          quill.insertEmbed(index, 'be-' + type, next, 'user');
        });
      }
    });

    return {
      insert: function (type) {
        var range = quill.getSelection(true) || { index: quill.getLength() - 1 };
        openModal(type, TYPES[type].defaults(), function (value) {
          quill.insertEmbed(range.index, 'be-' + type, value, 'user');
          quill.setSelection(range.index + 1, 0, 'user');
        });
      },
    };
  }

  window.BlogBlocks = {
    register: register,
    attach: attach,
    types: TYPES,
    paint: paint,
    openModal: openModal,
    closeModal: closeModal,
  };
})();
