"""Evidence-based separation of imported football copy from legacy rugby identities."""
import re
from copy import deepcopy
from django.utils.text import slugify
from cms.editorial import EditorialError

FOOTBALL = re.compile(r'football|soccer|concacaf|gold cup|uefa|afc|دوري الأمم|كأس آسيا|الكأس الذهبية|كأس أمم أفريقيا', re.I)
RUGBY = re.compile(r'rugby|رجبي|رغبي|رَغبي', re.I)


def sport(value):
    flags = set()
    if FOOTBALL.search(value): flags.add('football')
    if RUGBY.search(value): flags.add('rugby')
    return flags


def reconcile(rows, pages, routes=None):
    from api.models import Performer, Event
    from dashboard.cms.meta_resolution import source_path
    performers = {str(p.pk):p for p in Performer.objects.all()}
    evidence = {pk:sport(p.image + ' ' + p.name) for pk,p in performers.items()}
    for event in Event.objects.values('performer_a_id','performer_b_id','team_id_a','team_id_b','category_name','subcategory_name','tournament_name'):
        flags = sport(' '.join(str(event[k] or '') for k in ('category_name','subcategory_name','tournament_name')))
        for field in ('performer_a_id','performer_b_id','team_id_a','team_id_b'):
            pk = str(event[field] or '')
            if pk in evidence: evidence[pk].update(flags)
    by_slug = {p.slug:p for p in pages}
    output, annotations, chosen = [], {}, {}
    for number, original in enumerate(rows,2):
        row = list(original)
        try:
            path = source_path(row[0])
        except EditorialError:
            output.append((number,row))
            continue
        key = path.strip('/')
        if path in chosen:
            earlier_number, earlier = chosen[path]
            if earlier == row: continue
            # Older exports append an untranslated, heading-less fallback row.
            fallback = not row[4] and not row[10] and row[8:10] == row[2:4]
            curated = bool(earlier[4] and earlier[10] and re.search(r'[\u0600-\u06ff]',earlier[8]+earlier[9]))
            if fallback and curated and row[2:4] == earlier[2:4]:
                annotations[earlier_number] = f'Kept reviewed bilingual row {earlier_number}; ignored untranslated fallback row {number}, including its index/follow flags.'
                continue
        else:
            chosen[path] = (number,list(row))
        desired = sport(' '.join(row[2:5]+row[8:11]))
        matches = (routes or {}).get(path, {})
        page = next(iter(matches.values())) if len(matches)==1 else by_slug.get(key)
        old_id = str((page.extra or {}).get('catalog_id','')) if page else ''
        old_sport = evidence.get(old_id,set())
        if desired == {'football'} and page and ((page.extra or {}).get('entity_kind') == 'artist' or old_sport == {'rugby'}):
            # Preserve the occupied legacy route. Never attach football copy to a rugby ID.
            base = key.removesuffix('-tickets')
            row[0] = base + '-football-tickets'
            candidates = [p for pk,p in performers.items() if slugify(p.name)==base and evidence.get(pk)=={'football'}]
            annotations[number] = f'{original[0]} → {row[0]}. Existing page preserved; football kept separate.'
            if len(candidates)==1:
                annotations[(number,'catalog')] = {'id':str(candidates[0].pk),'name':candidates[0].name}
            else:
                annotations[(number,'catalog')] = None
        elif not desired and page and (page.extra or {}).get('entity_kind') == 'artist':
            base = key.removesuffix('-tickets')
            row[0] = base + '-team-tickets'
            annotations[number] = f'{original[0]} → {row[0]}. Sport unspecified in workbook; standalone page with no rugby or football catalog link.'
            annotations[(number,'catalog')] = None
            annotations[(number,'sport')] = 'unspecified'
        output.append((number,row))
    return output,annotations
