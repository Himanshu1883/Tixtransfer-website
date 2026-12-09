"""Conservative catalogue taxonomy repair; supplier IDs and raw labels stay intact."""
import re
from django.db import transaction
from django.utils.text import slugify
from api.models import Category, Event, Performer, Tournament

SPORTS = ('Football', 'Basketball', 'Rugby', 'Tennis', 'Table Tennis', 'Cricket', 'Boxing',
    'Golf', 'Motorsports', 'F1', 'NFL', 'Cycling', 'BMX Racing', 'BMX Freestyle', 'Athletics',
    'Volleyball', 'Beach Volleyball', 'Handball', 'Hockey', 'Badminton', 'Water Polo',
    'Softball', 'Fencing', 'Archery', 'Judo', 'Diving', 'Swimming', 'Artistic Swimming',
    'Gymnastics', 'Wrestling', 'Baseball', 'Rowing', 'Lacrosse', 'Taekwondo', 'Flag Football',
    'Sport Climbing', 'Shooting', 'Surfing', 'Squash', 'Equestrian', 'Canoeing', 'Sailing',
    'Skateboarding', 'Weightlifting', 'Modern Pentathlon', 'LA 2028')
PARENTS = {name: 'Sports' for name in SPORTS}
PARENTS.update({'F1': 'Sports', 'BMX Racing': 'Cycling', 'BMX Freestyle': 'Cycling',
    'Concert': 'Music', 'Pop': 'Music', 'Rock': 'Music', 'Classical': 'Music',
    'Alternative & Indie': 'Music', 'R&B': 'Music', 'Hip Hop / Reggae': 'Music',
    'Club & Dance': 'Music', 'World Music': 'Music', 'Festivals': 'Music',
    'Comedy': 'Culture, Theatre & Arts', 'Theatre': 'Culture, Theatre & Arts'})
ROOTS = ('Sports', 'Music', 'Culture, Theatre & Arts')
GENERIC = {'sports', 'music', 'culture theatre arts', 'la 2028'}
def norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value or '').lower()).strip()
ALIASES = {norm(name): name for name in (*ROOTS, *PARENTS)}
ALIASES.update({'formula 1': 'F1', 'bmx bike racing': 'BMX Racing', 'alternative indie': 'Alternative & Indie',
    'alternative and indie': 'Alternative & Indie', 'concert tickets': 'Concert', 'stand up comedy': 'Comedy'})
FOOTBALL = {norm(x) for x in ('Premier League', 'Serie A', 'La Liga', 'Ligue 1', 'Bundesliga',
    'Champions League', 'Europa League', 'Conference League', 'Nations League', 'Euro 2028',
    'Liga Portugal', 'EFL Championship', 'Super Lig', 'Coppa Italia', 'Spanish Super Cup',
    'FA Cup', 'EFL Cup', 'Italian Super Cup', 'Arab Cup')}
OTHER = {norm(k): v for k,v in {'Six Nations':'Rugby', 'Rugby Union':'Rugby',
    'Rugby World Cup 2027':'Rugby', 'Rugby Nations Championship':'Rugby',
    'Roland-Garros':'Tennis', 'US Open':'Tennis', 'Wimbledon':'Tennis',
    'Ashes Series':'Cricket', 'European Tour Golf':'Golf', 'Matchroom Boxing':'Boxing'}.items()}
DISCIPLINES = [('flag football','Flag Football'),('table tennis','Table Tennis'),
    ('beach volleyball','Beach Volleyball'),('artistic swimming','Artistic Swimming'),
    ('bmx freestyle','BMX Freestyle'),('bmx racing','BMX Racing'),('track field','Athletics'),
    ('gymnastics','Gymnastics'),('canoe','Canoeing'),('cycling','Cycling')]
DISCIPLINES += [(norm(n), n) for n in SPORTS if n not in ('F1','LA 2028')]

def competition_category(name):
    value = norm(name)
    if value in FOOTBALL: return 'Football'
    if value in OTHER: return OTHER[value]
    if re.search(r'\bformula 1\b', value): return 'F1'
    if 'summer games' in value:
        for token, category in DISCIPLINES:
            if re.search(r'\b' + re.escape(token) + r'\b', value): return category
        if value == 'summer games 2028' or value.startswith(('opening ceremony ', 'closing ceremony ')):
            return 'LA 2028'
    return None

