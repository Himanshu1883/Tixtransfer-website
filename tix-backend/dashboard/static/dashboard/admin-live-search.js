/* Progressive enhancement for server-backed admin GET search forms. */
(() => {
  const main = document.querySelector('main.main');
  if (!main) return;
  let timer, controller, version = 0;
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  status.style.cssText = 'position:fixed;bottom:16px;right:20px;padding:8px 14px;background:#fff;border:1px solid #ddd;border-radius:8px;z-index:1000';
  status.hidden = true;
  document.body.append(status);

  function eligible(form) {
    if (!form || form.method.toLowerCase() !== 'get' || form.closest('[data-live-search="off"]')) return false;
    const url = new URL(form.action || location.href);
    return url.origin === location.origin && url.pathname === location.pathname && form.querySelector('input[type="search"][name]');
  }

  // Retain existing controls/listeners, focus and open menus while updating results.
  function reconcile(current, incoming) {
    if (current.nodeType !== incoming.nodeType || current.nodeName !== incoming.nodeName ||
        (current.nodeType === 1 && current.id !== incoming.id)) {
      current.replaceWith(incoming.cloneNode(true));
      return;
    }
    if (current.nodeType !== 1) {
      if (current.nodeValue !== incoming.nodeValue) current.nodeValue = incoming.nodeValue;
      return;
    }
    if (current.matches('script:not([type="application/json"]), dialog, form[method="post"], [data-live-search="preserve"]')) return;
    const interactive = current.matches('input, select, textarea');
    const keptClasses = [...current.classList].filter(c => ['is-grid', 'is-cards', 'is-active'].includes(c));
    for (const attr of [...current.attributes]) {
      if (!incoming.hasAttribute(attr.name) && !['open', 'aria-busy'].includes(attr.name)) current.removeAttribute(attr.name);
    }
    for (const attr of incoming.attributes) current.setAttribute(attr.name, attr.value);
    keptClasses.forEach(c => current.classList.add(c));
    if (interactive) {
      if (current.matches('select')) {
        current.replaceChildren(...[...incoming.childNodes].map(node => node.cloneNode(true)));
        current.value = incoming.value;
      } else if (current.matches('input[type="checkbox"], input[type="radio"]')) {
        current.checked = incoming.checked;
      }
      return;
    }
    let index = 0;
    while (index < incoming.childNodes.length) {
      const next = incoming.childNodes[index];
      if (!current.childNodes[index]) current.append(next.cloneNode(true));
      else reconcile(current.childNodes[index], next);
      index++;
    }
    while (current.childNodes.length > index) current.lastChild.remove();
  }

  function urlFor(form) {
    const url = new URL(location.href);
    const data = new FormData(form);
    for (const name of new Set([...form.elements].filter(el => el.name && !el.disabled).map(el => el.name))) {
      url.searchParams.delete(name);
      for (const value of data.getAll(name)) if (typeof value === 'string' && value) url.searchParams.append(name, value);
    }
    for (const name of ['page', 'issues_page', 'translations_page', 'routes_page', 'events_page']) url.searchParams.delete(name);
    return url;
  }

  async function load(form, token) {
    const url = urlFor(form);
    const requestController = new AbortController();
    controller = requestController;
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; requestController.abort(); }, 15000);
    main.setAttribute('aria-busy', 'true');
    status.textContent = 'Searching…'; status.hidden = false;
    try {
      const response = await fetch(url, {signal: requestController.signal, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}});
      if (!response.ok || new URL(response.url).pathname !== location.pathname) throw new Error('Search unavailable');
      const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
      const updated = parsed.querySelector('main.main');
      if (!updated) throw new Error('Search unavailable');
      if (token !== version) return;
      reconcile(main, updated);
      // Topbar and local search boxes share the same query.
      main.querySelectorAll('input[type="search"][name]').forEach(input => {
        if (eligible(input.form)) input.value = url.searchParams.get(input.name) || '';
      });
      history.replaceState(history.state, '', url);
      document.dispatchEvent(new CustomEvent('admin:search-updated'));
      status.textContent = 'Results updated';
      setTimeout(() => { if (token === version) status.hidden = true; }, 1200);
    } catch (error) {
      if (timedOut && token === version) status.textContent = 'Search took too long. Press Enter to retry.';
      else if (error.name !== 'AbortError' && token === version) status.textContent = 'Search failed. Press Enter to retry.';
    } finally {
      clearTimeout(timeout);
      if (token === version) main.removeAttribute('aria-busy');
    }
  }

  function schedule(form, delay) {
    clearTimeout(timer);
    controller?.abort();
    const token = ++version;
    timer = setTimeout(() => load(form, token), delay);
  }
  main.addEventListener('input', event => {
    if (event.target.matches('input[type="search"][name]') && eligible(event.target.form) && !event.isComposing) schedule(event.target.form, 300);
  });
  main.addEventListener('compositionend', event => {
    if (event.target.matches('input[type="search"][name]') && eligible(event.target.form)) schedule(event.target.form, 300);
  });
  main.addEventListener('change', event => {
    if (event.target.matches('select[name], input[type="date"][name], input[type="checkbox"][name], input[type="radio"][name]') && eligible(event.target.form)) schedule(event.target.form, 0);
  });
  main.addEventListener('submit', event => {
    if (!eligible(event.target)) return;
    // Named submit buttons may export/download or select another GET action.
    // Preserve native submission so the clicked button's value is included.
    if (event.submitter?.name || event.submitter?.hasAttribute('formaction')) return;
    event.preventDefault(); schedule(event.target, 0);
  });
})();
