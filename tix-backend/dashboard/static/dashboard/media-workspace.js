(() => {
  const assets = document.getElementById('media-assets');
  const buttons = document.querySelectorAll('[data-media-view]');
  const setView = view => {if(!assets) return; assets.classList.toggle('is-list', view === 'list'); buttons.forEach(b => {const active=b.dataset.mediaView===view; b.classList.toggle('is-active',active);b.setAttribute('aria-pressed',String(active));});};
  try {setView(localStorage.getItem('cms-media-view') || 'grid');} catch (_) {}
  buttons.forEach(b=>b.addEventListener('click',()=>{setView(b.dataset.mediaView);try{localStorage.setItem('cms-media-view',b.dataset.mediaView);}catch(_) {}}));
  const toast=document.getElementById('media-toast');let timer;
  const notify=text=>{if(!toast)return;toast.textContent=text;toast.hidden=false;clearTimeout(timer);timer=setTimeout(()=>toast.hidden=true,3500);};
  document.querySelectorAll('[data-copy-url]').forEach(b=>b.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(b.dataset.copyUrl);notify('Image URL copied');}catch(_){notify('Unable to copy. Open image details to select the URL.');}}));
  const preview=document.getElementById('media-preview');
  document.querySelectorAll('[data-preview-url]').forEach(b=>b.addEventListener('click',()=>{preview.querySelector('img').src=b.dataset.previewUrl;preview.querySelector('img').alt=b.dataset.previewAlt;document.getElementById('media-preview-title').textContent=b.dataset.previewTitle;document.getElementById('media-preview-alt').textContent=b.dataset.previewAlt || 'No alt text yet. Add a description in Edit details.';preview.showModal();}));
  const upload=document.getElementById('media-upload'),form=document.getElementById('media-upload-form');let uploaded=false,busy=false;
  const close=dialog=>{if(busy && dialog===upload)return;dialog.close();if(dialog===upload&&uploaded)location.reload();};
  document.querySelectorAll('[data-dialog-close]').forEach(b=>b.addEventListener('click',()=>close(b.closest('dialog'))));
  document.querySelectorAll('[data-upload-open]').forEach(b=>b.addEventListener('click',()=>upload.showModal()));
  document.querySelector('[data-upload-done]')?.addEventListener('click',()=>close(upload));
  upload?.addEventListener('cancel',e=>{e.preventDefault();close(upload);});
  form?.addEventListener('submit',async e=>{
    e.preventDefault();if(busy)return;const files=Array.from(form.querySelector('input[type=file]').files);if(!files.length)return;
    busy=true;form.querySelectorAll('button,input[type=file]').forEach(el=>el.disabled=true);const results=document.getElementById('media-upload-results');results.replaceChildren();
    for(const file of files){const item=document.createElement('li');item.textContent='Uploading '+file.name+'…';results.append(item);const data=new FormData();data.append('file',file);data.append('csrfmiddlewaretoken',form.querySelector('[name=csrfmiddlewaretoken]').value);
      try {const response=await fetch(form.dataset.uploadUrl,{method:'POST',body:data,credentials:'same-origin'});const result=await response.json();if(!response.ok)throw new Error(result.error || 'Upload failed');item.textContent=file.name+' — uploaded';uploaded=true;}catch(error){item.textContent=file.name+' — '+error.message;}
    }
    busy=false;form.querySelectorAll('button,input[type=file]').forEach(el=>el.disabled=false);form.querySelector('input[type=file]').value='';
  });
})();
