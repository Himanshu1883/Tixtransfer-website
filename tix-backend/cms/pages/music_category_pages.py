"""Reusable music/show category pages using the shared CMS section contract."""
from api.models import Category
from cms.models import SitePage, PageSection
from cms.pages.catalogs.sports_category import category_subtree_ids, build_category_upcoming_items, sports_category_events_qs
from cms.content.sports_category_import import apply_category_copy
from cms.preserve import is_cms_preserved

KIND = 'music_show_category'

def categories():
    roots=list(Category.objects.filter(slug__in=['music','concert','culture-theatre-arts']).values_list('pk',flat=True))
    return Category.objects.filter(pk__in=category_subtree_ids(roots)).exclude(slug='music').order_by('name')

def ensure_pages(packs, *, slugs=None, force=False):
    groups={}
    for category in categories(): groups.setdefault(category.slug, []).append(category)
    for slug, pack in packs.items():
        if pack.get('kind') == 'music' and pack.get('copy', {}).get('exact_source'):
            groups.setdefault(slug.removesuffix('-tickets'), [])
    pages=[]
    for stem, rows in groups.items():
        slug=stem+'-tickets'
        if slugs and slug not in slugs: continue
        pack=packs.get(slug,{})
        name=rows[0].name if rows else pack['name']
        page=SitePage.objects.filter(extra__entity_kind=KIND,extra__category_slug=slug).first()
        if not page:
            internal=slug if not SitePage.objects.filter(slug=slug).exists() else 'music-show-'+slug
            page=SitePage.objects.create(slug=internal,title=name+' Tickets',page_type='entity_detail',is_published=True,extra={'entity_kind':KIND,'category_slug':slug,'template':'music-show-category-v1','title':name,'category_ids':[r.pk for r in rows],'fixtures_limit':24,'breadcrumbs':[{'label':'Home','href':'/'},{'label':'Music & Shows','href':'/music-and-show-tickets'},{'label':name,'href':'/'+slug}]})
        specs=[('hero',name+' Tickets','cms'),('upcoming-fixtures','Upcoming '+name+' Events','catalog'),('popular-artists','Popular artists & performers','catalog'),('browse-categories','Browse Music & Shows','catalog')]
        for i,(key,heading,source) in enumerate(specs):
            PageSection.objects.get_or_create(page=page,key=key,defaults={'heading':heading,'sort_order':i*10,'extra':{'source':source,'limit':24}})
        if pack.get('copy'):
            if pack['copy'].get('intro'):
                PageSection.objects.get_or_create(page=page, key='no-membership', defaults={'heading':pack['copy'].get('title', page.title), 'sort_order':90, 'extra':{'source':'cms', 'layout':'rich_text'}})
            old_seo=(page.seo_title,page.seo_description)
            apply_category_copy(page,pack['copy'],force=force)
            intro = page.sections.filter(key='no-membership').first()
            if intro and pack['copy'].get('intro') and not is_cms_preserved(intro.extra):
                intro.body = '\n\n'.join(pack['copy']['intro'])
                intro.save(update_fields=['body'])
            hero = page.sections.filter(key='hero').first()
            if hero and pack['copy'].get('title') and not is_cms_preserved(hero.extra):
                hero.heading = pack['copy']['title']
                hero.save(update_fields=['heading'])
            if is_cms_preserved(page.extra) and not force:
                page.seo_title,page.seo_description=old_seo;page.save(update_fields=['seo_title','seo_description'])
            for i,key in enumerate(pack['copy'].get('order',[])):
                section=page.sections.filter(key=key).first()
                if section and not is_cms_preserved(section.extra):
                    section.sort_order=100+i*10;section.save(update_fields=['sort_order'])
        images=pack.get('images',[])
        for i,section in enumerate(page.sections.exclude(key__in=['upcoming-fixtures','popular-artists','browse-categories']).order_by('sort_order')):
            if images and not section.background_image_url and not is_cms_preserved(section.extra):
                section.background_image_url=images[i%len(images)];section.save(update_fields=['background_image_url'])
        configure_page(page, pack)
        pages.append(page)
    return pages

