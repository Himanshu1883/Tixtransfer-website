(() => {
 const form=document.getElementById('sl-import'); if(!form)return;
 const key='cms-section-selection:'+form.dataset.page;
 let selected={}; try{selected=JSON.parse(sessionStorage.getItem(key)||'{}');}catch{}
 if(!selected || typeof selected!=='object' || Array.isArray(selected) || form.dataset.invalid==='true')selected={};
 const boxes=Array.from(form.querySelectorAll('[name=sections]'));
 const chips=document.getElementById('sl-selection');
 const button=document.getElementById('sl-submit');
 function update(){
  boxes.forEach(box=>box.checked=Object.hasOwn(selected,box.value));
  const count=Object.keys(selected).length;
  document.getElementById('sl-count').textContent=count>50?'Select no more than 50 sections':count?`${count} section${count===1?'':'s'} selected`:'Select sections to import';
  button.disabled=!count||count>50; document.getElementById('sl-clear').hidden=!count;
  chips.replaceChildren();
  Object.entries(selected).forEach(([id,title])=>{const chip=document.createElement('button');chip.type='button';chip.textContent=title+' ×';chip.setAttribute('aria-label','Remove '+title+' from selection');chip.addEventListener('click',()=>{delete selected[id];update();});chips.append(chip);});
  try{sessionStorage.setItem(key,JSON.stringify(selected));}catch{}
 }
 boxes.forEach(box=>box.addEventListener('change',()=>{if(box.checked)selected[box.value]=box.dataset.title;else delete selected[box.value];update();}));
 document.getElementById('sl-clear').addEventListener('click',()=>{selected={};update();});
 form.addEventListener('submit',e=>{
  if(!Object.keys(selected).length||Object.keys(selected).length>50){e.preventDefault();return;}
  boxes.forEach(box=>box.disabled=true);
  Object.keys(selected).forEach(id=>{const input=document.createElement('input');input.type='hidden';input.name='sections';input.value=id;form.append(input);});
  button.disabled=true;button.textContent='Importing…';
  try{sessionStorage.removeItem(key);}catch{}
 });
 update();
})();
