"""Apply homepage UAT copy: simpler brand story, About summary, Events and Guides."""
from django.db import migrations

OLD_BRAND_HEADING = 'From kick-off to encore — we get you there.'
OLD_GUIDES_HEADING = 'Football News & Ticket Buying Guides'
OLD_SEO_PREFIX = 'Buy Football Tickets Online'


def apply_copy(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    sections = Section.objects.using(alias).filter(page__page_type='homepage')
    for section in sections:
        changed = []
        extra = dict(section.extra or {})
        heading = section.heading or ''
        body = section.body or ''
        if section.key == 'brand-story' and (
            heading == OLD_BRAND_HEADING or 'kick-off to encore' in heading or 'turnstiles' in body
        ):
            section.heading = 'Tickets for the live events you care about.'
            section.subheading = 'Live is better in person'
            section.body = (
                'Sports, concerts and more. Verified tickets, real people on support, and every order guaranteed.'
            )
            extra['highlight_text'] = 'you care about.'
            changed.extend(['heading', 'subheading', 'body', 'extra'])
        if section.key == 'guides' and (section.heading == OLD_GUIDES_HEADING or 'Football News' in (section.heading or '')):
            section.heading = 'Events and Guides'
            changed.append('heading')
        if section.key == 'seo-content' and (
            (section.heading or '').startswith(OLD_SEO_PREFIX)
            or 'Buy Football Tickets Online' in (section.heading or '')
            or len(section.body or '') > 280
        ):
            section.heading = 'A simpler way to buy live event tickets'
            section.subheading = 'About 1BoxOffice'
            section.body = (
                '1BoxOffice is a ticket marketplace for sports, concerts and live events. '
                'We have helped fans since 2006, with verified sellers and a 150% money-back guarantee.'
            )
            section.cta_label = section.cta_label or 'About us'
            section.cta_href = section.cta_href or '/about'
            changed.extend(['heading', 'subheading', 'body', 'cta_label', 'cta_href'])
        if changed:
            section.extra = extra
            if 'extra' not in changed:
                changed.append('extra')
            section.save(using=alias, update_fields=list(dict.fromkeys(changed)))
    from cms.public_cache import bump_public_cache
    bump_public_cache()


class Migration(migrations.Migration):
    dependencies = [('cms', '0087_searchconsolesnapshot_refresh_state_and_more')]
    operations = [migrations.RunPython(apply_copy, migrations.RunPython.noop)]