def resolve(slug):
    exact = SitePage.objects.filter(extra__entity_kind=KIND,extra__category_slug=slug,is_published=True).first()
    if exact: return exact
    slug=slug.removesuffix('-new')
    if not slug.endswith('-tickets'): slug+='-tickets'
    page = SitePage.objects.filter(extra__entity_kind=KIND,extra__category_slug=slug).first()
    if page is not None:
        return page if page.is_published else None
    # Navigation can derive these categories from events without a supplier Category row.
    labels = {'sightseeing': 'Sightseeing', 'stand-up-comedy': 'Stand Up Comedy',
              'concert': 'Concert', 'award-show': 'Award Show', 'festivals': 'Festivals',
              'ballet-and-dance': 'Ballet and Dance', 'alternative-indie': 'Alternative & Indie'}
    kind = slug.removesuffix('-tickets')
    if kind not in labels or SitePage.objects.filter(slug=slug).exists():
        return None
    from api.models import Event
    from cms.catalog.event_filters import music_kind_filter_q
    if not Event.objects.filter(music_kind_filter_q(kind)).exists():
        return None
    from django.db import transaction
    with transaction.atomic():
        page, created = SitePage.objects.get_or_create(slug=slug, defaults={
            'title': labels[kind] + ' Tickets', 'page_type': SitePage.TYPE_ENTITY_DETAIL,
            'is_published': True, 'extra': {'entity_kind': KIND, 'category_slug': slug,
                'template': 'music-show-category-v1', 'title': labels[kind],
                'category_ids': [], 'fixtures_limit': 24, 'seo': {'index': False},
                'breadcrumbs': [{'label': 'Home', 'href': '/'},
                    {'label': 'Music & Shows', 'href': '/music-and-show-tickets'},
                    {'label': labels[kind], 'href': '/' + slug}]}})
        if created:
            for position, (key, heading, source) in enumerate([
                ('hero', page.title, 'cms'),
                ('upcoming-fixtures', 'Upcoming ' + labels[kind] + ' Events', 'catalog'),
                ('popular-artists', 'Popular artists & performers', 'catalog'),
                ('browse-categories', 'Browse Music & Shows', 'catalog')]):
                PageSection.objects.create(page=page, key=key, heading=heading,
                    sort_order=position * 10, extra={'source': source, 'limit': 24})
            configure_page(page, {})
    return page if page.is_published and (page.extra or {}).get('entity_kind') == KIND else None

def section_items(key,page,section):
    extra=section.extra or {} if section else {}
    if extra.get('source')=='cms': return None
    if key=='upcoming-fixtures': return build_category_upcoming_items(page,extra)
    if key=='popular-artists':
        from cms.catalog.navigation import music_performer_href
        found={}
        for event in sports_category_events_qs(page).select_related('performer_a','performer_b')[:200]:
            for performer in (event.performer_a,event.performer_b):
                if performer and performer.name: found[performer.pk]=performer
        return [{'id':p.pk,'title':p.name,'image_url':p.bg_image or p.image,'href':music_performer_href(performer=p), 'body':'','subtitle':'','extra':{'entity_type':'performer','entity_id':p.pk},'is_visible':True,'sort_order':i*10} for i,p in enumerate(list(found.values())[:24])]
    if key=='browse-categories':
        return [row for row in category_directory_items() if row['id'] != page.pk]
    return None


def configure_page(page, pack):
    """Add missing presentation data without replacing existing copy or admin images."""
    labels = dict((page.extra or {}).get('labels') or {})
    import json
    from pathlib import Path
    defaults = json.loads((Path(__file__).resolve().parents[1] / 'content/music_ui_labels.json').read_text())
    for key, value in {**defaults, **pack.get('labels', {})}.items():
        labels.setdefault(key, value)
    if labels != (page.extra or {}).get('labels'):
        page.extra = {**(page.extra or {}), 'labels': labels}
        page.save(update_fields=['extra', 'updated_at'])
    configure_event_empty_state(page)
    browse, created = PageSection.objects.get_or_create(page=page, key='browse-categories', defaults={
        'heading': 'More Music & Show Categories', 'extra': {'source': 'catalog'}, 'sort_order': 1000})
    if not is_cms_preserved(browse.extra):
        from django.db.models import Max
        browse.sort_order = (page.sections.exclude(pk=browse.pk).aggregate(order=Max('sort_order'))['order'] or 0) + 10
        browse.save(update_fields=['sort_order'])
    images = pack.get('section_images', {})
    for section in page.sections.all():
        url = images.get(section.key) or pack.get('default_image', '')
        if url and not section.background_image_url and not is_cms_preserved(section.extra):
            section.background_image_url = url
            section.save(update_fields=['background_image_url'])
        for item in section.items.all():
            url = pack.get('item_images', {}).get(item.href)
            if url and not item.image_url and not is_cms_preserved(item.extra):
                item.image_url = url
                item.save(update_fields=['image_url'])


def category_directory_items():
    """Published, admin-managed category pages shared by the hub and navigation."""
    pages = SitePage.objects.filter(extra__entity_kind=KIND, is_published=True).prefetch_related('sections').order_by('title')
    rows = []
    for page in pages:
        slug = (page.extra or {}).get('category_slug')
        if not slug:
            continue
        hero = next((s for s in page.sections.all() if s.key == 'hero' and s.is_visible), None)
        rows.append({'id': page.pk, 'title': page.title, 'slug': slug, 'href': '/' + slug,
                     'image_url': hero.background_image_url if hero else '',
                     'body': hero.body if hero else '', 'subtitle': '', 'badge': '',
                     'is_visible': True, 'sort_order': len(rows) * 10,
                     'extra': {'entity_type': 'music_category', 'entity_id': page.pk}})
    return rows


def configure_event_empty_state(page):
    section, _ = PageSection.objects.get_or_create(page=page, key='upcoming-fixtures', defaults={
        'heading': 'Upcoming Events', 'sort_order': 10, 'extra': {'source': 'catalog'}})
    extra = dict(section.extra or {})
    for key, value in {
        'empty_heading': 'No upcoming events',
        'empty_body': 'No dates or tickets are listed yet. Please check back soon, or request tickets and let us know what you are looking for.',
        'request_ticket_label': 'Request tickets',
    }.items():
        extra.setdefault(key, value)
    if extra != section.extra:
        section.extra = extra
        section.save(update_fields=['extra', 'updated_at'])
