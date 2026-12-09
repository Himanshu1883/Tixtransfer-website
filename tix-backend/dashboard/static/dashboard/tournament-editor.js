(() => {
  const form = document.getElementById('te-content-form');
  if (!form) return;
  let dirty = false, orderDirty = false;
  const saveStatus = document.getElementById('te-save-status');
  form.addEventListener('input', () => {dirty = true; saveStatus.textContent = 'Unsaved changes';});
  form.addEventListener('change', () => {dirty = true; saveStatus.textContent = 'Unsaved changes';});
  form.addEventListener('submit', () => {dirty = false;});
  window.addEventListener('beforeunload', e => {if (dirty || orderDirty) {e.preventDefault(); e.returnValue = '';}});
  const list = document.getElementById('te-sections');
  const orderButton = document.getElementById('te-save-order');
  const orderStatus = document.getElementById('te-order-status');
  const rows = () => Array.from(list.querySelectorAll('li[data-id]'));
  const markOrder = () => {orderDirty = true; orderButton.disabled = false; orderStatus.textContent = 'Order changed. Save section order to apply.';};
  const selected = list.querySelector('.te-selected');
  const position = document.getElementById('te-position');
  if (selected && position) position.value = rows().indexOf(selected) + 1;
  document.getElementById('te-search').addEventListener('input', e => {
    rows().forEach(row => row.hidden = !row.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
  });
  let dragging;
  list.addEventListener('dragstart', e => {
    if (!e.target.classList.contains('te-handle')) return;
    dragging = e.target.closest('li'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', dragging.dataset.id);
  });
  list.addEventListener('dragover', e => {
    const row = e.target.closest('li[data-id]');
    if (!dragging || !row || row === dragging) return;
    e.preventDefault();
    list.insertBefore(dragging, e.clientY < row.getBoundingClientRect().top + row.offsetHeight / 2 ? row : row.nextSibling);
    markOrder();
  });
  list.addEventListener('drop', e => {e.preventDefault(); dragging = null;});
  list.addEventListener('dragend', () => dragging = null);
  list.addEventListener('keydown', e => {
    if (!e.altKey || !['ArrowUp','ArrowDown'].includes(e.key) || !e.target.classList.contains('te-handle')) return;
    e.preventDefault(); const row = e.target.closest('li');
    if (e.key === 'ArrowUp' && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
    if (e.key === 'ArrowDown' && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
    e.target.focus(); markOrder();
  });
  document.getElementById('te-move')?.addEventListener('click', () => {
    if (!selected) {orderStatus.textContent = 'Select a section first.'; return;}
    if (!position.reportValidity()) return;
    const target = Math.max(0, Math.min(rows().length - 1, Number(position.value) - 1));
    const remaining = rows().filter(row => row !== selected);
    list.insertBefore(selected, remaining[target] || null); markOrder();
  });
  orderButton?.addEventListener('click', async () => {
    orderButton.disabled = true; orderStatus.textContent = 'Saving order…';
    try {
      const response = await fetch(list.dataset.reorderUrl, {method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':form.querySelector('[name=csrfmiddlewaretoken]').value},body:JSON.stringify({order:rows().map(row=>Number(row.dataset.id))})});
      const result = await response.json();
      if (!response.ok || !result.data) throw Error(result.error || 'Could not save order. Please try again.');
      orderDirty = false; orderStatus.textContent = 'Section order saved.';
    } catch (error) {orderStatus.textContent = error.message; orderButton.disabled = false;}
  });
  // Keep the textarea as the no-JavaScript fallback and submitted form field.
  function enhanceTable(field) {
    if (field.dataset.tableReady) {field.hidden = true; field.nextElementSibling.hidden = false; return;}
    field.dataset.tableReady = 'true';
    const wrap = document.createElement('div'); wrap.className = 'te-table';
    const table = document.createElement('table'); wrap.append(table);
    const sync = () => {field.value = Array.from(table.rows).map(row => Array.from(row.querySelectorAll('input')).map(cell=>cell.value).join('\t')).join('\n'); field.dispatchEvent(new Event('input',{bubbles:true}));};
    const addRow = values => {
      const row = table.insertRow();
      values.forEach((value, i) => {const input = document.createElement('input'); input.value = value; input.setAttribute('aria-label',`Row ${table.rows.length}, column ${i+1}`); input.addEventListener('input',sync); row.insertCell().append(input);});
      const remove = document.createElement('button'); remove.type='button'; remove.className='btn secondary'; remove.textContent='Remove row'; remove.addEventListener('click',()=>{row.remove();sync();}); row.insertCell().append(remove);
    };
    const values = field.value.split('\n').map(row=>row.split('\t'));
    values.forEach(addRow);
    const add = document.createElement('button'); add.type='button'; add.className='btn secondary'; add.textContent='+ Add row'; add.addEventListener('click',()=>{addRow(Array(table.rows[0]?.querySelectorAll('input').length || 2).fill(''));sync();});
    const addColumn = document.createElement('button'); addColumn.type='button'; addColumn.className='btn secondary'; addColumn.textContent='+ Add column';
    addColumn.addEventListener('click',()=>{Array.from(table.rows).forEach((row,index)=>{const input=document.createElement('input');input.setAttribute('aria-label',`Row ${index+1}, column ${row.cells.length}`);input.addEventListener('input',sync);row.insertCell(row.cells.length-1).append(input);});sync();});
    wrap.append(add, addColumn); field.after(wrap); field.hidden = true;
  }
  form.querySelectorAll('textarea[data-block-kind=table]').forEach(enhanceTable);
  const additionalEditors = [];
  function richHtml(editor) {
    return typeof editor.getSemanticHTML === 'function' ? editor.getSemanticHTML() : editor.root.innerHTML;
  }
  function enhanceRichText(field) {
    if (!window.Quill || field.dataset.richReady) return null;
    field.dataset.richReady = 'true';
    const wrap = document.createElement('div'); wrap.className = 'te-rich-wrap';
    const editorNode = document.createElement('div'); editorNode.className = 'te-rich-canvas';
    const previewButton = document.createElement('button'); previewButton.type = 'button'; previewButton.className = 'btn secondary te-rich-preview-toggle'; previewButton.textContent = 'Preview';
    const preview = document.createElement('iframe'); preview.className = 'te-rich-preview'; preview.title = 'Formatted text preview'; preview.setAttribute('sandbox', ''); preview.hidden = true;
    wrap.append(editorNode, previewButton, preview); field.after(wrap); field.hidden = true;
    const editor = new window.Quill(editorNode, {
      theme: 'snow',
      modules: {toolbar: [[{header:[2,3,4,false]}],['bold','italic','underline','strike'],[{list:'ordered'},{list:'bullet'}],['blockquote','link'],['clean']]},
      formats: ['header','bold','italic','underline','strike','list','blockquote','link']
    });
    field._quillEditor = editor;
    if (field.value.trim()) editor.clipboard.dangerouslyPasteHTML(field.value, 'silent');
    const sync = () => {field.value = richHtml(editor); field.dispatchEvent(new Event('input',{bubbles:true})); preview.hidden = true;};
    editor.on('text-change', sync);
    previewButton.addEventListener('click', () => {
      if (!preview.hidden) {preview.hidden = true; previewButton.textContent = 'Preview'; return;}
      preview.srcdoc = '<!doctype html><meta charset="utf-8"><style>body{font:15px/1.7 system-ui,sans-serif;color:#17211b;padding:16px}table{border-collapse:collapse}td,th{border:1px solid #ccd5cf;padding:6px}</style>' + richHtml(editor);
      preview.hidden = false; previewButton.textContent = 'Hide preview';
    });
    return editor;
  }
  const richFields = Array.from(form.querySelectorAll('textarea[data-rich-text]'));
  richFields.forEach(enhanceRichText);
  document.getElementById('te-add-text')?.addEventListener('click', () => {
    const holder = document.createElement('div'); holder.className = 'te-field te-extra-rich-field';
    const label = document.createElement('label'); label.textContent = `Additional paragraph ${additionalEditors.length + 1}`;
    const textarea = document.createElement('textarea'); textarea.rows = 4; textarea.className = 'input'; textarea.setAttribute('data-rich-text','');
    const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'btn secondary te-remove-text'; remove.textContent = 'Remove paragraph';
    remove.addEventListener('click', () => {const index = additionalEditors.findIndex(entry => entry.field === textarea); if (index >= 0) additionalEditors.splice(index,1); holder.remove();});
    holder.append(label,textarea,remove); document.getElementById('te-add-text').before(holder);
    const editor = enhanceRichText(textarea);
    additionalEditors.push({field:textarea,editor});
    editor?.focus();
  });
  form.addEventListener('submit', () => {
    if (window.Quill) {
      richFields.forEach(field => {if (field._quillEditor) field.value = richHtml(field._quillEditor);});
      additionalEditors.forEach(entry => {if (entry.editor) entry.field.value = richHtml(entry.editor);});
    }
    const hidden = form.querySelector('[name="additional_text_blocks"]');
    if (hidden) hidden.value = JSON.stringify(additionalEditors.map(entry => entry.field.value));
  });
  const format = document.getElementById('id_content_format');
  const body = document.getElementById('id_body');
  function syncFormat() {
    if (!format || !body) return;
    if (format.value === 'table') {
      if (!body.value.trim()) body.value = 'Column 1\tColumn 2\n\t';
      enhanceTable(body);
    } else if (body.dataset.tableReady) {body.hidden = false; body.nextElementSibling.hidden = true;}
  }
  format?.addEventListener('change',syncFormat); syncFormat();
  document.getElementById('te-add-faq')?.addEventListener('click', () => {
    const total = document.getElementById('id_faq-TOTAL_FORMS');
    const holder = document.createElement('div'); holder.innerHTML = document.getElementById('te-faq-empty').innerHTML.replaceAll('__prefix__', total.value);
    document.getElementById('te-faq-rows').append(...holder.childNodes); total.value = Number(total.value)+1;
    document.getElementById('te-faq-rows').lastElementChild.querySelector('input:not([type=hidden])')?.focus();
  });
  form.querySelectorAll('.errorlist').forEach(error => {let parent=error.parentElement;while(parent){if(parent.tagName==='DETAILS')parent.open=true;parent=parent.parentElement;}});
  if (form.querySelector('.errorlist')) {dirty = true; saveStatus.textContent = 'Changes not saved';}
  if (window.matchMedia('(max-width:720px)').matches) document.getElementById('te-section-list').open = false;
})();
