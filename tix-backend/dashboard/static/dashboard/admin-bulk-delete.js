/* Bulk removal of CMS cards only. Catalog source records are never deleted here. */
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('table').forEach(table => {
    if (table.querySelector('[name="entries"], [data-bulk-key]')) return;
    const rows = [...table.querySelectorAll('tbody tr')].map(row => {
      const link = [...row.querySelectorAll('a[href]')].find(a => /^\/admin\/cms\/(?:section-items|nav-items)\/\d+\/delete\/$/.test(new URL(a.href).pathname));
      return link ? {row, url:link.href} : null;
    }).filter(Boolean);
    if (!rows.length) return;
    const bar = document.createElement('div'); bar.className = 'cms-actions';
    const all = document.createElement('input'); all.type = 'checkbox'; all.setAttribute('aria-label', 'Select all CMS items');
    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn secondary'; button.textContent = 'Delete selected CMS items';
    const status = document.createElement('span'); status.setAttribute('role','status');
    rows.forEach(entry => {
      entry.check = document.createElement('input'); entry.check.type = 'checkbox'; entry.check.setAttribute('aria-label', 'Select CMS item');
      const cell = document.createElement('td'); cell.className = 'cms-selection-cell'; cell.append(entry.check); entry.row.prepend(cell);
    });
    const header = table.querySelector('thead tr');
    if (header) { const cell = document.createElement('th'); cell.className = 'cms-selection-cell'; cell.append(all); header.prepend(cell); }
    all.onchange = () => rows.forEach(entry => entry.check.checked = all.checked);
    button.onclick = async () => {
      const chosen = rows.filter(entry => entry.check.checked);
      if (!chosen.length || !window.confirm(`Remove these ${chosen.length} selected CMS items? Catalogue records will be preserved.`)) return;
      button.disabled = true;
      let done = 0;
      try {
        for (const entry of chosen) {
          const confirmation = await fetch(entry.url, {credentials:'same-origin'});
          if (!confirmation.ok) throw new Error('Could not open deletion form');
          const doc = new DOMParser().parseFromString(await confirmation.text(), 'text/html');
          const form = [...doc.forms].find(form => form.method.toLowerCase() === 'post' && form.querySelector('[name=csrfmiddlewaretoken]'));
          if (!form) throw new Error('Deletion requires a valid admin session');
          const response = await fetch(entry.url, {method:'POST', credentials:'same-origin', body:new FormData(form)});
          if (!response.ok) throw new Error('Deletion failed');
          entry.row.remove(); status.textContent = `${++done} of ${chosen.length} removed`;
        }
        location.reload();
      } catch (error) { status.textContent = error.message + '. Refresh to check saved changes.'; }
      finally { button.disabled = false; }
    };
    if (!header) bar.append(all);
    bar.append(button, status); table.before(bar);
  });
});
