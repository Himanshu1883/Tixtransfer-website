(()=>{'use strict';const ws=document.querySelector('.ep-workspace, #sx-root');if(!ws)return;
const P=d=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>';
const I={file:P('<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>'),upload:P('<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>'),globe:P('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'),alert:P('<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'),arrow:P('<path d="M5 12h14M13 6l6 6-6 6"/>'),hist:P('<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>'),users:P('<circle cx="9" cy="8" r="3.5"/><path d="M3 20a6 6 0 0 1 12 0M16 4a3.5 3.5 0 0 1 0 7M21 20a6 6 0 0 0-4-5.6"/>'),quote:P('<path d="M7 7h4v4c0 3-2 5-4 6M15 7h4v4c0 3-2 5-4 6"/>'),link:P('<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"/><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>'),gear:P('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),mail:P('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>'),chart:P('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),queue:P('<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>'),pen:P('<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13 7 4 4"/>'),search:P('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'),send:P('<path d="m22 2-11 11M22 2l-7 20-4-9-9-4z"/>'),book:P('<path d="M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4z"/><path d="M20 4h-6a3 3 0 0 0-3 3v13a2 2 0 0 1 2-2h7z"/>'),check:P('<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>'),eye:P('<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),bolt:P('<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>'),layers:P('<path d="M12 3 2 8l10 5 10-5z"/><path d="m2 13 10 5 10-5"/>')};
const pick=(t,map,dflt)=>{const m=map.find(r=>r[0].test(t));return m?I[m[1]]:(dflt?I[dflt]:'')};
const CARD=[[/revision|draft/i,'pen'],[/import|upload|csv/i,'upload'],[/arabic|translat|glossary|provider|language/i,'globe'],[/issue|fail|error|blocked/i,'alert'],[/rout|redirect/i,'arrow'],[/history|job|batch|queue/i,'queue'],[/worker|status|setup|mail setup/i,'gear'],[/contributor|people|author/i,'users'],[/wording|shared/i,'quote'],[/reference|link/i,'link'],[/email|template/i,'mail'],[/report|performance|sending|delivery/i,'chart'],[/find|search|replace/i,'search'],[/test/i,'send'],[/module|live|snapshot|catalogue/i,'bolt'],[/approval|review/i,'check'],[/preview/i,'eye']];
const path=location.pathname||'';const isMail=/^\/admin\/emails\//.test(path);

// eyebrow
const h1=ws.querySelector('.ws-heading h1');if(h1&&!ws.querySelector('.v4-eyebrow')){const e=document.createElement('div');e.className='v4-eyebrow';e.textContent=isMail?'Emails':'Content & SEO';h1.before(e)}
// card header icons
ws.querySelectorAll('.seo-card h2').forEach(h=>{if(h.querySelector('.v4-ic'))return;const ic=pick(h.textContent,CARD,'file');const s=document.createElement('span');s.className='v4-ic';s.innerHTML=ic;h.prepend(s)});
// button icons
const BTN=[[/^import/i,'upload'],[/^(publishing|queue)/i,'queue'],[/choose a page|edit/i,'pen'],[/save|approve|publish/i,'check'],[/send test|test/i,'send'],[/search|find|preview/i,'search'],[/drafts/i,'pen'],[/review/i,'eye'],[/templates?/i,'mail']];
ws.querySelectorAll('.seo-button').forEach(b=>{if(b.querySelector('svg'))return;const ic=pick(b.textContent.trim(),BTN);if(ic)b.insertAdjacentHTML('afterbegin',ic)});
// on-this-page and sub-tab icons
ws.querySelectorAll('.ep-section-links a, nav.ep-tabs a').forEach(a=>{if(a.querySelector('svg'))return;const ic=pick(a.textContent,CARD.concat([[/overview/i,'chart'],[/all/i,'mail']]));if(ic)a.insertAdjacentHTML('afterbegin',ic)});
// paragraph runs become fact rows
ws.querySelectorAll('.seo-card').forEach(c=>{c.querySelectorAll('div').forEach(div=>{const ps=[...div.children].filter(x=>x.tagName==='P');if(ps.length>=3&&ps.length===div.children.length)div.classList.add('v4-facts')})});
// Keep help preference local; publishing and forms retain their original server actions.
const heading=ws.querySelector('.ws-heading');
if(heading&&!ws.querySelector('.v4-help')){
  const help=document.createElement('details');help.className='v4-help';
  const summary=document.createElement('summary');summary.textContent='How this works';help.append(summary);
  const text=document.createElement('p');
  text.textContent=(heading.querySelector('p')?.textContent.trim()||'Review the information and use the labelled actions below.')+' Check validation messages after saving. Actions that publish or send content are labelled separately.';
  help.append(text);heading.after(help);
}
ws.querySelectorAll('.v4-help').forEach(help=>{
  const key='admin-help:'+location.pathname;
  try{help.open=localStorage.getItem(key)==='open'}catch{}
  help.addEventListener('toggle',()=>{try{localStorage.setItem(key,help.open?'open':'closed')}catch{}});
});
ws.querySelectorAll('input[type=file]').forEach(input=>{const hint=document.createElement('span');hint.className='v4-upload-hint';hint.innerHTML=I.upload;hint.append(document.createTextNode('Choose a file to upload'+(input.accept?' ('+input.accept+')':'')));input.before(hint);input.addEventListener('change',()=>{hint.replaceChildren();hint.textContent=input.files?.length?Array.from(input.files).map(file=>file.name).join(', '):'Choose a file to upload'})});
})();
