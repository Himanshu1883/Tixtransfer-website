"""Small, read-only SEO endpoints for the server-rendered storefront."""
from urllib.parse import urlsplit
from time import time
from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from cms.cache_runtime import metadata_fail_soft

from cms.models import SitePage, SEORouteRule
from cms.seo import PAGE_DEFAULTS, attach_page_seo, page_config, section_metadata, seo_settings, site_url, absolute_url, CRAWLERS, localized_storefront_url
from cms.seo_routes import PUBLIC_TYPES, page_for_path, route_registry
from cms.public_cache import with_cms_request_memo


def _content_projection(page, locale):
    # Page-level schema only here. Section schema belongs beside the sections
    # actually rendered, never a parallel, potentially different CMS body.
    from cms.i18n import localize_page_payload
    payload = {'id': page.pk, 'slug': page.slug, 'title': page.title, 'page_type': page.page_type,
               'entity_kind': (page.extra or {}).get('entity_kind', ''),
               'entity_id':str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or (page.extra or {}).get('event_id') or ''),
               'content_available': not (page.extra or {}).get('seo_only', False),
               'module_carrier': bool((page.extra or {}).get('blog_id') and (page.extra or {}).get('seo_only')),
               'extra': page.extra, 'is_published': True, 'sections': [],
               'seo': {'title': page.seo_title or page.title, 'description': page.seo_description,
                       'image_url': page.seo_image_url}}
    payload['sections'] = []
    from django.db.models import Prefetch
    from cms.models import SectionItem
    # SEO needs image overrides, not full article/card bodies or hidden items.
    items = SectionItem.objects.filter(is_visible=True).only(
        'id', 'section_id', 'extra', 'image_url', 'bg_image', 'is_visible')
    sections = page.sections.only(
        'id', 'page_id', 'key', 'heading', 'subheading', 'extra',
        'is_visible', 'background_image_url').prefetch_related(Prefetch('items', queryset=items))
    for section in sections:
        template_key = (section.extra or {}).get('template_key') or section.key
        if not section.is_visible:
            payload['sections'].append({'id':section.pk, 'key': section.key, 'template_key': template_key, 'is_visible': False, 'seo': {}})
            continue
        row = {'key': section.key, 'heading': section.heading, 'extra': section.extra}
        images = []
        for item in section.items.all():
            item_seo = seo_settings(item.extra, {'image_alt': '', 'image_decorative': False})
            if item.is_visible and (item_seo['image_alt'] or item_seo['image_decorative']):
                images += [{'url': url, 'alt': item_seo['image_alt'], 'decorative': item_seo['image_decorative']}
                           for url in (item.image_url, item.bg_image) if url]
        payload['sections'].append({'id':section.pk, 'key': section.key, 'template_key': template_key, 'heading': section.heading, 'subheading': section.subheading, 'is_visible': True,
            'background_image_url': section.background_image_url, 'seo': section_metadata(row), 'images': images})
    payload = localize_page_payload(payload, locale)
    return payload


def _seo_wire_response(entry, state):
    expires, data = entry
    return Response(data, headers={'Cache-Control': 'no-store', 'X-CMS-Cache': state,
        'X-CMS-Cache-Remaining-Ms': str(max(0, min(15000, int((expires - time()) * 1000))))})


