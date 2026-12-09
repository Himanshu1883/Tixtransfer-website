"""Explainable CMS readiness checks, not rankings or a live crawler/site audit."""
from cms.seo import PAGE_DEFAULTS, SECTION_DEFAULTS, absolute_url, canonical_url, plain, seo_settings, page_config


def homepage_readiness(page, sections, items):
    config = page_config(page)
    visible = [section for section in sections if section.is_visible]
    visible_ids = {section.pk for section in visible}
    visible_items = [item for item in items if item.is_visible and item.section_id in visible_ids]
    canonical = canonical_url(config, page)
    eligible = bool(page.is_published and config['index'])
    snippets = not config['nosnippet'] and config['max_snippet'] != 0
    title, description = plain(page.seo_title), plain(page.seo_description)
    schema = bool(config['schema_enabled'] and canonical)
    headings = sum(bool(plain(section.heading)) and (section.extra or {}).get('heading_tag', 'h2') in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6') for section in visible)
    text_sections = 0
    structured_sections = 0
    image_total = image_ready = 0
    for section in visible:
        settings = seo_settings(section.extra, SECTION_DEFAULTS)
        cards = [item for item in visible_items if item.section_id == section.pk]
        has_copy = any(plain(value) for value in (section.body, section.subheading)) or any(plain(item.title) for item in cards)
        text_sections += bool(plain(section.heading) and has_copy and not settings['exclude_from_snippets'])
        structured_sections += bool(plain(section.heading) and settings['schema_type'] != 'none' and not settings['exclude_from_snippets'])
        extra = section.extra or {}
        has_image = section.background_image_url or extra.get('background_image') or extra.get('bg_image')
        if has_image:
            image_total += 1
            image_ready += bool(settings['image_decorative'] or plain(settings['image_alt']))
    for item in visible_items:
        if item.image_url or item.bg_image:
            settings = seo_settings(item.extra, {'image_alt': '', 'image_decorative': False})
            image_total += 1
            image_ready += bool(settings['image_decorative'] or plain(settings['image_alt']))
    count = len(visible)
    seo, ai = [], []

    def check(group, key, title, weight, ratio, detail, target, *, unknown=False):
        earned = round(weight * min(1, max(0, ratio)))
        group.append({'id': key, 'title': title, 'weight': weight, 'earned': earned,
                      'status': 'unverified' if unknown else ('passed' if ratio >= 1 else 'needs-work'),
                      'detail': detail, 'target': target})

    eligibility_detail = 'Page is published and index is enabled in CMS.' if eligible else 'Publish this page and enable indexing to make its CMS configuration eligible for search.'
    check(seo, 'indexing', 'Published & indexable', 20, eligible, eligibility_detail, 'seo-indexing')
    check(seo, 'title', 'SEO title', 12, (1 if 20 <= len(title) <= 70 else .5) if title else 0, f'{len(title)} characters. This checklist uses 20–70 as an editorial guide, not a search engine limit.' if title else 'Write an SEO title describing this page.', 'id_page-seo_title')
    check(seo, 'description', 'Search description', 12, (1 if 60 <= len(description) <= 180 else .5) if description else 0, f'{len(description)} characters. This checklist uses 60–180 as an editorial guide; snippets can vary.' if description else 'Add a useful page description.', 'id_page-seo_description')
    check(seo, 'canonical', 'Canonical URL', 10, bool(canonical), f'Canonical configured: {canonical}' if canonical else 'Set an absolute canonical page URL.', 'id_page-canonical_url')
    check(seo, 'headings', 'Visible section headings', 12, headings / count if count else 0, f'{headings} of {count} visible sections have a text heading and a heading tag.', 'seo-sections')
    check(seo, 'images', 'CMS image descriptions', 8, image_ready / image_total if image_total else 1, f'{image_ready} of {image_total} CMS images have alt text or are marked decorative.' if image_total else 'No visible CMS images need descriptions. Catalog images are outside this check.', 'seo-sections')
    social = bool((config['og_title'] or title) and (config['og_description'] or description) and absolute_url(config['og_image_url'] or page.seo_image_url, canonical))
    check(seo, 'social', 'Social sharing metadata', 8, social, 'Social title, description and image are configured.' if social else 'Supply a social title, description and image, or their SEO fallbacks.', 'seo-social')
    check(seo, 'sitemap', 'Sitemap eligibility', 6, eligible and config['include_in_sitemap'] and bool(canonical), 'Include the published, indexable page in the storefront sitemap payload.', 'seo-languages')
    check(seo, 'language', 'Content language', 4, bool(config['language']), f'Default content language: {config["language"]}.', 'id_page-language')
    check(seo, 'schema', 'Page structured data', 8, schema, 'Page structured data is enabled with a canonical URL.' if schema else 'Enable structured data and provide a canonical URL.', 'seo-identity')

    check(ai, 'indexing', 'Search eligibility', 20, eligible, eligibility_detail, 'seo-indexing')
    check(ai, 'snippets', 'Search preview permission', 15, snippets, 'Text snippets are permitted by the CMS rules.' if snippets else 'The current nosnippet or max-snippet setting prevents text previews.', 'seo-indexing')
    check(ai, 'content', 'Accessible section copy', 20, text_sections / count if count else 0, f'{text_sections} of {count} visible sections contain a heading plus supporting copy or CMS card titles, and permit snippets. Catalog-generated copy is not assessed.', 'seo-sections')
    identity = bool(plain(config['organization_name']) and absolute_url(config['organization_url'] or canonical))
    check(ai, 'identity', 'Organization identity', 10, identity, 'Organization name and website are configured.' if identity else 'Add the organization name and its website to identify the publisher.', 'seo-identity')
    check(ai, 'schema', 'Machine-readable page', 15, schema, 'WebSite and WebPage structured data can be generated.' if schema else 'Enable page structured data with a canonical URL.', 'seo-identity')
    check(ai, 'sections', 'Structured visible sections', 10, structured_sections / count if count and schema else 0, f'{structured_sections} of {count} visible sections are eligible for content-based markup. Page structured data must also be enabled.', 'seo-sections')
    policy = config['oai_search_bot']
    policy_detail = {'allow': 'An explicit allow policy is configured for OAI-SearchBot; deployment is not verified.',
                     'block': 'OAI-SearchBot is blocked by your configured policy. Keep this if intentional.',
                     'inherit': 'Existing robots.txt rules have not been checked. Inherit does not mean blocked.'}[policy]
    check(ai, 'search-crawler', 'OpenAI search crawler policy', 10, policy == 'allow', policy_detail, 'seo-ai', unknown=policy == 'inherit')

    def report(key, title, checks):
        raw = sum(row['earned'] for row in checks)
        # Critical eligibility failures must not result in a healthy-looking score.
        score = min(raw, 40) if not eligible else raw
        if key == 'ai' and not snippets:
            score = min(score, 50)
        return {'key': key, 'title': title, 'score': score, 'raw_score': raw,
                'status': 'Strong configuration' if score >= 85 else 'Room to improve' if score >= 60 else 'Needs attention',
                'tone': 'good' if score >= 85 else 'fair' if score >= 60 else 'low',
                'checks': checks, 'passed': sum(row['status'] == 'passed' for row in checks),
                'total': len(checks), 'capped': score != raw}

    return {'version': 1, 'reports': [report('seo', 'SEO score', seo), report('ai', 'AI engine score', ai)],
            'scope': 'CMS configuration readiness only. Live crawling, indexing, rankings, AI citations, page speed and catalog-generated content are not audited. Training permission does not affect the score.'}


page_readiness = homepage_readiness
