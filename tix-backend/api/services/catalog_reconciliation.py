"""Explicit, repeatable reconciliation of public source identities and CMS links.

Never invent supplier IDs or delete/re-key an existing catalogue record. Ambiguous
identities are reported for review. Editorial content and releases are untouched.
"""
import hashlib
import json
from collections import defaultdict
from urllib.parse import urlsplit

from django.db import transaction
from django.utils.text import slugify

from api.models import Category, Performer
from api.services.sync import get_or_create_parent_category, get_or_create_subcategory
from cms.models import SitePage
from cms.content.team_pack_registry import PACKS_DIR, find_team_source_record
from cms.content.performer_source_packs import NON_PERFORMERS, reviewed_performer_types
from cms.management.commands.import_all_team_storefront import placeholder


def source_records():
    records = {}
    packs = [(json.loads(path.read_text()), 'team') for path in sorted(PACKS_DIR.glob('*.json'))]
    packs += [(pack, 'artist') for pack in json.loads((PACKS_DIR.parent / 'performer_pages.json').read_text()).values()]
    for pack, kind in packs:
        source = pack.get('source') or {}
        slug = pack.get('slug', '')
        if source.get('editorial_status') != 'available' and not source.get('verified_empty_team_page'):
            continue
        if placeholder(slug) or slug in NON_PERFORMERS:
            continue
        if kind == 'artist' and find_team_source_record(slug):
            continue
        url = urlsplit(source.get('url', ''))
        if url.netloc and url.netloc not in {'www.1boxoffice.com', '1boxoffice.com'}:
            continue
        path = url.path.removeprefix('/en/').strip('/')
        if not path or ('/' in path and path.split('/')[0] not in {'uefa-nations-league', 'football-world-cup'}):
            continue
        href = '/' + (slug.removesuffix('-tickets') + '-tickets' if '/' in path else path)
        name = pack.get('hero_heading', '').removesuffix(' Tickets').strip()
        if not name or len(name) > 255:
            continue
        key = (kind, href)
        records[key] = {'kind': kind, 'href': href, 'name': name,
                        'source_url': 'https://www.1boxoffice.com/en/' + path,
                        'source_slug': slug, 'pages': []}
    return records


def category_specs():
    return [{'slug': 'football-tickets', 'name': 'Football', 'kind': 'sports'},
            *json.loads((PACKS_DIR.parent / 'category_sources.json').read_text())]


