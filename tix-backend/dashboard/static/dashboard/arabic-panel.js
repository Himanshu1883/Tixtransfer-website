/* Saves the Arabic panel without reloading, so unsaved English edits above are kept. */
(function () {
  'use strict';
  var form = document.querySelector('[data-arp-form]');
  if (!form) return;
  var state = form.querySelector('[data-arp-state]');
  var submit = form.querySelector('[data-arp-submit]');
  var revision = form.querySelector('[data-arp-revision]');
  var saving = false;

  function rows() { return Array.prototype.slice.call(form.querySelectorAll('[data-arp-row]')); }
  function field(row) { return row.querySelector('[data-arp-field]'); }
  function original(row) { return row.querySelector('[data-arp-original]'); }
  function norm(value) { return (value || '').replace(/\r\n?/g, '\n'); }
  function isChanged(row) { return norm(field(row).value) !== norm(original(row).value); }
  function dirty() { return rows().some(isChanged); }

  function say(text, kind) {
    if (!state) return;
    state.textContent = text || '';
    state.className = 'arp__state' + (kind ? ' arp__state--' + kind : '');
  }

  function refresh() {
    rows().forEach(function (row) {
      row.classList.toggle('arp__row--changed', isChanged(row));
    });
  }

  function showErrors(errors) {
    rows().forEach(function (row) {
      var box = row.querySelector('[data-arp-error]');
      var messages = errors && errors[row.getAttribute('data-arp-row')];
      row.classList.toggle('arp__row--invalid', !!messages);
      box.hidden = !messages;
      box.textContent = messages ? messages.join(' ') : '';
    });
    var first = form.querySelector('.arp__row--invalid');
    if (first) first.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  function markSaved() {
    var missing = 0;
    rows().forEach(function (row) {
      var value = field(row).value.trim();
      original(row).value = field(row).value;
      var stored = row.querySelector('[data-arp-stored]');
      if (stored) stored.value = field(row).value;
      var status = row.querySelector('[data-arp-status]');
      status.textContent = value ? 'Saved Arabic' : 'Missing Arabic';
      status.classList.toggle('arp__status--missing', !value);
      if (!value) missing += 1;
    });
    var pill = document.querySelector('[data-arp-missing]');
    if (pill) {
      pill.textContent = missing ? missing + ' missing' : 'Complete';
      pill.className = 'arp__pill ' + (missing ? 'arp__pill--warn' : 'arp__pill--ok');
    }
    refresh();
  }

  form.addEventListener('input', refresh);

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    if (saving) return;
    saving = true;
    submit.disabled = true;
    say('Saving…');
    showErrors(null);
    fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' }
    }).then(function (response) {
      return response.json().catch(function () { return { ok: false, message: 'Could not save. Reload and try again.' }; });
    }).then(function (data) {
      if (data.ok) {
        if (data.revision !== undefined && revision) revision.value = data.revision;
        markSaved();
        say(data.message, 'ok');
      } else {
        showErrors(data.errors);
        say(data.message || 'Could not save.', 'error');
      }
    }).catch(function () {
      say('Network error. Your Arabic text is still here. Try again.', 'error');
    }).then(function () {
      saving = false;
      submit.disabled = false;
    });
  });

  window.addEventListener('beforeunload', function (event) {
    if (!saving && dirty()) {
      event.preventDefault();
      event.returnValue = '';
    }
  });
})();
