"""Restore competition filters and the CMS brand mosaic below homepage reviews."""
from django.db import migrations


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        section = Section.objects.using(alias).filter(page_id=page.pk, key='popular-competitions').first()
        if section:
            extra = dict(section.extra or {})
            extra['tabs'] = ['Trending', 'Sports', 'Concerts']
            for field in ('catalog_hidden', 'catalog_deleted'):
                extra[field] = [key for key in extra.get(field, []) if not key.startswith(('competition:trending-', 'competition:concerts-'))]
            extra['catalog_hidden_slots'] = [key for key in extra.get('catalog_hidden_slots', []) if not key.endswith(('|Trending', '|Concerts'))]
            section.extra = extra
            section.save(using=alias, update_fields=['extra'])
        story, _ = Section.objects.using(alias).get_or_create(page_id=page.pk, key='brand-story', defaults={
            'heading': 'From kick-off to encore — we get you there.', 'subheading': 'Live Is Louder In Person',
            'body': 'Two decades of getting fans through the turnstiles. Verified tickets, real humans on support, and one promise on every order: your seat is waiting.'})
        extra = dict(story.extra or {})
        extra.setdefault('highlight_text', 'we get you there.')
        extra.setdefault('badges', ['150% guarantee', 'Trustpilot 4.6★'])
        extra.setdefault('mosaic', {'football_field': '/images/football-field.jpg', 'football_hero': '/images/football-hero.jpg',
            'concert': '/images/concert-crowd.jpg', 'football_ball': '/images/football-ball.jpg'})
        story.extra = extra
        story.is_visible = True
        story.save(using=alias, update_fields=['extra', 'is_visible'])
        order = list((page.extra or {}).get('section_order') or [])
        order = [key for key in order if key != 'brand-story']
        if 'reviews' in order:
            order.insert(order.index('reviews') + 1, 'brand-story')
            page.extra = {**(page.extra or {}), 'section_order': order}
            page.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0069_homepage_league_event_filters')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