class CmsSeoPageView(APIView):
    permission_classes = [AllowAny]

    @with_cms_request_memo
    @metadata_fail_soft
    def get(self, request):
        from cms.public_cache import catalog_index_key, metadata_request_identity
        from cms.api.base import _catalogue_ttl
        locale = getattr(request, 'locale', 'en')
        public = not (request.user and request.user.is_authenticated) and not any(
            name in request.query_params for name in ('preview', 'admin_preview', 'include_hidden'))
        # Capture the revision before lookup/build so concurrent edits cannot cache
        # older content under their new revision. Hits need no route or page lookup.
        key = catalog_index_key(f'seo-page:v6:{metadata_request_identity(request, locale)}') + ':wire:' + str(cache.get('cms:inventory:wire-version', 0))
        if public:
            saved = cache.get(key)
            if saved is not None:
                return _seo_wire_response(saved, 'HIT')
        from cms.public_cache import cache_fill_lock
        with cache_fill_lock(key, enabled=public):
            if public:
                saved = cache.get(key)
                if saved is not None:
                    return _seo_wire_response(saved, 'HIT')
            from hashlib import sha256
            from cms.public_cache import content_cache_version, public_cache_ttl
            source_key = f'cms:seo-source:v1:{content_cache_version()}:{sha256(metadata_request_identity(request, locale).encode()).hexdigest()}'
            source = cache.get(source_key) if public else None
            if source is None:
                page = page_for_path(request.query_params.get('path', '/'))
                payload = _content_projection(page, locale) if page and page.is_published else None
                source = (page, payload)
                if public:
                    # Only CMS fields are reused across stock changes. Offers, live modules
                    # and the final SEO response still use the inventory-aware revision.
                    # Content revisions invalidate edits immediately. Expiring this
                    # with live offers redoes section queries/localisation every 15s.
                    cache.set(source_key, source, public_cache_ttl())
            page, payload = source
            expires = time() + 15 if public else 0
            if page is None or not page.is_published:
                data = None if page is None else {'is_published': False, 'seo': {'robots': 'noindex, nofollow'}}
                envelope = {'data': data}
                if public:
                    cache.set(key, (expires, envelope), 15)
                return _seo_wire_response((expires, envelope), 'BUILD')
            # Avoid adding WebPageElement nodes for the separate SEO projection.
            if (page.extra or {}).get('entity_kind') in ('team', 'venue', 'artist', 'tournament'):
                hero = next((section for section in payload['sections'] if section.get('key') == 'hero'), {})
                if hero.get('background_image_url'):
                    payload['seo']['image_url'] = hero['background_image_url']
            projected_sections=payload.pop('sections',[])
            payload=attach_page_seo(page,{**payload,'sections':[]})
            payload['sections']=projected_sections
            payload.pop('extra', None)
            from cms.live_modules import module_payload
            payload['live_modules']=module_payload(page,getattr(request,'locale','en'))
            from cms.trust_content import page_trust
            payload['trust'] = page_trust(page, getattr(request, 'locale', 'en'))
            from cms.http import localize_response_display
            response = Response({'data': localize_response_display(payload, getattr(request, 'locale', 'en'))})
            response['Cache-Control'] = 'no-store'
            response['X-CMS-Cache'] = 'BUILD'
            if public:
                ttl = min(_catalogue_ttl(15), expires - time())
                if ttl >= 1:
                    cache.set(key, (expires, response.data), ttl)
            return _seo_wire_response((expires, response.data), 'BUILD')


