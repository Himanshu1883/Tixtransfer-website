(() => {
  'use strict';
  const form = document.getElementById('homepage-seo-form');
  if (!form) return;
  const nav = [...document.querySelectorAll('[data-seo-nav]')];
  const panels = [...document.querySelectorAll('[data-seo-panel]')];
  const sections = [...document.querySelectorAll('.seo-section')];
  let revision = 0;
  function reveal(id, updateHash = false) {
    const target = document.getElementById(id);
    const panel = target?.closest('[data-seo-panel]') || panels[0];
    panels.forEach(el => { el.hidden = el !== panel; });
    nav.forEach(el => { if (el.dataset.seoNav === panel.id) el.setAttribute('aria-current', 'true'); else el.removeAttribute('aria-current'); });
    let parent = target;
    while (parent && parent !== panel) { if (parent.tagName === 'DETAILS') parent.open = true; parent = parent.parentElement; }
    if (target?.classList.contains('seo-section')) target.hidden = false;
    if (updateHash) history.replaceState(null, '', '#' + id);
  }
  nav.forEach(link => link.addEventListener('click', event => { event.preventDefault(); reveal(link.dataset.seoNav, true); }));
  const initialError = form.querySelector('.has-error input, .has-error select, .has-error textarea');
  reveal(initialError?.id || location.hash.slice(1) || 'seo-search');
  window.addEventListener('hashchange', () => reveal(location.hash.slice(1)));
  form.addEventListener('invalid', event => { reveal(event.target.id); }, true);
  document.querySelectorAll('.seo-errors a').forEach(link => link.addEventListener('click', () => {
    const id = link.hash.slice(1); reveal(id); document.getElementById(id)?.focus();
  }));
  function value(name) { return form.elements['page-' + name]?.value.trim() || ''; }
  function text(id, value) { document.getElementById(id).textContent = value; }
  const image = document.getElementById('seo-preview-image');
  const placeholder = document.getElementById('seo-preview-image-placeholder');
  function preview() {
    const title = value('seo_title') || value('title');
    const description = value('seo_description');
    const canonical = value('canonical_url') || form.dataset.canonicalFallback;
    text('seo-preview-title', title || 'Your page title');
    text('seo-preview-description', description || 'Add a description to introduce this page to visitors.');
    text('seo-preview-name', value('site_name') || value('title'));
    text('seo-preview-url', canonical);
    text('seo-title-count', Array.from(value('seo_title')).length);
    text('seo-description-count', Array.from(description).length);
    text('seo-social-title', value('og_title') || title || 'Your page title');
    text('seo-social-description', value('og_description') || description);
    try { text('seo-social-domain', new URL(canonical).hostname); } catch { text('seo-social-domain', 'Your website'); }
    const src = value('og_image_url') || value('seo_image_url');
    if (image.dataset.source !== src) {
      image.dataset.source = src; image.hidden = true; placeholder.hidden = false;
      if (/^https?:\/\//i.test(src)) image.src = src; else image.removeAttribute('src');
    }
  }
  image.addEventListener('load', () => { image.hidden = false; placeholder.hidden = true; });
  image.addEventListener('error', () => { image.hidden = true; placeholder.hidden = false; });
  let dirty = false;
  form.addEventListener('input', event => {
    if (event.target.id === 'seo-section-search') return;
    dirty = true;
    revision += 1;
    document.getElementById('seo-score-state').textContent = 'Settings changed — recalculate to update scores';
    const status = document.getElementById('seo-save-state');
    status.textContent = 'Unsaved changes'; status.classList.add('is-dirty'); preview();
  });
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  form.addEventListener('submit', () => { dirty = false; });
  document.getElementById('seo-section-search').addEventListener('input', event => {
    const query = event.target.value.toLowerCase().trim();
    sections.forEach(section => { section.hidden = !section.dataset.sectionSearch.toLowerCase().includes(query); });
    document.getElementById('seo-no-sections').hidden = sections.some(section => !section.hidden);
  });
  document.getElementById('seo-expand').addEventListener('click', event => {
    const visible = sections.filter(section => !section.hidden);
    const open = !visible.every(section => section.open);
    visible.forEach(section => { section.open = open; });
    event.currentTarget.textContent = open ? 'Collapse all' : 'Expand all';
  });
  document.querySelectorAll('[data-score-target], [data-score-details]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault(); const id = link.hash.slice(1); reveal(id, true);
    const target = document.getElementById(id);
    if (target?.tagName === 'DETAILS') target.open = true;
    target?.scrollIntoView({behavior: 'smooth', block: 'center'});
    if (target?.matches('input, select, textarea')) target.focus({preventScroll: true});
  }));
  document.getElementById('seo-recalculate').addEventListener('click', async event => {
    const button = event.currentTarget;
    const status = document.getElementById('seo-score-state');
    const currentRevision = revision;
    button.disabled = true; status.textContent = 'Checking current settings…';
    try {
      const url = new URL(location.pathname, location.origin); url.searchParams.set('action', 'score');
      const response = await fetch(url, {method: 'POST', body: new FormData(form), credentials: 'same-origin', headers: {'Accept': 'application/json'}});
      const result = await response.json();
      if (currentRevision !== revision) { status.textContent = 'Settings changed — recalculate again for the latest scores'; return; }
      if (!response.ok) { status.textContent = result.errors?.[0] || 'Could not recalculate. Please check your settings.'; return; }
      result.reports.forEach(report => {
        const card = document.querySelector(`[data-score-card="${report.key}"]`);
        card.dataset.tone = report.tone;
        const ring = card.querySelector('[role=meter]'); ring.style.setProperty('--score', report.score); ring.setAttribute('aria-valuenow', report.score);
        card.querySelector('[data-score-value]').textContent = report.score;
        card.querySelector('[data-score-status]').textContent = report.status;
        card.querySelector('[data-score-passed]').textContent = report.passed;
        const breakdown = document.querySelector(`[data-score-report="${report.key}"]`);
        breakdown.querySelector('[data-score-cap]').hidden = !report.capped;
        report.checks.forEach(check => {
          const row = breakdown.querySelector(`[data-score-check="${check.id}"]`);
          row.dataset.result = check.status;
          row.querySelector('[data-check-detail]').textContent = check.detail;
          row.querySelector('[data-check-earned]').textContent = check.earned;
          row.querySelector('[data-check-status]').textContent = {passed: 'Passed', 'needs-work': 'Needs work', unverified: 'Unverified'}[check.status];
          row.querySelector('.seo-check-marker').textContent = check.status === 'passed' ? '✓' : check.status === 'unverified' ? '?' : '!';
        });
      });
      status.textContent = dirty ? 'Preview of unsaved settings — save to publish changes' : 'Scores updated from current settings';
    } catch { status.textContent = 'Could not recalculate. Check your connection and sign-in, then try again.'; }
    finally { button.disabled = false; }
  });
  preview();
})();