def is_test(name):
    return bool(re.search(r'\btest\b|do not buy|seller integration', norm(name)))

def event_decision(event, tournament):
    """Return category and evidence, or a reason requiring review. Never infer from team names."""
    if is_test(event.match_name): return None, 'test_record'
    raw = competition_category(event.tournament_name)
    linked = competition_category(tournament.tournament_name) if tournament else None
    if raw and linked and raw != linked and 'LA 2028' not in (raw, linked):
        return None, 'conflicting_tournament_sports'
    # Preserve a sport on Olympic sessions even when the umbrella is multi-sport.
    session = competition_category(event.match_name) if 'summer games' in norm(event.match_name) else None
    labels = {ALIASES.get(norm(v)) for v in (event.category_name, event.subcategory_name)} - {None}
    specific = {v for v in labels if norm(v) not in GENERIC}
    candidates = {v for v in (raw, session, *specific) if v and norm(v) not in GENERIC}
    if len(candidates) > 1: return None, 'conflicting_event_sports'
    if candidates:
        chosen = next(iter(candidates))
        if linked and norm(linked) not in GENERIC and chosen != linked:
            return None, 'conflicting_tournament_sports'
        return chosen, 'event_metadata'
    if raw == 'LA 2028' and not session:
        return None, 'umbrella_tournament_needs_review'
    if raw and linked == raw: return raw, 'matching_tournament'
    # A nonempty, different event tournament name cannot silently inherit a linked sport.
    if linked and norm(event.tournament_name) == norm(tournament.tournament_name):
        return linked, 'matching_tournament'
    return None, 'insufficient_or_inconsistent_metadata'


def ensure_taxonomy(report):
    from api.services.sync import get_or_create_parent_category, get_or_create_subcategory
    all_rows = list(Category.objects.select_for_update().all())
    resolved = {}
    def ensure(name):
        if name in resolved: return resolved[name]
        parent_name = PARENTS.get(name)
        parent = ensure(parent_name) if parent_name else None
        if parent_name and parent is None: resolved[name] = None; return None
        matches = [row for row in all_rows if ALIASES.get(norm(row.name)) == name or row.slug == slugify(name)]
        if len(matches) > 1:
            report['issues'].append({'type':'duplicate_category', 'category':name, 'ids':[x.pk for x in matches]})
            resolved[name] = None; return None
        if matches:
            row = matches[0]
            if row.parent_id != (parent.pk if parent else None):
                # Do not move an existing child from a different non-root hierarchy.
                if row.parent_id is not None:
                    report['issues'].append({'type':'category_parent_conflict','category':name,'id':row.pk})
                    resolved[name] = None; return None
                report['categories'].append({'id':row.pk,'name':row.name,'action':'link_parent','parent':parent_name})
                Category.objects.filter(pk=row.pk).update(parent=parent)
                row.parent = parent
        else:
            row = get_or_create_subcategory(name,parent) if parent else get_or_create_parent_category(name)
            all_rows.append(row)
            report['categories'].append({'id':row.pk,'name':name,'action':'create','parent':parent_name})
        resolved[name] = row
        return row
    for name in (*ROOTS, *PARENTS): ensure(name)
    return resolved