class CmsSeoSiteView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        from hashlib import sha256
        from cms.public_cache import get_cached_catalog_blob, set_cached_catalog_blob
        identity = site_url()  # Shared bilingual feed for JSON and every XML map.
        from cms.sitemap_eligibility import arabic_requires_release as _requires_release
        key = 'seo-site:v16:' + ('ar-release:' if _requires_release() else '') + sha256(identity.encode()).hexdigest()
        cached = get_cached_catalog_blob(key)
        if cached is not None:
            return Response({'data': cached})
        homepage = SitePage.homepage()
        config = seo_settings(homepage.extra if homepage else {}, PAGE_DEFAULTS)
        paths = route_registry()['paths']
        from cms.models import EditorialContentState,PageLocaleRelease
        from cms.internal_links import published_alternates
        approved=set(PageLocaleRelease.objects.filter(locale='ar',status__in=('published','stale')).values_list('page_id',flat=True))
        from cms.sitemap_eligibility import arabic_requires_release
        arabic_open = not arabic_requires_release()  # every published page is listed in Arabic too
        content_dates={row.object_id:row.discovery_modified_at for row in EditorialContentState.objects.filter(object_type='cms.sitepage')}
        entries = []
        routed_paths = set(SEORouteRule.objects.filter(enabled=True).values_list('source_path', flat=True))
        from cms.sitemap_eligibility import sitemap_eligibility, sitemap_group
        from cms.seo_routes import normalize_path
        from django.db.models import prefetch_related_objects, Prefetch
        from cms.models import PageSection, SectionItem
        redirects = {normalize_path(path) for path in routed_paths}
        eligible = []
        team_rows = list(SitePage.objects.filter(extra__entity_kind='team').values_list('slug', 'extra__catalog_id'))
        team_slugs = {slug.removesuffix('-tickets') for slug, _ in team_rows}
        team_ids = {str(identity) for _, identity in team_rows if identity}
        pages = SitePage.objects.filter(pk__in=paths, is_published=True).only('id', 'slug', 'extra', 'is_published', 'seo_image_url', 'title', 'page_type')
        pages = list(pages)
        from api.models import Event
        event_ids = {str((p.extra or {}).get('catalog_id') or (p.extra or {}).get('event_id') or '')
                     for p in pages if (p.extra or {}).get('entity_kind') == 'event'}
        event_lookup = {str(e.pk): e for e in Event.objects.filter(pk__in=event_ids).only('event_id', 'match_name', 'is_olympic_session')}
        for page in pages:
            extra = page.extra or {}
            if extra.get('entity_kind') == 'artist' and (
                page.slug.removesuffix('-tickets') in team_slugs or
                str(extra.get('catalog_id') or extra.get('entity_id') or '') in team_ids
            ):
                continue
            own = seo_settings(page.extra, PAGE_DEFAULTS)
            reason, canonical = sitemap_eligibility(page, own, paths[page.pk], redirects, event_lookup=event_lookup)
            if reason == 'included':
                eligible.append((page, own, canonical))
        # Fetch media only for eligible pages, never thousands of excluded page sections.
        visible_sections = PageSection.objects.filter(is_visible=True).only('id', 'page_id', 'background_image_url', 'extra', 'body').prefetch_related(
            Prefetch('items', queryset=SectionItem.objects.filter(is_visible=True).only('id', 'section_id', 'image_url', 'bg_image', 'extra', 'body')))
        prefetch_related_objects([page for page, own, canonical in eligible if not own['noimageindex']],
                                Prefetch('sections', queryset=visible_sections))
        from api.models import Event
        # The event feed often labels football as Sports: use the tournament taxonomy too, or every
        # match lands in other_events instead of matches.
        from cms.catalog.navigation import football_events_filter
        event_ids = [str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('event_id') or '')
                     for page, own, canonical in eligible if (page.extra or {}).get('entity_kind') == 'event']
        football_ids = set(Event.objects.filter(pk__in=event_ids).filter(football_events_filter()).values_list('pk', flat=True))
        # SEO task 04: artist pages go to artists.xml only for music/show performers (Performer.categories).
        from cms.sitemap_eligibility import performer_groups, performer_identity, GROUP_RANK, music_paths
        music = music_paths()
        performer_kinds = performer_groups(performer_identity(page) for page, own, canonical in eligible
                                           if (page.extra or {}).get('entity_kind') == 'artist')
        from cms.content_dates import entity_inventory_dates, page_inventory_date
        inventory_dates = entity_inventory_dates()
        from cms.sitemap_images import catalog_images, saved_images, public_image_urls
        media = catalog_images([page for page, own, canonical in eligible if not own['noimageindex']])
        for page, own, canonical in eligible:
            latest = max(filter(None, [content_dates.get(str(page.pk)), page_inventory_date(page, inventory_dates)]), default=None)
            alternates=published_alternates(page,own,approved=arabic_open or page.pk in approved,path=paths[page.pk])
            images = [page.seo_image_url, media.get(page.pk, ''), *saved_images(page.extra)] if not own['noimageindex'] else []
            for section in (page.sections.all() if not own['noimageindex'] else []):
                images.extend([section.background_image_url, *saved_images(section.extra), *saved_images({'body': section.body})])
                for item in section.items.all():
                    images.extend([item.image_url, item.bg_image, *saved_images(item.extra), *saved_images({'body': item.body})])
            images = public_image_urls(images)
            locations = alternates or [{'language':'en','url':localized_storefront_url(canonical, 'en')}]
            for alternate in locations:
                if alternate['language']=='x-default':continue
                if ((page.extra or {}).get('seo_locale', {}).get(alternate['language'], {}) or {}).get('index') is False:
                    continue
                entries.append({'url':alternate['url'], 'last_modified':latest.isoformat() if latest else None,
                    'alternates':alternates,'images':images,'sitemap_group':sitemap_group(page, paths[page.pk], football_ids, performer_kinds, music)})
        # Standalone blog articles also publish the same reciprocal set as their HTML.
        from cms.models import BlogPost
        from cms.blog_translations import blog_alternates
        posts = list(BlogPost.objects.filter(is_published=True))
        post_ids = [str(post.pk) for post in posts]
        carriers = {str((p.extra or {}).get('blog_id')): p for p in SitePage.objects.filter(extra__blog_id__in=post_ids).order_by('-pk')}
        from cms.models import LocaleString
        translations = {}
        for identity, field, value in LocaleString.objects.filter(object_type='cms.blog_post', locale='ar', object_id__in=post_ids).values_list('object_id', 'field_name', 'value'):
            translations.setdefault(identity, {})[field] = value
        blog_dates = dict(EditorialContentState.objects.filter(object_type='cms.blogpost', object_id__in=post_ids).values_list('object_id', 'modified_at'))
        for post in posts:
            path = '/blog/' + post.slug
            if normalize_path(path) in redirects:
                continue
            carrier = carriers.get(str(post.pk))
            policy = None
            if carrier:
                from cms.seo import page_config
                policy = page_config(carrier, global_config=config)
                reason, _ = sitemap_eligibility(carrier, policy, path, redirects)
                if reason != 'included':
                    continue
            alternatives = blog_alternates(post, carrier=carrier, saved=translations.get(str(post.pk), {}), config=policy)
            modified = blog_dates.get(str(post.pk))
            locations = alternatives or [{'language': 'en', 'url': localized_storefront_url(absolute_url(path, site_url()), 'en')}]
            for location in locations:
                if location['language'] == 'x-default':
                    continue
                entries.append({'url': location['url'], 'last_modified': modified.isoformat() if modified else None,
                    'alternates': alternatives, 'images': [absolute_url(post.image_url, site_url())] if post.image_url else [], 'sitemap_group': 'blogs'})
        # Multiple aliases/SEO records must not duplicate sitemap locations.
        # Where two pages share a URL, keep the row of the group that owns it (a team over an old artist page).
        unique = {}
        for row in entries:
            kept = unique.get(row['url'])
            if kept is None or GROUP_RANK.get(row['sitemap_group'], 99) < GROUP_RANK.get(kept['sitemap_group'], 99):
                unique[row['url']] = row
        payload = {'site_url': site_url(), 'sitemap_url': config['sitemap_url'] or absolute_url('/sitemap.xml', site_url()),
                                 'crawler_policies': {agent: config[key] for key, agent in CRAWLERS.items()},
                                 'pages': sorted(unique.values(), key=lambda row: row['url'])}
        set_cached_catalog_blob(key, payload)
        return Response({'data': payload})


class CmsSitemapView(CmsSeoSiteView):
    """Dedicated sitemap JSON endpoint; optional lang=en/ar filters locations."""

    def get(self, request):
        locale = request.query_params.get('lang')
        if locale and locale not in ('en', 'ar'):
            return Response({'error': 'lang must be en or ar'}, status=400)
        response = super().get(request)
        if locale:
            data = dict(response.data['data'])
            data['pages'] = [row for row in data['pages'] if urlsplit(row['url']).path == '/' + locale or urlsplit(row['url']).path.startswith('/' + locale + '/')]
            response.data = {'data': data}
        return response
