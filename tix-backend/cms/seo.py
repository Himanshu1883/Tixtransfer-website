"""Public page SEO contract, returned by /api/cms/homepage/ and /api/cms/pages/<slug>/.

Storefront integration:
* Render seo.title in <title>, meta_tags as escaped <meta> attributes, link_tags
  as <link> attributes, and seo.language on <html> in the initial page response.
* Serialize structured_data into application/ld+json using the framework's safe
  JSON-in-HTML escaping (including '<'); never concatenate CMS strings into HTML.
* Apply sections[].seo.anchor as the section id, heading tags to visible copy,
  image_alt to meaningful images and empty alt to explicitly decorative images.
  Set the boolean data-nosnippet attribute only when data_nosnippet is true.
* Merge robots_txt_fragment into the storefront root /robots.txt. These are
  site-wide policies, not access controls. Preserve other groups and review
  existing more-specific rules. Inherit produces no new group.
* Generate the storefront sitemap from sitemap entries whose include is true;
  escape XML and render reciprocal hreflang alternates on translated pages.

The backend supplies configuration; it does not deploy tags or files on the
separately hosted storefront. Readiness scores in the admin are configuration
checks, not ranking predictions or an audit of the deployed website.
"""
from __future__ import annotations

from html import unescape
from urllib.parse import urljoin, urlsplit, urlunsplit

from django.conf import settings
from django.utils.html import strip_tags

from cms.locale import DEFAULT_LOCALE


PAGE_DEFAULTS = {
    'public_path': '', 'canonical_url': '', 'language': 'en', 'index': True, 'follow': True,
    'noimageindex': False, 'nosnippet': False, 'max_snippet': -1,
    'max_image_preview': 'large', 'max_video_preview': -1,
    'og_title': '', 'og_description': '', 'og_image_url': '', 'og_image_alt': '', 'og_locale': '',
    'site_name': '', 'twitter_card': 'summary_large_image', 'twitter_site': '',
    'twitter_title': '', 'twitter_description': '', 'twitter_image_url': '',
    'schema_enabled': True, 'organization_name': '', 'organization_url': '',
    'legal_name': '', 'company_number': '', 'company_address': '', 'company_phone': '', 'company_email': '', 'company_hours': '',
    'organization_logo': '', 'same_as': [], 'alternate_urls': [],
    'include_in_sitemap': True, 'sitemap_url': '',
    'google_verification': '', 'bing_verification': '',
    'oai_search_bot': 'inherit', 'gpt_bot': 'inherit', 'google_extended': 'inherit',
}
SECTION_DEFAULTS = {
    'anchor': '', 'image_alt': '', 'image_decorative': False,
    'exclude_from_snippets': False, 'schema_type': 'WebPageElement',
}
CRAWLERS = {
    'oai_search_bot': 'OAI-SearchBot',
    'gpt_bot': 'GPTBot',
    'google_extended': 'Google-Extended',
}


def seo_settings(extra, defaults):
    extra = extra if isinstance(extra, dict) else {}
    stored = extra.get('seo')
    config = {**defaults, **(stored if isinstance(stored, dict) else {})}
    for key, default in defaults.items():
        if type(config[key]) is not type(default):
            config[key] = default
    for key, options in {'schema_type': ('WebPageElement', 'ItemList', 'none'),
                         'max_image_preview': ('none', 'standard', 'large'),
                         'twitter_card': ('summary', 'summary_large_image'),
                         **{field: ('inherit', 'allow', 'block') for field in CRAWLERS}}.items():
        if key in defaults and config[key] not in options:
            config[key] = defaults[key]
    for key in ('max_snippet', 'max_video_preview'):
        if key in defaults and config[key] < -1:
            config[key] = defaults[key]
    if 'alternate_urls' in defaults:
        config['alternate_urls'] = [row for row in config['alternate_urls'] if isinstance(row, dict)
                                    and isinstance(row.get('language'), str) and absolute_url(row.get('url'))]
    if 'same_as' in defaults:
        config['same_as'] = [url for url in config['same_as'] if isinstance(url, str) and absolute_url(url)]
    return config


def plain(value):
    return ' '.join(strip_tags(unescape(str(value or ''))).split())


