(() => {
  function init() {
    const root = document.getElementById('hp-mgr-sections');
    if (!root) return;
    const saveButton = document.getElementById('hp-mgr-save-order');
    const resetButton = document.getElementById('hpm-reset-order');
    const search = document.getElementById('hpm-search');
    const saveStatus = document.getElementById('hpm-save-status');
    const savedLabel = saveStatus.textContent;
    const preview = document.querySelector('[data-hp-preview]');
    const toast = document.getElementById('hp-mgr-toast');
    const filters = [...document.querySelectorAll('[data-section-filter]')];
    const cards = () => [...root.querySelectorAll('.hpm-section')];
    const order = () => cards().map(card => Number(card.dataset.sectionId));
    const visible = card => card.querySelector('.hp-mgr-toggle').classList.contains('is-on');
    let savedOrder = order();
    let activeFilter = 'all';
    let saving = false;
    let dragged = null;
    let toastTimer;
    let lastSavedLabel = savedLabel;
    const previewBlocks = new Map();
    if (preview) preview.querySelectorAll('[data-logo-fallback]').forEach(img => {
      if (img.complete && !img.naturalWidth) {
        img.hidden = true;
        if (img.nextElementSibling) img.nextElementSibling.hidden = false;
      }
    });
    if (preview) preview.querySelectorAll('[data-hp-section-key]').forEach(block => previewBlocks.set(block.dataset.hpSectionKey, block));
    const previewFrame = document.getElementById('hp-mgr-preview-frame');
    function announce(message) {
      clearTimeout(toastTimer);
      toast.textContent = message;
      toast.classList.add('is-visible');
      toastTimer = setTimeout(() => toast.classList.remove('is-visible'), 3000);
    }
    function orderChanged() { return JSON.stringify(order()) !== JSON.stringify(savedOrder); }
    function dirty() { return orderChanged() || cards().some(card => visible(card) !== (card.dataset.initialVisible === 'true')); }
    function previewBlockForKey(sectionKey) {
      if (!preview || preview.dataset.compositePreview !== '1') {
        return previewBlocks.get(sectionKey);
      }
      if (sectionKey === 'marketplace' || sectionKey === 'seo-content') {
        const aboutBlock = preview.querySelector('[data-hp-about-row]');
        if (aboutBlock) return aboutBlock;
      }
      return previewBlocks.get(sectionKey);
    }
    function syncCompositePreview() {
      if (!preview || preview.dataset.compositePreview !== '1') return;
      const aboutBlock = preview.querySelector('[data-hp-about-row]');
      const seoCard = cards().find(card => card.dataset.sectionKey === 'seo-content');
      const mktCard = cards().find(card => card.dataset.sectionKey === 'marketplace');
      const seoOn = seoCard && visible(seoCard);
      const mktOn = mktCard && visible(mktCard);
      if (aboutBlock) {
        aboutBlock.hidden = !seoOn && !mktOn;
        const seoCol = aboutBlock.querySelector('[data-hp-about-seo]');
        const mktCol = aboutBlock.querySelector('[data-hp-about-marketplace]');
        if (seoCol) seoCol.hidden = !seoOn;
        if (mktCol) mktCol.hidden = !mktOn;
      }
      preview.querySelectorAll('[data-hp-composite-peer]').forEach(peer => {
        const block = peer.closest('[data-hp-section-key]');
        if (block) block.hidden = true;
      });
      preview.querySelectorAll('[data-hp-section-key]').forEach(block => {
        block.classList.remove('hp-preview__block--trust-top', 'hp-preview__block--trust-bottom');
      });
      const ordered = [...preview.querySelectorAll('[data-hp-section-key]')].filter(block => !block.hidden);
      for (let index = 0; index < ordered.length - 1; index += 1) {
        if (ordered[index].dataset.hpSectionKey === 'why-us' && ordered[index + 1].dataset.hpSectionKey === 'stats') {
          ordered[index].classList.add('hp-preview__block--trust-top');
          ordered[index + 1].classList.add('hp-preview__block--trust-bottom');
        }
      }
    }
    function syncPreview() {
      if (!preview) return;
      cards().forEach(card => {
        const block = previewBlocks.get(card.dataset.sectionKey);
        if (!block) return;
        block.hidden = !visible(card);
        preview.append(block);
      });
      syncCompositePreview();
    }
    function sync() {
      const items = cards();
      const published = items.filter(visible).length;
      const counts = {all: items.length, published, hidden: items.length - published};
      document.getElementById('hpm-published-count').textContent = published;
      document.getElementById('hpm-hidden-count').textContent = counts.hidden;
      document.querySelectorAll('[data-filter-count]').forEach(el => { el.textContent = counts[el.dataset.filterCount]; });
      const term = search.value.trim().toLowerCase();
      let matching = 0;
      items.forEach((card, index) => {
        const isVisible = visible(card);
        card.querySelector('.hpm-section-number').textContent = index + 1;
        card.querySelector('.hpm-visibility-label').textContent = isVisible ? (root.dataset.visibleLabel || 'Published') : 'Hidden';
        card.querySelector('.hp-mgr-toggle').setAttribute('aria-checked', String(isVisible));
        card.classList.toggle('hp-mgr-card--hidden', !isVisible);
        card.hidden = !(activeFilter === 'all' || (activeFilter === 'published') === isVisible) || !card.dataset.search.toLowerCase().includes(term);
        if (!card.hidden) matching += 1;
        card.querySelector('[data-move="up"]').disabled = index === 0 || saving;
        card.querySelector('[data-move="down"]').disabled = index === items.length - 1 || saving;
        card.querySelector('.hp-mgr-toggle').disabled = saving;
        card.draggable = !saving && activeFilter === 'all' && !term;
      });
      document.getElementById('hpm-no-results').hidden = matching > 0 || items.length === 0;
      saveButton.disabled = saving || !dirty();
      saveButton.querySelector('span').textContent = saving ? 'Saving…' : 'Save Changes';
      resetButton.disabled = saving || !orderChanged();
      document.querySelectorAll('[data-hpm-save]').forEach(button => { button.disabled = saveButton.disabled; button.textContent = saving ? 'Saving…' : 'Save changes'; });
      saveStatus.textContent = saving ? 'Saving your changes…' : dirty() ? 'Unsaved changes · Save Changes to publish' : lastSavedLabel;
      saveStatus.closest('.hpm-save-state').classList.toggle('is-dirty', dirty());
      syncPreview();
    }
    filters.forEach(button => button.addEventListener('click', () => {
      activeFilter = button.dataset.sectionFilter;
      filters.forEach(other => {
        other.classList.toggle('is-active', other === button);
        other.setAttribute('aria-pressed', String(other === button));
      });
      sync();
    }));
    search.addEventListener('input', sync);
    document.getElementById('hpm-clear-search').addEventListener('click', () => { search.value = ''; filters[0].click(); });
    function move(card, direction) {
      if (saving) return;
      const items = cards();
      const index = items.indexOf(card);
      if (direction === 'up' && index > 0) root.insertBefore(card, items[index - 1]);
      if (direction === 'down' && index < items.length - 1) root.insertBefore(items[index + 1], card);
      sync();
      announce(`Section moved to position ${cards().indexOf(card) + 1}. Save Changes to publish.`);
    }
    cards().forEach(card => {
      card.querySelector('.hp-mgr-toggle').addEventListener('click', event => {
        if (saving) return;
        event.currentTarget.classList.toggle('is-on');
        sync();
      });
      card.querySelectorAll('[data-move]').forEach(button => button.addEventListener('click', () => {
        move(card, button.dataset.move);
        button.closest('details').open = false;
      }));
      card.querySelector('.hpm-drag-handle').addEventListener('keydown', event => {
        if (event.altKey && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
          event.preventDefault();
          move(card, event.key === 'ArrowUp' ? 'up' : 'down');
          card.querySelector('.hpm-drag-handle').focus();
        }
      });
      card.addEventListener('dragstart', event => {
        if (!card.draggable || event.target.closest('a, input, .hp-mgr-toggle, summary')) { event.preventDefault(); return; }
        dragged = card;
        card.classList.add('is-dragging');
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', card.dataset.sectionId);
      });
      card.addEventListener('dragover', event => {
        if (!dragged || dragged === card) return;
        event.preventDefault();
        const rect = card.getBoundingClientRect();
        card.classList.add('is-drop-target');
        root.insertBefore(dragged, event.clientY < rect.top + rect.height / 2 ? card : card.nextSibling);
      });
      card.addEventListener('dragleave', () => card.classList.remove('is-drop-target'));
      card.addEventListener('drop', event => { event.preventDefault(); card.classList.remove('is-drop-target'); sync(); });
      card.addEventListener('dragend', () => {
        cards().forEach(item => item.classList.remove('is-dragging', 'is-drop-target'));
        dragged = null;
        sync();
      });
      card.querySelector('[data-focus-preview]').addEventListener('click', event => {
        const sectionKey = card.dataset.sectionKey;
        const block = previewBlockForKey(sectionKey);
        event.target.closest('details').open = false;
        if (!block) { announce('No preview is available for this section yet.'); return; }
        if (!visible(card)) { announce('This section is hidden. Turn on its visibility to preview it.'); return; }
        if (typeof window.focusHomepagePreviewSection === 'function' && previewFrame) {
          const focusKey = block.dataset.hpAboutRow ? block.dataset.hpSectionKey : sectionKey;
          window.focusHomepagePreviewSection(previewFrame, focusKey, { center: true, inset: 8 });
        } else {
          previewBlocks.forEach(item => item.classList.remove('is-focus-target'));
          block.classList.add('is-focus-target');
          block.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      });
      const snap = card.querySelector('.hp-mgr-card__snap');
      snap.inert = true;
      snap.querySelectorAll('[id]').forEach(el => el.removeAttribute('id'));
    });
    resetButton.addEventListener('click', () => {
      if (saving) return;
      const byId = new Map(cards().map(card => [Number(card.dataset.sectionId), card]));
      savedOrder.forEach(id => root.append(byId.get(id)));
      sync();
      announce('Section order reset to the last saved order.');
    });
    const menus = [...root.querySelectorAll('details')];
    menus.forEach(menu => menu.addEventListener('toggle', () => { if (menu.open) menus.forEach(other => { if (other !== menu) other.open = false; }); }));
    document.addEventListener('click', event => menus.forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }));
    document.addEventListener('keydown', event => { if (event.key === 'Escape') menus.forEach(menu => { menu.open = false; }); });
    saveButton.addEventListener('click', async () => {
      if (saving || !dirty()) return;
      const submittedOrder = order();
      const visibility = cards().map(card => ({id: Number(card.dataset.sectionId), is_visible: visible(card)}));
      saving = true;
      sync();
      try {
        const response = await fetch(root.dataset.reorderUrl, {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-CSRFToken': root.querySelector('[name="csrfmiddlewaretoken"]').value},
          body: JSON.stringify({order: submittedOrder, visibility}),
        });
        if (response.redirected) throw new Error('Your session has expired. Sign in again before saving.');
        let data;
        try { data = await response.json(); } catch { throw new Error('Changes could not be saved. Please try again.'); }
        if (!response.ok) throw new Error(data.error || 'Changes could not be saved. Please try again.');
        savedOrder = submittedOrder;
        cards().forEach(card => { card.dataset.initialVisible = String(visible(card)); });
        lastSavedLabel = 'All changes saved just now';
        announce('Page changes saved.');
      } catch (error) {
        announce(error.message || 'Save failed. Your changes are still here.');
      } finally {
        saving = false;
        sync();
      }
    });
    document.querySelectorAll('[data-hpm-save]').forEach(button => button.addEventListener('click', () => saveButton.click()));
    window.addEventListener('beforeunload', event => {
      if (dirty()) { event.preventDefault(); event.returnValue = ''; }
    });
    sync();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