def reconcile(*, apply=False):
    records = source_records()
    reviewed_types = reviewed_performer_types()
    report = {'mode': 'apply' if apply else 'preview', 'categories': [], 'performers': [],
              'conflicts': [], 'unmatched_pages': [], 'category_performer_candidates': []}
    categories = list(Category.objects.all())
    performers = list(Performer.objects.all())
    pages = list(SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL).only('id', 'slug', 'title', 'extra'))
    by_id = {p.pk: p for p in performers}
    by_name, by_href = defaultdict(list), defaultdict(list)
    for performer in performers:
        by_name[slugify(performer.name)].append(performer)
        if performer.storefront_href:
            by_href[performer.storefront_href.rstrip('/')].append(performer)
    by_source_slug = {(r['kind'], r['source_slug']): r for r in records.values()}
    for page in pages:
        extra = page.extra or {}
        kind = extra.get('entity_kind')
        if kind not in ('team', 'artist'):
            continue
        record = records.get((kind, str(extra.get('storefront_href') or '/' + page.slug).rstrip('/')))
        if record is None and kind == 'team':
            slug = page.slug.removeprefix('football-world-cup-')
            pack = find_team_source_record(slug, extra.get('title') or page.title)
            if pack:
                record = by_source_slug.get((kind, pack.get('slug')))
        if record is None and kind == 'artist':
            record = by_source_slug.get((kind, extra.get('performer_source_slug', '')))
        if record:
            record['pages'].append(page)
        elif not by_id.get(str(extra.get('catalog_id') or extra.get('entity_id') or '')):
            report['unmatched_pages'].append(page.slug)

    specs = category_specs()
    category_names = {slugify(p['name']) for p in specs} | {'sports', 'music'}
    for performer in performers:
        if slugify(performer.name.removesuffix(' Tickets')) in category_names:
            report['category_performer_candidates'].append({'id': performer.pk, 'name': performer.name,
                'reason': 'Category-like name; retained until event and supplier identity are reviewed.'})

    # All changes are rolled back on any error. Preview uses exactly the same plan,
    # without saves, cache invalidation, or signals.
    with transaction.atomic():
        resolved_categories = {}
        roots = {}
        for spec in specs:
            root_name = 'Sports' if spec['kind'] == 'sports' else 'Music'
            root_matches = [c for c in categories if c.parent_id is None and c.name.casefold() == root_name.casefold()]
            if len(root_matches) > 1:
                report['conflicts'].append({'category': root_name, 'reason': 'Duplicate roots'})
                continue
            if root_name not in roots:
                roots[root_name] = (root_matches[0] if root_matches else
                    get_or_create_parent_category(root_name) if apply else None)
            root = roots[root_name]
            stem = spec['slug'].removesuffix('-tickets')
            aliases = {stem, slugify(spec['name'])}
            if stem == 'f1':
                aliases.add('formula-1')
            matches = [c for c in categories if c.slug in aliases or c.name.casefold() == spec['name'].casefold()]
            if len(matches) > 1 or (matches and matches[0].parent_id not in (None, getattr(root, 'pk', None))):
                report['conflicts'].append({'category': spec['name'], 'reason': 'Ambiguous category or different parent'})
                continue
            category = matches[0] if matches else None
            action = 'create' if not category else 'link_parent' if category.parent_id is None else 'unchanged'
            if apply:
                if category is None:
                    category = get_or_create_subcategory(spec['name'], root)
                elif category.parent_id is None:
                    Category.objects.filter(pk=category.pk).update(parent=root)
                    category.parent = root
            resolved_categories[stem] = category
            report['categories'].append({'slug': stem, 'action': action, 'id': getattr(category, 'pk', None)})
            if apply:
                for page in pages:
                    extra = page.extra or {}
                    if extra.get('entity_kind') in ('sports_category', 'music_show_category') and (
                        page.slug == spec['slug'] or extra.get('category_slug') == spec['slug']):
                        ids = list(dict.fromkeys([*(extra.get('category_ids') or []), category.pk]))
                        if ids != extra.get('category_ids'):
                            current = SitePage.objects.select_for_update().get(pk=page.pk)
                            current_extra = current.extra or {}
                            ids = list(dict.fromkeys([*(current_extra.get('category_ids') or []), category.pk]))
                            SitePage.objects.filter(pk=page.pk).update(extra={**current_extra, 'category_ids': ids})

        for record in records.values():
            linked = {str((p.extra or {}).get('catalog_id') or (p.extra or {}).get('entity_id') or '') for p in record['pages']} - {''}
            missing_ids = linked - by_id.keys()
            candidates = {p.pk: p for p in by_href[record['href']]}
            candidates.update({key: by_id[key] for key in linked if key in by_id})
            if not candidates:
                candidates = {p.pk: p for p in by_name[slugify(record['name'])]}
            if missing_ids or len(candidates) > 1:
                report['conflicts'].append({'source': record['href'], 'reason': 'Dangling CMS identity or ambiguous performer',
                    'missing_ids': sorted(missing_ids), 'candidate_ids': sorted(candidates)})
                continue
            performer = next(iter(candidates.values()), None)
            expected_type = 'sports_team' if record['kind'] == 'team' else reviewed_types.get(record['source_url'], '')
            if performer and ((expected_type and performer.schema_type not in ('', expected_type)) or
                              (record['kind'] == 'artist' and performer.schema_type == 'sports_team') or
                              (performer.source_url and performer.source_url != record['source_url'])):
                report['conflicts'].append({'source': record['href'], 'reason': 'Existing type or source conflicts', 'id': performer.pk})
                continue
            pid = performer.pk if performer else 'storefront-' + hashlib.sha256(record['source_url'].encode()).hexdigest()[:40]
            if not performer and pid in by_id:
                report['conflicts'].append({'source': record['href'], 'reason': 'Reserved identity collision', 'id': pid})
                continue
            row = {'id': pid, 'name': record['name'], 'source': record['source_url'],
                   'action': 'link' if performer else 'create', 'pages': [p.slug for p in record['pages']]}
            report['performers'].append(row)
            if not apply:
                continue
            if performer is None:
                performer = Performer(performer_id=pid, name=record['name'],
                    storefront_href=record['href'], source_url=record['source_url'], schema_type=expected_type)
                # New internal IDs have no linked events/pages to propagate. Avoid
                # the normal save hook rebuilding editorial pages during this repair.
                Performer.objects.bulk_create([performer])
            else:
                changes = {k: v for k, v in {'source_url': record['source_url'], 'storefront_href': record['href'],
                                            'schema_type': expected_type}.items() if v and not getattr(performer, k)}
                if changes:
                    Performer.objects.filter(pk=pid).update(**changes)
            if record['kind'] == 'team' and resolved_categories.get('football'):
                performer.categories.add(resolved_categories['football'])
            elif record['kind'] == 'artist' and roots.get('Music'):
                performer.categories.add(roots['Music'])
            for page in record['pages']:
                extra = page.extra or {}
                if extra.get('catalog_id') != pid:
                    current = SitePage.objects.select_for_update().get(pk=page.pk)
                    current_extra = current.extra or {}
                    if current_extra.get('catalog_id') != extra.get('catalog_id'):
                        raise ValueError('CMS identity changed during reconciliation: ' + page.slug)
                    SitePage.objects.filter(pk=page.pk).update(extra={**current_extra, 'catalog_id': pid})
    report['summary'] = {'performers_created': sum(r['action'] == 'create' for r in report['performers']),
                         'verified_performers': len(report['performers']), 'conflicts': len(report['conflicts']),
                         'unmatched_pages': len(report['unmatched_pages']),
                         'category_performer_candidates': len(report['category_performer_candidates'])}
    return report