def absolute_url(value, base=''):
    value = str(value or '').strip()
    if not value:
        return ''
    try:
        resolved = urljoin(base, value)
        parts = urlsplit(resolved)
    except ValueError:
        return ''
    return resolved if parts.scheme in ('http', 'https') and parts.netloc else ''


GLOBAL_FIELDS = ('legal_name', 'company_number', 'company_address', 'company_phone', 'company_email', 'company_hours', 'site_name', 'organization_name', 'organization_url', 'organization_logo', 'same_as',
                 'sitemap_url', 'google_verification', 'bing_verification', *CRAWLERS)


def page_config(page, *, global_config=None):
    config = seo_settings(page.extra, PAGE_DEFAULTS)
    if page.page_type != 'homepage':
        from cms.models import SitePage
        if global_config is None:
            homepage = SitePage.homepage()
            global_config = seo_settings(homepage.extra if homepage else {}, PAGE_DEFAULTS)
        config.update({key: global_config[key] for key in GLOBAL_FIELDS})
    if (page.extra or {}).get('entity_kind') == 'venue':
        from cms.venue_pages import venue_indexable
        if not venue_indexable(page):
            # SEO task 15: no copy and no upcoming events -> noindex, follow and out of the sitemap.
            config['index'] = False
            config['include_in_sitemap'] = False
    if not page.search_index_approved:
        config['index'] = False
    from cms.event_seo import olympic_session_page
    if olympic_session_page(page) is not None:
        config.update(index=False, follow=True, include_in_sitemap=False)
    return config


def site_url():
    return str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/'


def canonical_url(config, page=None):
    from cms.seo_routes import page_path
    path = page_path(page) if page is not None else '/'
    fallback = absolute_url(path, site_url()) if path else ''
    if page is not None and page.page_type == 'entity_detail' and (page.extra or {}).get('entity_kind') == 'city':
        return fallback
    if page is not None and (page.extra or {}).get('entity_kind') == 'venue':
        return fallback
    return absolute_url(config.get('canonical_url')) or fallback


def crawler_directives(config):
    """A fragment to merge into the storefront's root robots.txt; not deployed here."""
    groups = []
    for field, agent in CRAWLERS.items():
        policy = config.get(field)
        if policy in ('allow', 'block'):
            groups.append(f'User-agent: {agent}\n{"Allow" if policy == "allow" else "Disallow"}: /')
    if config.get('sitemap_url'):
        groups.append(f'Sitemap: {config["sitemap_url"]}')
    return '\n\n'.join(groups) + ('\n' if groups else '')


def section_metadata(section):
    extra = section.get('extra') or {}
    config = seo_settings(extra, SECTION_DEFAULTS)
    heading_tag = extra.get('heading_tag') or ('h1' if section.get('key') == 'hero' else 'h2')
    subheading_tag = extra.get('subheading_tag') or ('h2' if section.get('key') == 'hero' else 'h3')
    return {
        **config,
        'anchor': config.get('anchor') or section.get('key', ''),
        'heading_tag': heading_tag if heading_tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div') else 'h2',
        'subheading_tag': subheading_tag if subheading_tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div') else 'p',
        'image_alt': '' if config.get('image_decorative') else config.get('image_alt', ''),
        'data_nosnippet': bool(config.get('exclude_from_snippets')),
    }


def same_storefront_host(left, right):
    hosts = {'1boxoffice.com', 'www.1boxoffice.com', 'uat.1boxoffice.com', 'sandbox.1boxoffice.com', 'staging.1boxoffice.com'}
    a, b = urlsplit(left).netloc.lower(), urlsplit(right).netloc.lower()
    return a == b or (a in hosts and b in hosts)


def localized_storefront_url(url, locale):
    """Normalize a same-storefront URL to exactly one supported language prefix."""
    parts = urlsplit(url)
    if parts.netloc.lower() != urlsplit(site_url()).netloc.lower() or locale not in ('en', 'ar'):
        return url
    segments = (parts.path or '/').lstrip('/').split('/')
    while segments and segments[0] in ('en', 'ar'):
        segments = segments[1:]
    path = ('/' + locale + '/' + '/'.join(segments)).rstrip('/')
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ''))


