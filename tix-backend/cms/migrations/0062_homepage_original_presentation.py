"""Restore the original homepage presentation while retaining catalogue data and CMS edits."""
from django.db import migrations

# Only replace the previous seeded copy; custom editorial text stays owned by the admin.
COPY = {
    'hero': ('Buy & Sell Tickets for Sports, Concerts and Live Events', 'Buy Football, F1 & Concert Tickets',
             'A Global Marketplace for Football, F1, Festivals, Fireworks and More.',
             'Find Verified Tickets For Football, Formula 1, Concerts And Live Events Worldwide.'),
    'featured-events': ('Upcoming Football Matches & Events', 'Find Your Next Live Moment', 'On Sale Now', "What's Hot Right Now"),
    'popular-competitions': ('Popular Tournaments', 'Popular Competitions', 'Leagues and Cups', 'The Biggest Stages'),
    'teams': ('Browse by Football Team', 'Browse by Football Team', 'Your Club', 'Follow Your Club'),
    'why-us': ('Why Fans Choose 1BoxOffice for Football Tickets', 'Confidence, Built In — On Every Order.', 'Our benefits', 'Why Fans Choose 1BoxOffice'),
    'newsletter': ('Subscribe & Score Exclusive Football Ticket Deals!', 'Subscribe & score exclusive deals', '', ''),
}


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        for key, (old_title, title, old_kicker, kicker) in COPY.items():
            section = Section.objects.using(alias).filter(page_id=page.pk, key=key).first()
            if not section:
                continue
            changed = []
            if section.heading.casefold() == old_title.casefold():
                section.heading = title
                changed.append('heading')
            if section.subheading.casefold() == old_kicker.casefold():
                section.subheading = kicker
                changed.append('subheading')
            extra = dict(section.extra or {})
            if key == 'hero' and extra.get('chip_source') == 'categories':
                extra.setdefault('highlight_text', 'Football, F1 & Concert')
                extra['chip_source'] = 'tournaments'
                extra['limit'] = 5
                section.extra = extra
                changed.append('extra')
            if key == 'teams' and extra.get('limit') == 8:
                extra['limit'] = 28
                extra['display_limit'] = 28
                section.extra = extra
                changed.append('extra')
            if changed:
                section.save(using=alias, update_fields=list(dict.fromkeys(changed)))


class Migration(migrations.Migration):
    dependencies = [('cms', '0061_homepage_reference_sections')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