def repair_categories(*, apply=False, event_ids=None):
    report = {'mode':'apply' if apply else 'preview', 'categories':[], 'events':[], 'tournaments':[],
              'performer_links':[], 'issues':[]}
    with transaction.atomic():
        taxonomy = ensure_taxonomy(report)
        events = list(Event.objects.select_for_update().filter(**({'pk__in':event_ids} if event_ids is not None else {})))
        tids = {e.tournament_id for e in events if e.tournament_id}
        tournaments = {t.pk:t for t in Tournament.objects.select_for_update().filter(**({'pk__in':tids} if event_ids is not None else {}))}
        decisions = {}
        for event in events:
            tournament = tournaments.get(event.tournament_id)
            category, reason = event_decision(event,tournament)
            target = taxonomy.get(category)
            if target is None:
                report['issues'].append({'type':reason if category is None else 'unresolved_category',
                    'event_id':event.pk,'name':event.match_name,'event_tournament':event.tournament_name,
                    'linked_tournament':tournament.tournament_name if tournament else None})
                continue
            decisions[event.pk] = target.pk
            if event.category_id != target.pk:
                if event.catalog_locked:
                    report['issues'].append({'type':'locked_event','event_id':event.pk}); decisions.pop(event.pk); continue
                report['events'].append({'id':event.pk,'name':event.match_name,'before':event.category_id,
                    'after':target.pk,'category':category,'evidence':reason})
                Event.objects.filter(pk=event.pk).update(category_id=target.pk)
        # Only categorise a tournament when its own name identifies the sport. Never rename/re-key it.
        for tournament in tournaments.values():
            category = competition_category(tournament.tournament_name)
            target = taxonomy.get(category)
            if target and tournament.category_id != target.pk:
                report['tournaments'].append({'id':tournament.pk,'before':tournament.category_id,'after':target.pk,'category':category})
                Tournament.objects.filter(pk=tournament.pk).update(category_id=target.pk)
        links = Performer.categories.through
        existing = set(links.objects.values_list('performer_id','category_id'))
        desired = set()
        for event in events:
            if event.pk not in decisions: continue
            for pid in (event.performer_a_id,event.performer_b_id):
                if pid: desired.add((pid,decisions[event.pk]))
        for pid,cid in sorted(desired-existing):
            links.objects.get_or_create(performer_id=pid,category_id=cid)
            report['performer_links'].append({'performer_id':pid,'category_id':cid,'action':'add'})
        # Existing broad/manual links remain until every associated identity is reviewed.
        report['summary'] = {key:len(report[key]) for key in ('categories','events','tournaments','performer_links','issues')}
        report['summary']['events_checked'] = len(events)
        report['summary']['events_classified'] = len(decisions)
        if not apply: transaction.set_rollback(True)
    return report


def resolve_supplier_category(name, parent_name=''):
    """Reuse canonical category IDs across flat and nested supplier payloads."""
    canonical = ALIASES.get(norm(name))
    if not canonical:
        from api.services.sync import get_or_create_parent_category, get_or_create_subcategory
        parent = resolve_supplier_category(parent_name) if parent_name else None
        if parent and norm(name) == norm(parent.name):
            return parent
        return get_or_create_subcategory(name, parent) if parent else get_or_create_parent_category(name)
    parent_name = PARENTS.get(canonical, '')
    parent = resolve_supplier_category(parent_name) if parent_name else None
    rows = list(Category.objects.filter(name__iexact=canonical))
    if not rows:
        rows = [r for r in Category.objects.all() if ALIASES.get(norm(r.name)) == canonical]
    if len(rows) > 1:
        raise ValueError(f'Ambiguous category {canonical}; run category reconciliation first.')
    if rows:
        row = rows[0]
        if row.parent_id != (parent.pk if parent else None):
            if row.parent_id is not None:
                raise ValueError(f'Conflicting category parent for {canonical}.')
            row.parent = parent
            row.save(update_fields=['parent'])
        return row
    return Category.objects.create(name=canonical, slug=slugify(canonical), parent=parent)

# Supplier tournament IDs supplied for the football backfill. The unnamed entry
# is included for retrieval, but its identity/category must come from the response.
FOOTBALL_TOURNAMENT_IDS = (
    'c81e728d9d4c2f636f067f89cc14862c', 'c4ca4238a0b923820dcc509a6f75849b',
    '17e62166fc8586dfa4d1bc0e1742c08b', '6512bd43d9caa6e02c990b0a82652dca',
    'c51ce410c124a10e0db5e4b97fc2af39', 'd3d9446802a44259755d38e6d163e820',
    'f7177163c833dff4b38fc8d2872f1ec6', 'f4b9ec30ad9f68f89b29639786cb62ef',
    '6c8349cc7260ae62e3b1396831a8398f', 'aab3238922bcc25a6f606eb525ffdc56',
    'e369853df766fa44e1ed0ff613f563bd', '8e296a067a37563370ded05f5a3bf3ec',
    '6364d3f0f495b6ab9dcf8d3b5c6e0b01', '54229abfcfa5649e7003b83dd4755294',
    'b53b3a3d6ab90ce0268229151c9bde11', '9f61408e3afb633e50cdf1b20de6f466',
    '70efdf2ec9b086079795c442636b55fb', '3416a75f4cea9109507cacd8e2f2aefc',
)
