(() => {
  if (window.cmsMediaPickerReady) return;
  window.cmsMediaPickerReady = true;
  const dialog = document.createElement('dialog');
  dialog.style.cssText = 'width:min(900px,92vw);border:1px solid #dde3eb;border-radius:16px;padding:20px';
  dialog.innerHTML = '<form method="dialog" style="float:right"><button>Close</button></form><h2>Choose an image</h2><input type="search" placeholder="Search media by title, filename or description" aria-label="Search media" style="width:100%;margin:12px 0;padding:10px"><p role="status"></p><div data-results style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;max-height:55vh;overflow:auto"></div><div style="display:flex;gap:12px;margin-top:12px"><button type="button" data-prev>Previous</button><button type="button" data-next>Next</button></div>';
  document.body.appendChild(dialog);
  const search = dialog.querySelector('input');
  const results = dialog.querySelector('[data-results]');
  const status = dialog.querySelector('[role=status]');
  const prev = dialog.querySelector('[data-prev]'), next = dialog.querySelector('[data-next]');
  let target, onChoose, page = 1, controller, timer;
  window.cmsChooseMedia = callback => {onChoose=callback; target=null; page=1; search.value=""; dialog.showModal(); load();};
  async function load() {
    controller?.abort(); controller = new AbortController();
    status.textContent = 'Loading images…'; results.replaceChildren();
    try {
      const url = new URL(document.body.dataset.cmsMediaLibrary, location.origin);
      url.searchParams.set('format', 'json'); url.searchParams.set('q', search.value); url.searchParams.set('page', page);
      const response = await fetch(url, {signal: controller.signal, credentials:'same-origin'});
      if (!response.ok) throw new Error('Unable to load images. Try again.');
      const data = await response.json();
      for (const asset of data.data) {
        const button = document.createElement('button'); button.type = 'button';
        button.style.cssText = 'border:1px solid #dce3eb;border-radius:10px;padding:8px;background:white;text-align:left';
        const img = document.createElement('img'); img.src = asset.url; img.alt = asset.alt || asset.title; img.loading = 'lazy';
        img.style.cssText = 'width:100%;height:110px;object-fit:contain;background:#f4f6f8';
        const label = document.createElement('span'); label.textContent = asset.title;
        button.append(img, label); button.addEventListener('click', () => {
          if (onChoose) {onChoose(asset); dialog.close(); return;}
          target.value = asset.url; target.dispatchEvent(new Event('input', {bubbles:true}));
          target.dispatchEvent(new Event('change', {bubbles:true})); dialog.close(); target.focus();
        }); results.append(button);
      }
      status.textContent = data.data.length ? `Page ${data.page} of ${data.pages} · Select an image to use it` : 'No images found.';
      prev.disabled = page <= 1; next.disabled = page >= data.pages;
    } catch(error) { if(error.name !== 'AbortError') status.textContent = error.message; }
  }
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => {page = 1; load();}, 250); });
  prev.onclick = () => {page--; load();}; next.onclick = () => {page++; load();};
  const upload = document.createElement('input'); upload.type='file'; upload.accept='image/jpeg,image/png,image/webp,image/gif,image/avif';
  const uploadLabel = document.createElement('label'); uploadLabel.textContent='Upload a new image '; uploadLabel.append(upload); dialog.append(uploadLabel);
  upload.onchange = async () => {
    if (!upload.files[0]) return;
    upload.disabled=true; status.textContent='Uploading…';
    try {
      const body=new FormData(); body.append('file',upload.files[0]);
      const response=await fetch(document.body.dataset.cmsMediaUpload,{method:'POST',body,credentials:'same-origin',headers:{'X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]')?.value || ''}});
      const result=await response.json(); if (!response.ok) throw new Error(result.error || 'Upload failed');
      search.value='';page=1;await load();
    } catch(error) {status.textContent=error.message;} finally {upload.disabled=false;upload.value='';}
  };
  dialog.addEventListener('close', () => {controller?.abort(); clearTimeout(timer);});
  document.querySelectorAll('input[type=file][id$="_upload"]').forEach(upload => {
    const input = document.getElementById(upload.id.slice(0,-7));
    if (!input || input.dataset.libraryBound) return;
    input.dataset.libraryBound = '1';
    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn';
    button.textContent = 'Choose from media library';
    button.onclick = () => {onChoose=null; target=input; page=1; search.value=''; dialog.showModal(); load();};
    input.insertAdjacentElement('afterend', button);
  });
})();
