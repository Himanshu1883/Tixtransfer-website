(() => {
  function setup() {
    document.querySelectorAll('textarea[data-table-html]').forEach(field => {
      if (field.dataset.tableInputReady) return;
      field.dataset.tableInputReady = '1';
      const preview = document.createElement('div');
      preview.className = 'cms-table-preview';
      preview.style.cssText = 'overflow:auto;max-height:420px;margin:8px 0;border:1px solid #ddd;border-radius:6px;padding:10px';
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'btn secondary'; button.textContent = 'Preview table';
      const status = document.createElement('p'); status.className = 'muted'; status.setAttribute('role', 'status');
      const allowed = new Set(['TABLE','CAPTION','THEAD','TBODY','TFOOT','TR','TD','TH','A','STRONG','B','EM','I','BR','SPAN','P']);
      // Build an inert preview: never insert pasted HTML into the live document.
      function copy(node) {
        if (node.nodeType === Node.TEXT_NODE) return document.createTextNode(node.textContent);
        if (node.nodeType !== Node.ELEMENT_NODE || !allowed.has(node.tagName)) return document.createTextNode('');
        const el = document.createElement(node.tagName.toLowerCase());
        if (['TD','TH'].includes(node.tagName)) {
          el.style.cssText = 'border:1px solid #ddd;padding:8px;text-align:left;white-space:normal';
          ['colspan','rowspan'].forEach(key => {if (/^[1-9][0-9]{0,2}$/.test(node.getAttribute(key) || '')) el.setAttribute(key,node.getAttribute(key));});
        }
        if (node.tagName === 'A') {el.style.cssText='color:#2563eb;text-decoration:underline'; el.title=node.getAttribute('href') || '';}
        if (node.tagName === 'TABLE') el.style.cssText='border-collapse:collapse;min-width:100%';
        node.childNodes.forEach(child => el.append(copy(child)));
        return el;
      }
      button.addEventListener('click', () => {
        const parsed = new DOMParser().parseFromString(field.value, 'text/html');
        const tables = Array.from(parsed.querySelectorAll('table')).filter(t => !t.parentElement.closest('table'));
        preview.replaceChildren(...tables.map(copy));
        preview.hidden = !tables.length;
        status.textContent = tables.length ? 'Preview only. Save to apply. Links are inactive here.' : 'Paste a complete <table>…</table> to preview.';
      });
      field.addEventListener('input', () => {preview.hidden = true; status.textContent = 'Changes not saved. Preview the table, then save.';});
      preview.hidden = true;
      field.after(button, status, preview);
      if (field.value.trim()) button.click();
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup); else setup();
})();