def build_page_seo(page, payload):
    """Use localized, visible content for schema; never invent ratings, events or FAQs."""
    from functools import lru_cache
    @lru_cache(maxsize=1)
    def seo_event():
        from api.models import Event
        extra = page.extra or {}
        return Event.objects.select_related('venue', 'performer_a', 'performer_b', 'category__parent__parent').filter(
            pk=str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or '')).first()
    config = page_config(page)
    base = canonical_url(config, page)
    requested_locale = payload.get('locale')
    locale = requested_locale or config['language']
    locale_controls = (page.extra or {}).get('seo_locale', {}).get(locale, {})
    for field in ('index', 'follow'):
        if isinstance(locale_controls.get(field), bool):
            config[field] = locale_controls[field]
    from cms.internal_links import published_alternates
    alternates = published_alternates(page,config)
    # A translated homepage can explicitly declare its own canonical.
    localized_url = next((row.get('url') for row in alternates if row.get('language') == locale), '')
    canonical = absolute_url(localized_url) or base
    if locale=='ar' and not localized_url:
        # A draft Arabic URL can self-canonicalize without advertising a published equivalent.
        from cms.seo_routes import normalize_path
        candidates=[row.get('url','') for row in config.get('alternate_urls',[]) if row.get('language')=='ar']
        valid=next((url for url in candidates if urlsplit(url).netloc==urlsplit(base).netloc
            and normalize_path(url)==normalize_path(base) and (urlsplit(url).path=='/ar' or urlsplit(url).path.startswith('/ar/'))), '')
        canonical=valid or absolute_url('/ar'+(normalize_path(base) if normalize_path(base)!='/' else '/'),site_url())
    # The storefront serves localized routes; never emit an unprefixed self-canonical.
    canonical = localized_storefront_url(canonical, locale)
    # Bilingual extra fields carry the reviewed locale's social copy.
    localized_config = seo_settings(payload.get('extra'), PAGE_DEFAULTS)
    if requested_locale and requested_locale != DEFAULT_LOCALE and 'extra' in payload:
        for field in ('og_title', 'og_description', 'twitter_title', 'twitter_description', 'og_image_alt'):
            config[field] = localized_config[field]
    legacy = payload['seo']
    title, description = plain(legacy.get('title')), plain(legacy.get('description'))
    if page.slug == 'football-tickets':
        import re
        from django.utils import timezone
        from cms.pages.event_serialize import football_season
        season = football_season(timezone.localdate())
        def seasonal_title(value):
            return re.sub(r'(?<!\d)20\d{2}\s*/\s*(?:20)?\d{2}(?!\d)',
                          season, value.replace('{season}', season))
        title = seasonal_title(title)
        for field in ('og_title', 'twitter_title'):
            config[field] = seasonal_title(config[field])
    from cms.event_seo import olympic_session_page
    session_name = olympic_session_page(page)
    if session_name is not None:
        # Locale overrides cannot make excluded session pages indexable again.
        config.update(index=False, follow=True)
        if locale == 'en' and session_name:
            title = plain(session_name)
            if not title.lower().endswith('tickets'):
                title += ' Tickets'
            title += ' | 1BoxOffice'
            config['og_title'] = config['twitter_title'] = title
    snapshot_key=None
    dynamic_copy=[description,config.get('og_description',''),config.get('twitter_description','')]
    if any('{' in value for value in dynamic_copy) and (page.extra or {}).get('entity_kind')=='event':
        from cms.live_modules import module_payload
        from cms.module_copy import resolve_copy,TOKEN
        modules=module_payload(page,locale)
        identifier=str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or (page.extra or {}).get('event_id') or '')
        event=next((event for module in modules['modules'] for event in module['events'] if event['id']==identifier),None)
        def resolved(value):
            if '{' not in value:return value
            if not event:return ''
            value=resolve_copy(value,event)
            return '' if '{' in value or '}' in value else value
        description=resolved(description)
        config['og_description']=resolved(config.get('og_description',''))
        config['twitter_description']=resolved(config.get('twitter_description',''))
        snapshot_key=modules.get('snapshot_key')
    if (page.extra or {}).get('entity_kind') == 'event' and locale == 'en':
        from api.models import Event
        from cms.event_lifecycle import effective_start
        from cms.module_copy import event_timezone
        import re
        import calendar
        extra = page.extra or {}
        event = seo_event()
        start = effective_start(event) if event else None
        if start:
            zone = event_timezone(event)
            day = start.astimezone(zone) if zone else start
            months = '|'.join(sorted(set(calendar.month_name[1:]) | set(calendar.month_abbr[1:]), key=len, reverse=True))
            pattern = rf'\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{months})\.?(?:,?\s+20\d{{2}})?\b'
            from cms.pages.event_serialize import football_season
            season = football_season(day.date())
            def dated(value):
                value = re.sub(pattern, lambda match: f'{day.day} {calendar.month_name[day.month]}' +
                              (f' {day.year}' if re.search(r'20\d{2}', match[0]) else ''), value, flags=re.I)
                value = re.sub(rf'\b(?:{months})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?!\d)(?:,?\s+20\d{{2}})?\b',
                               f'{day.day} {calendar.month_name[day.month]} {day.year}', value, flags=re.I)
                value = re.sub(r'(?<!\d)(?:20)?\d{2}\s*/\s*(?:20)?\d{2}(?!\d)', season, value)
                # Explicit clock labels in imported metadata use the same venue
                # timezone as Event schema; never infer an unknown kickoff.
                if zone:
                    clock = day.strftime('%H:%M %Z')
                    value = re.sub(r'\b\d{1,2}:\d{2}\s*(?:AM|PM|GMT|BST|UTC|CET|CEST)\b', clock, value, flags=re.I)
                return value
            title, description = dated(title), dated(description)
            for field in ('og_title', 'twitter_title', 'og_description', 'twitter_description'):
                config[field] = dated(config[field])
        if event and not re.search(r'\btickets\b', title, re.I):
            title = f'{event.match_name} Tickets | 1BoxOffice'
            config['og_title'] = config['twitter_title'] = title
    image = absolute_url(legacy.get('image_url'), base)
    kind = (page.extra or {}).get('entity_kind')
    if kind in ('team', 'venue', 'artist', 'tournament', 'event') or page.page_type in ('homepage', 'directory'):
        hero = next((section for section in payload.get('sections', [])
                     if section.get('key') == 'hero' and section.get('is_visible', True)), {})
        entity = payload.get('entity') or {}
        own_image = (hero.get('background_image_url') or entity.get('bg_image') or
                     entity.get('image_url') or (payload.get('extra') or {}).get('image_url'))
        if not own_image and kind in ('team', 'venue', 'artist', 'tournament', 'event'):
            from cms.sitemap_images import catalog_images
            own_image = catalog_images([page]).get(page.pk, '')
        image = absolute_url(own_image, base) or image
    # SVG seat maps are not supported as social preview images.
    from urllib.parse import urlsplit
    if image and urlsplit(image).path.lower().endswith('.svg'):
        image = ''
    for field in ('og_image_url', 'twitter_image_url'):
        candidate = config.get(field, '')
        if candidate and (urlsplit(candidate).path.lower().endswith('.svg') or
                          (image and '1boxoffice-logo' in candidate.lower())):
            config[field] = image
    from cms.locale_release import published_arabic_available
    locale_available = locale != 'ar' or published_arabic_available(page)
    indexable = bool(page.search_index_approved and config['index'] and page.is_published and locale_available)
    robots = ['index' if indexable else 'noindex', 'follow' if config['follow'] else 'nofollow']
    robots += [key for key in ('noimageindex', 'nosnippet') if config.get(key)]
    if not config['nosnippet']:
        robots.append(f'max-snippet:{config["max_snippet"]}')
    robots += [f'max-image-preview:{config["max_image_preview"]}', f'max-video-preview:{config["max_video_preview"]}']
    og = {
        'type': 'website', 'url': canonical, 'title': config['og_title'] or title,
        'description': config['og_description'] or description,
        'image': absolute_url(config['og_image_url'], base) or image,
        'image:alt': config['og_image_alt'], 'site_name': config['site_name'],
        'locale': config['og_locale'] if not requested_locale or requested_locale == DEFAULT_LOCALE else '',
    }
    twitter = {
        'card': config['twitter_card'], 'site': config['twitter_site'],
        'title': config['twitter_title'] or og['title'],
        'description': config['twitter_description'] or og['description'],
        'image': absolute_url(config['twitter_image_url'], base) or og['image'],
        'image:alt': config['og_image_alt'],
    }
    meta = [{'name': 'description', 'content': description}, {'name': 'robots', 'content': ', '.join(robots)}]
    meta += [{'property': f'og:{key}', 'content': value} for key, value in og.items() if value]
    meta += [{'name': f'twitter:{key}', 'content': value} for key, value in twitter.items() if value]
    for field, name in (('google_verification', 'google-site-verification'), ('bing_verification', 'msvalidate.01')):
        if config[field]:
            meta.append({'name': name, 'content': config[field]})
    links = [{'rel': 'canonical', 'href': canonical}] if canonical else []
    links += [{'rel': 'alternate', 'hreflang': row['language'], 'href': row['url']} for row in alternates]
    graph = []
    if canonical and config['schema_enabled']:
        website_url = site_url()
        site_id, page_id, org_id = website_url + '#website', canonical + '#webpage', website_url + '#organization'
        website = {'@type': 'WebSite', '@id': site_id, 'url': website_url, 'name': config['site_name'] or '1BoxOffice'}
        web_page = {'@type': 'WebPage', '@id': page_id, 'url': canonical, 'name': title,
                    'description': description, 'inLanguage': locale, 'isPartOf': {'@id': site_id}}
        if config['organization_name']:
            organization = {'@type': 'Organization', '@id': org_id, 'name': config['organization_name'],
                            'url': config['organization_url'] or website_url}
            if config['organization_logo']:
                organization['logo'] = config['organization_logo']
            if config['same_as']:
                organization['sameAs'] = config['same_as']
            for field, key in (('legal_name','legalName'), ('company_number','identifier'), ('company_address','address'), ('company_phone','telephone'), ('company_email','email'), ('company_hours','openingHours')):
                if config.get(field):
                    organization[key] = config[field]
            graph.append(organization)
            website['publisher'] = {'@id': org_id}
        if image:
            web_page['primaryImageOfPage'] = {'@type': 'ImageObject', 'url': image}
        graph += [website, web_page]
        # A directory ("Football Teams") lists entities; it is not one team, venue or competition.
        if kind in ('team', 'venue', 'artist', 'tournament') and page.page_type != 'directory':
            entity_type = {'team': 'SportsTeam', 'venue': 'StadiumOrArena', 'artist': 'PerformingGroup',
                           'tournament': 'SportsOrganization'}[kind]
            if kind == 'artist':
                from cms.pages.performer_pages import artist_schema_type
                entity_type = artist_schema_type(page)
            if kind == 'tournament':
                from cms.pages.catalogs.tournament_entity import tournament_entity_type
                entity_type = tournament_entity_type(page)
            entity_name = plain((payload.get('entity') or {}).get('title') or
                                (payload.get('extra') or {}).get('title') or payload.get('title'))
            if entity_name:
                node = {'@type': entity_type, '@id': canonical + '#entity', 'name': entity_name, 'url': canonical}
                if image:
                    node['image'] = image
                # Optional editorial facts are explicit metadata, not guesses
                # from ticket descriptions or examples in the schema spec.
                facts = (payload.get('extra') or {}).get('schema_facts') or {}
                if isinstance(facts, dict):
                    for key in ('alternateName', 'genre'):
                        value = facts.get(key)
                        if isinstance(value, str) and value.strip() and (key != 'genre' or kind == 'artist'):
                            node[key] = value.strip()
                    for key, allowed in (('memberOf', {'SportsOrganization', 'Organization'}),
                                         ('location', {'StadiumOrArena', 'MusicVenue', 'Place'})):
                        value = facts.get(key)
                        if isinstance(value, dict) and value.get('@type') in allowed and isinstance(value.get('name'), str) and value['name'].strip():
                            node[key] = value
                    if isinstance(facts.get('sameAs'), list):
                        node['sameAs'] = [url for url in facts['sameAs'] if isinstance(url, str) and url.startswith('https://')]
                if kind == 'artist' and description:
                    node['description'] = description
                if kind == 'venue':
                    from api.models import Venue
                    from cms.event_seo import venue_schema_facts, venue_schema_type
                    venue = Venue.objects.filter(pk=str((page.extra or {}).get('catalog_id') or '')).first()
                    node['@type'] = venue_schema_type(entity_name)
                    node.update(venue_schema_facts(venue))
                if kind in ('team', 'artist'):
                    # Only a verified public source stored on the identity is published as sameAs.
                    from api.models import Performer
                    source = Performer.objects.filter(pk=str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or '')).values_list('source_url', flat=True).first()
                    if source and absolute_url(source):
                        node['sameAs'] = list(dict.fromkeys([*(node.get('sameAs') if isinstance(node.get('sameAs'), list) else []), source]))
                if kind in ('team', 'tournament'):
                    from cms.event_seo import entity_sport
                    sport = entity_sport(kind, (page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id'))
                    if sport:
                        node['sport'] = sport
                    logo = absolute_url((payload.get('entity') or {}).get('image_url'), base)
                    if logo and not logo.lower().endswith('.svg'):
                        node['logo'] = logo
                graph.append(node)
                web_page['mainEntity'] = {'@id': node['@id']}

        if (page.extra or {}).get('entity_kind') == 'event':
            from api.models import Event
            extra = page.extra or {}
            event = seo_event()
            if event and event.match_date:
                from cms.models import EventLifecycle
                lifecycle=EventLifecycle.objects.filter(event=event).first()
                start=lifecycle.start if lifecycle and lifecycle.start else event.match_date
                event_node = {'@type': 'Event', '@id': canonical + '#event', 'url': canonical,
                              'name': event.match_name, 'startDate': start.isoformat()}
                from cms.event_seo import event_seo_facts
                from cms.pages.event_slug import event_public_href
                facts = event_seo_facts(event, locale=locale)
                event_node['@type'] = facts.get('schema_type') or 'Event'
                event_node['eventAttendanceMode'] = 'https://schema.org/OfflineEventAttendanceMode'
                event_node['eventStatus'] = 'https://schema.org/EventScheduled'
                if facts.get('schema_performers'):
                    event_node['performer'] = facts['schema_performers']
                if facts['start_date']:
                    event_node['startDate'] = facts['start_date']
                if facts['organizer']:
                    event_node['organizer'] = facts['organizer']
                if facts['seo_offer']:
                    event_node['offers'] = {'@type': 'AggregateOffer' if 'lowPrice' in facts['seo_offer'] else 'Offer',
                                            **facts['seo_offer'],
                                            'url': absolute_url(event_public_href(event), site_url())}
                if lifecycle:
                    event_node['eventStatus']='https://schema.org/'+{'cancelled':'EventCancelled','postponed':'EventPostponed','rescheduled':'EventRescheduled'}.get(lifecycle.status,'EventScheduled')
                    if lifecycle.end: event_node['endDate']=lifecycle.end.isoformat()
                    if lifecycle.status=='rescheduled' and lifecycle.previous_start:
                        event_node['previousStartDate']=lifecycle.previous_start.isoformat()
                venue_node = facts.get('schema_venue') or (
                    {'@type': 'Place', 'name': event.venue.name} if event.venue_id and event.venue.name else None)
                if venue_node:
                    event_node['location'] = {**venue_node,
                                              **({'address': facts['venue_address']} if facts.get('venue_address') else {})}
                event_image = absolute_url(event.bg_image, site_url()) or image
                if event_image:
                    event_node['image'] = event_image
                if description:
                    event_node['description'] = description
                # Catalog starting prices do not establish available ticket offers.
                graph.append(event_node)
                web_page['mainEntity'] = {'@id': event_node['@id']}
        parts = []
        for section in payload.get('sections', []):
            seo = section['seo']
            if not section.get('is_visible', True) or seo['schema_type'] == 'none' or seo['data_nosnippet']:
                continue
            node_id = canonical + '#' + seo['anchor']
            node = {'@type': 'WebPageElement', '@id': node_id, 'url': node_id,
                    'name': plain(section.get('heading'))}
            summary = plain(section.get('subheading') or section.get('body'))
            if summary:
                node['description'] = summary
            if seo['schema_type'] == 'ItemList':
                items = []
                for item in section.get('items', []):
                    href = absolute_url(item.get('href'), canonical)
                    name = plain(item.get('title') or item.get('name'))
                    if item.get('is_visible', True) and href and name:
                        items.append({'@type': 'ListItem', 'position': len(items) + 1, 'name': name, 'url': href})
                if items:
                    node['mainEntity'] = {'@type': 'ItemList', 'itemListElement': items, 'numberOfItems': len(items)}
            graph.append(node)
            parts.append({'@id': node_id})
        if parts:
            web_page['hasPart'] = parts
    from cms.content_dates import content_date
    modified=content_date('cms.sitepage',page.pk,discovery=True)
    return {
        **legacy, 'title': title, 'description': description, 'snapshot_key':snapshot_key, 'image_url': image,
        'version': 2, 'canonical_url': canonical, 'language': locale, 'locale_published':locale_available,
        'robots': ', '.join(robots), 'open_graph': og, 'twitter': twitter,
        'meta_tags': meta, 'link_tags': links,
        'structured_data': {'@context': 'https://schema.org', '@graph': graph} if graph else None,
        'crawler_policies': {agent: config[field] for field, agent in CRAWLERS.items()},
        'robots_txt_fragment': crawler_directives(config),
        'sitemap': {'include': bool(indexable and config['include_in_sitemap'] and canonical),
                    'url': canonical, 'last_modified': modified.isoformat() if modified else None, 'alternates': alternates},
    }


def attach_page_seo(page, payload):
    for section in payload.get('sections', []):
        section['seo'] = section_metadata(section)
        section['heading_tag'] = section['seo']['heading_tag']
        section['subheading_tag'] = section['seo']['subheading_tag']
        for item in section.get('items', []):
            item_config = seo_settings(item.get('extra'), {'image_alt': '', 'image_decorative': False})
            item['seo'] = {**item_config, 'image_alt': '' if item_config['image_decorative'] else item_config['image_alt']}
    from cms.derived_cache import cached_value, model_identity
    payload['seo'] = cached_value('page-seo', [model_identity(page), payload],
        lambda: build_page_seo(page, payload), ttl=15)
    return payload


# Existing homepage API imports remain compatible.
build_homepage_seo = build_page_seo
attach_homepage_seo = attach_page_seo


def ensure_section_heading_tags(value):
    """Apply the heading contract to every section, including generated payloads."""
    if isinstance(value, list):
        return [ensure_section_heading_tags(child) for child in value]
    if not isinstance(value, dict):
        return value
    result = {key: ensure_section_heading_tags(child) for key, child in value.items()}
    sections = result.get('sections')
    if isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            metadata = section_metadata(section)
            section['heading_tag'] = metadata['heading_tag']
            section['subheading_tag'] = metadata['subheading_tag']
            section['seo'] = {**(section.get('seo') or {}), **metadata}
    return result


def refresh_volatile_page_copy(payload, locale):
    """Refresh token-based SEO copy without rebuilding the serialized page tree."""
    extra = payload.get('extra') or {}
    if extra.get('entity_kind') != 'event' or not payload.get('id') or not payload.get('seo'):
        return payload
    from cms.public_cache import content_cache_version
    from cms.cache_runtime import get_or_build
    from cms.models import SitePage
    from cms.api.seo_views import _content_projection
    from copy import deepcopy

    def source():
        page = SitePage.objects.prefetch_related('sections__items').filter(pk=payload['id'], is_published=True).first()
        if page is None:
            return None
        projection = _content_projection(page, locale)
        config = page_config(page)
        templates = [projection['seo'].get('description', ''), config.get('og_description', ''), config.get('twitter_description', '')]
        if not any('{' in str(value) for value in templates):
            return None
        return page, projection

    saved = get_or_build(f'cms:copy-source:v1:{content_cache_version()}:{payload["id"]}:{locale}',
        source, layer='copy_source', fresh=600, stale=1800)
    if saved:
        page, projection = saved
        fresh = build_page_seo(page, deepcopy(projection))
        # Preserve the existing schema/section structure. Only fields which can
        # embed inventory tokens are overlaid, at the short wire refresh cadence.
        payload['seo']['description'] = fresh['description']
        for name in ('open_graph', 'twitter'):
            if name in payload['seo'] and 'description' in fresh.get(name, {}):
                payload['seo'][name]['description'] = fresh[name]['description']
        payload['seo']['meta_tags'] = fresh['meta_tags']
    return payload
