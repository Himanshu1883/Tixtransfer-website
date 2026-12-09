"""Verify initial-HTML module copy and JSON-LD against its original render evidence."""
import json
import re
from html.parser import HTMLParser
from django.core.cache import cache


def normalized(value):return ' '.join(str(value or '').split())


class ModuleHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.proofs=[];self.sections={};self.current=None;self.level=0;self.skip=0;self.script=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if 'data-cms-snapshot' in attrs:self.proofs.append(attrs['data-cms-snapshot'])
        if tag=='section':
            if self.current is not None:self.level+=1
            elif 'data-cms-module' in attrs:
                self.current=attrs['data-cms-module'];self.level=1
                self.sections.setdefault(self.current,{'text':[],'links':[],'schema':[],'dates':[]})
        if self.current is None:return
        if tag in ('script','style'):self.skip+=1
        if tag=='script' and attrs.get('type')=='application/ld+json':self.script=[]
        if tag=='a':self.sections[self.current]['links'].append(attrs.get('href',''))
        if tag=='time':self.sections[self.current]['dates'].append(attrs.get('datetime',''))
    def handle_data(self,data):
        if self.current is None:return
        if self.script is not None:self.script.append(data)
        if not self.skip:self.sections[self.current]['text'].append(data)
    def handle_endtag(self,tag):
        if self.current is None:return
        if tag=='script' and self.script is not None:
            try:self.sections[self.current]['schema'].append(json.loads(''.join(self.script)))
            except ValueError:self.sections[self.current]['schema'].append(None)
            self.script=None
        if tag in ('script','style'):self.skip=max(0,self.skip-1)
        if tag=='section':
            self.level-=1
            if self.level==0:self.current=None


def verify_modules(page,locale,html):
    from cms.live_modules import render_modules
    current=render_modules(page,locale)
    parsed=ModuleHTML();parsed.feed(html)
    if not current['modules'] and not parsed.proofs:return {'passed':True,'scope':'no_live_modules','failures':[]}
    failures=[]
    if len(set(parsed.proofs))!=1 or not re.fullmatch('[a-f0-9]{64}',parsed.proofs[0]):
        return {'passed':False,'scope':'module_snapshot','failures':['Initial HTML is missing a unique module snapshot marker.']}
    evidence=cache.get('cms:module-evidence:'+parsed.proofs[0])
    if not evidence or evidence.get('page_id')!=page.pk or evidence.get('locale')!=locale:
        return {'passed':False,'scope':'module_snapshot','failures':['Original module evidence is unavailable or does not belong to this page and language.']}
    expected_ids={str(m['id']) for m in evidence['modules']}
    if set(parsed.sections)!=expected_ids:failures.append('Rendered module IDs differ from the snapshot.')
    # Compare editorial module configuration while permitting legitimate inventory movement.
    def editorial(m):return {k:m.get(k) for k in ('id','kind','mode','title','body','season','reviewed_at','placement')}
    if [editorial(m) for m in evidence['modules']] != [editorial(m) for m in current['modules']]:
        failures.append('Rendered modules do not contain the current reviewed module configuration.')
    for module in evidence['modules']:
        row=parsed.sections.get(str(module['id']))
        if not row:continue
        text=normalized(' '.join(row['text']));required=[module['title']]
        if module['mode']=='manual' or module['kind'] in ('season','update_log'):
            required.extend([module.get('body',''),module.get('season','')])
        elif module['kind']=='data_faq':
            required.extend(value for faq in module.get('faq',[]) for value in (faq['question'],faq['answer']))
        elif module['kind']=='category_prices':
            required.extend(value for event in module['events'] for category in event['categories'] for value in (event['title'],category['label'],category['price_text']))
        else:
            for event in module['events']:
                required.append(event['title'])
                if module['kind']!='time_to_event':
                    required.append((event.get('resolved_body') or module['labels']['check']) if module['kind']=='smart_sentence' and module.get('body') else module['labels']['check'] if module['kind']=='smart_sentence' and event['state']=='stale' else event['price_text'] or event['state_label'])
                if event['state'] not in ('ended','cancelled','postponed') and event['href'] not in row['links']:
                    failures.append(f"Module {module['id']}: event link is missing or different.")
                if module['kind'] not in ('smart_sentence','time_to_event') and event['date'] and event['date'] not in row['dates']:
                    failures.append(f"Module {module['id']}: event date differs from the snapshot.")
        if any(normalized(value) not in text for value in required if value):
            failures.append(f"Module {module['id']}: visible copy or price differs from the snapshot.")
        expected_schema=[module['schema']] if module.get('schema') else []
        if row['schema']!=expected_schema:failures.append(f"Module {module['id']}: structured data differs from the snapshot.")
    return {'passed':not failures,'scope':'initial_html_module_copy_and_schema','snapshot_key':parsed.proofs[0],'failures':list(dict.fromkeys(failures))}
