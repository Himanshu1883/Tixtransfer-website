(() => {
  'use strict';
  const $ = id => document.getElementById('ax-' + id);
  const rows = JSON.parse(document.getElementById('api-explorer-data').textContent);
  let selected, controller, responseBody = '', responseHeaders = '', accessToken = '', blobUrl;
  const examples = {
    '/api/auth/login/': {email: '', password: ''},
    '/api/auth/signup/': {email: '', full_name: '', password: '', confirm_password: ''},
    '/api/auth/signup/verify/': {email: '', otp: ''},
    '/api/auth/refresh/': {refresh: ''}, '/api/auth/logout/': {refresh: ''},
    '/api/auth/forgot-password/': {email: ''},
    '/api/auth/reset-password/': {email: '', otp: '', password: '', confirm_password: ''},
    '/api/subscribe/': {email: ''},
    '/api/cart/': {event_id: '', ticket_id: '', quantity: 1},
    '/api/cms/my-account/profile/': {first_name: '', last_name: ''},
    '/api/cms/my-account/password/': {current_password: '', password: '', confirm_password: ''},
    '/api/cms/my-account/payment-methods/setup/': {currency: 'GBP'},
  };
  $('base-url').value = location.origin;
  $('base-reset').addEventListener('click', () => { $('base-url').value = location.origin; feedback('Base URL reset to the current server'); });
  function feedback(message) { $('feedback').textContent = message; }
  function clearResponse() {
    responseBody = ''; responseHeaders = ''; accessToken = '';
    $('use-token').hidden = true; $('download').hidden = true; $('copy').disabled = true;
    $('metrics').textContent = ''; $('output').textContent = 'Send a request to inspect its response here.';
    if (blobUrl) { URL.revokeObjectURL(blobUrl); blobUrl = null; }
  }
  function navigation() {
    const query = $('search').value.toLowerCase().trim(), group = $('group').value;
    const visible = rows.filter(r => (!group || r.group === group) && `${r.name} ${r.api} ${r.method} ${r.description}`.toLowerCase().includes(query));
    $('count').textContent = `${visible.length} of ${rows.length} endpoints`;
    $('endpoints').replaceChildren(); let previous;
    visible.forEach(row => {
      if (previous !== row.group) {
        const heading = document.createElement('div'); heading.className = 'ax-group-title'; heading.textContent = row.group;
        $('endpoints').append(heading); previous = row.group;
      }
      const button = document.createElement('button'); button.type = 'button'; button.className = 'ax-endpoint';
      button.setAttribute('aria-current', String(row === selected));
      const badge = document.createElement('span'); badge.className = 'ax-badge' + (row.method === 'GET' ? '' : ' write'); badge.textContent = row.method.split(' / ')[0];
      const label = document.createElement('span'); label.textContent = row.api;
      button.append(badge, label); button.addEventListener('click', () => select(row)); $('endpoints').append(button);
    });
    if (!visible.length) { const p = document.createElement('p'); p.className = 'ax-empty'; p.textContent = 'No endpoints found. Try a different search.'; $('endpoints').append(p); }
  }
  function methodChanged() {
    const write = !['GET', 'HEAD'].includes($('method').value);
    $('body-label').hidden = !write; $('consent-label').hidden = !write; $('consent').checked = false;
  }
  function select(row) {
    if (controller) controller.abort(); selected = row; clearResponse();
    $('category').textContent = row.group.toUpperCase(); $('name').textContent = row.name;
    $('description').textContent = row.description; $('parameters').textContent = row.parameters || 'No additional parameters documented.';
    $('auth-description').textContent = row.authentication; $('path').textContent = row.api;
    $('editor').hidden = !row.editor_url; if (row.editor_url) $('editor').href = row.editor_url;
    $('method').replaceChildren(...row.method.split(' / ').map(m => new Option(m, m)));
    $('path-params').replaceChildren();
    for (const match of row.api.matchAll(/<([^>]+)>/g)) {
      const label = document.createElement('label'); label.textContent = match[1].split(':').pop();
      const input = document.createElement('input'); input.dataset.placeholder = match[0]; input.placeholder = `Enter ${label.textContent}`; input.required = true; input.autocomplete = 'off';
      label.append(input); $('path-params').append(label);
    }
    $('query').value = ''; $('headers').value = '{}'; $('body').value = JSON.stringify(examples[row.api] || {}, null, 2);
    methodChanged(); navigation(); feedback('Ready when you are');
  }
  function requestSpec() {
    let path = selected.api;
    $('path-params').querySelectorAll('input').forEach(input => {
      if (!input.value.trim()) throw new Error(`Enter ${input.placeholder.slice(6)}.`);
      const value = input.value.trim();
      if (value === '.' || value === '..') throw new Error('Path parameters cannot be dot segments.');
      path = path.replace(input.dataset.placeholder, encodeURIComponent(value));
    });
    let base;
    try { base = new URL($('base-url').value.trim() || location.origin); }
    catch { throw new Error('Enter a valid base URL, including https:// or http://.'); }
    if (!['https:', 'http:'].includes(base.protocol) || base.username || base.password || base.search || base.hash || base.pathname !== '/') throw new Error('Use a server URL only, without a path, credentials, query, or fragment.');
    const url = new URL(path, base.origin);
    if (url.origin !== base.origin || !(url.pathname.startsWith('/api/') || url.pathname === '/search/')) throw new Error('Only documented API routes can be tested.');
    const params = new URLSearchParams($('query').value.replace(/^\?/, ''));
    if ([...params.keys()].some(k => /^(x-api-key|authorization|api_key)$/i.test(k))) throw new Error('Put credentials in the authorization fields, not the query string.');
    url.search = params.toString();
    const additional = JSON.parse($('headers').value || '{}');
    if (!additional || typeof additional !== 'object' || Array.isArray(additional)) throw new Error('Additional headers must be a JSON object.');
    const headers = new Headers({Accept: 'application/json'});
    for (const [key, value] of Object.entries(additional)) {
      if (typeof value !== 'string') throw new Error('Header values must be strings.');
      if (/^(cookie|host|origin|referer|authorization|x-api-key)$/i.test(key)) throw new Error('Use the authorization fields for credentials; browser-controlled headers cannot be set.');
      headers.set(key, value);
    }
    if ($('key').value.trim()) headers.set('x-api-key', $('key').value.trim());
    if ($('token').value.trim()) headers.set('Authorization', 'Bearer ' + $('token').value.trim().replace(/^Bearer\s+/i, ''));
    const method = $('method').value;
    let body;
    if (!['GET', 'HEAD'].includes(method)) {
      body = $('body').value.trim();
      if (body) { JSON.parse(body); headers.set('Content-Type', 'application/json'); }
    }
    return {url: url.href, method, headers, body};
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); feedback('Copied to clipboard'); }
    catch { feedback('Clipboard unavailable. Select and copy the text manually.'); }
  }
  $('form').addEventListener('submit', async event => {
    event.preventDefault(); if (controller) return;
    let spec;
    try {
      spec = requestSpec();
      if (!['GET', 'HEAD'].includes(spec.method) && !$('consent').checked) throw new Error('Acknowledge that this request may change data before sending.');
    } catch (error) { feedback(error.message); return; }
    clearResponse(); const current = selected; const active = new AbortController(); controller = active;
    $('send').disabled = true; $('cancel').disabled = false; feedback('Sending request…');
    const start = performance.now(); let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; active.abort(); }, 60000);
    try {
      const res = await fetch(spec.url, {method: spec.method, headers: spec.headers, body: spec.body || undefined,
        signal: active.signal, credentials: 'omit', cache: 'no-store', redirect: 'error'});
      const blob = await res.blob(); if (current !== selected) return;
      responseHeaders = [...res.headers.entries()].map(([k,v]) => `${k}: ${v}`).join('\n');
      $('metrics').textContent = `${res.status} ${res.statusText}  ·  ${Math.round(performance.now()-start)} ms  ·  ${(blob.size/1024).toFixed(1)} KB`;
      const type = res.headers.get('content-type') || '';
      if (/json|text|xml|javascript/.test(type)) {
        const raw = await blob.text(); if (current !== selected) return; responseBody = raw;
        try { const parsed = JSON.parse(raw); responseBody = JSON.stringify(parsed, null, 2); accessToken = parsed?.data?.tokens?.access || ''; }
        catch { /* Display non-JSON errors as text, never executable HTML. */ }
        if (current !== selected) return;
        $('output').textContent = responseBody.slice(0, 500000) + (responseBody.length > 500000 ? '\n… Preview truncated. Copy response for the complete body.' : '');
        $('copy').disabled = false; $('use-token').hidden = !accessToken;
      } else {
        blobUrl = URL.createObjectURL(blob); $('download').href = blobUrl; $('download').hidden = false;
        responseBody = `Binary response (${type || 'unknown content type'}). Use Download file to inspect it.`; $('output').textContent = responseBody;
      }
      $('show-body').setAttribute('aria-pressed', 'true'); $('show-headers').setAttribute('aria-pressed', 'false');
      feedback(res.ok ? 'Request completed' : 'Server returned an error — see response');
    } catch (error) {
      if (current === selected) { feedback(active.signal.aborted ? (timedOut ? 'Timed out after 60 seconds' : 'Request cancelled') : 'Request failed. Check the base URL, connection, and redirects. Another server must allow this page through CORS; HTTPS pages cannot call insecure HTTP servers.'); $('output').textContent = 'No response received.'; }
    } finally {
      clearTimeout(timer); if (controller === active) {controller = null; $('send').disabled = false; $('cancel').disabled = true;}
    }
  });
  $('cancel').addEventListener('click', () => controller?.abort());
  $('method').addEventListener('change', methodChanged);
  $('search').addEventListener('input', navigation); $('group').addEventListener('change', navigation);
  $('reveal').addEventListener('click', () => {const show = $('key').type === 'password'; $('key').type = $('token').type = show ? 'text' : 'password'; $('reveal').textContent = show ? 'Hide' : 'Show';});
  $('clear').addEventListener('click', () => { controller?.abort(); $('key').value = $('token').value = ''; $('headers').value = '{}'; $('body').value = '{}'; clearResponse(); feedback('Credentials and response cleared'); });
  $('show-body').addEventListener('click', () => { $('output').textContent = responseBody.slice(0,500000) || 'No response yet.'; $('show-body').setAttribute('aria-pressed','true'); $('show-headers').setAttribute('aria-pressed','false'); });
  $('show-headers').addEventListener('click', () => { $('output').textContent = responseHeaders || 'No response headers yet.'; $('show-body').setAttribute('aria-pressed','false'); $('show-headers').setAttribute('aria-pressed','true'); });
  $('copy').addEventListener('click', () => copy(responseBody));
  $('use-token').addEventListener('click', () => { $('token').value = accessToken; feedback('Access token applied to subsequent requests'); });
  $('curl').addEventListener('click', () => {
    try { const spec = requestSpec(); const quote = s => "'" + s.replace(/'/g, "'\\''") + "'";
      const headers = [...spec.headers.entries()].map(([k,v]) => `-H ${quote(k + ': ' + (/authorization|key|token|signature/i.test(k) ? '<YOUR_VALUE>' : v))}`);
      copy([`curl -X ${spec.method} ${quote(spec.url)}`, ...headers, ...(spec.body ? ["--data '<REQUEST_JSON>'"] : [])].join(' \\\n  '));
    } catch (error) {feedback(error.message);}
  });
  window.addEventListener('pagehide', () => {controller?.abort(); $('key').value = $('token').value = ''; if (blobUrl) URL.revokeObjectURL(blobUrl);});
  if (rows.length) select(rows.find(r => r.api === '/api/cms/homepage/') || rows[0]);
})();
