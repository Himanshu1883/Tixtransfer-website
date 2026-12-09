document.querySelectorAll('select[multiple][name="tournament_filter_ids"], select[multiple][name="hero_tournament_ids"], select[multiple][name="reference_category_ids"]').forEach(select => {
  const box = document.createElement('div');
  const search = document.createElement('input'); search.type='search'; search.placeholder='Search the catalogue…'; search.setAttribute('aria-label','Search catalogue options'); search.className='input';
  const list = document.createElement('div'); list.style.cssText='max-height:240px;overflow:auto;border:1px solid #dde3eb;padding:10px;border-radius:10px';
  const count = document.createElement('p'); count.setAttribute('role','status');
  const update = () => {count.textContent=`${select.selectedOptions.length} selected · Untick to remove`; select.dispatchEvent(new Event('change',{bubbles:true}));};
  const rows = [...select.options].map(option => {
    const label=document.createElement('label'); label.style.cssText='display:flex;gap:8px;padding:7px';
    const input=document.createElement('input'); input.type='checkbox'; input.checked=option.selected;
    input.onchange=()=>{option.selected=input.checked;update();};
    label.append(input,document.createTextNode(option.text)); list.append(label); return {label,text:option.text.toLowerCase()};
  });
  search.oninput=()=>rows.forEach(row=>{row.label.style.display=row.text.includes(search.value.toLowerCase())?'flex':'none';});
  box.append(search,count,list);select.hidden=true;select.insertAdjacentElement('afterend',box);update();
});
