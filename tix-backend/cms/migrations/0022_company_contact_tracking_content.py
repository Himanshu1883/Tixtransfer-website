from django.db import migrations


BENEFITS = [
    ('20+ Years Online', 'We have been online helping fans for more than 20+ years.'),
    ('SSL Secure Checkout', 'We use high levels of data encryption here and do not share your data with any third party vendors!'),
    ('Fast Secure Delivery', "All tickets are guaranteed to be delivered on time so you don\'t miss the events!"),
    ('150% Ticket Guarantee', 'Your tickets are guaranteed no matter what.'),
    ('Trusted and Verified Tickets', 'Providing your audience with a secure and reliable experience.'),
    ('Top-rated Support and Transparency', 'Ensuring clear communication and collaboration.'),
]


def fill_missing_content(apps, schema_editor):
    SitePage = apps.get_model('cms', 'SitePage')
    PageSection = apps.get_model('cms', 'PageSection')
    SectionItem = apps.get_model('cms', 'SectionItem')
    db = schema_editor.connection.alias

    contact = SitePage.objects.using(db).filter(slug='contact-us').first()
    track = SitePage.objects.using(db).filter(slug='track-order').first()

    if contact:
        form = PageSection.objects.using(db).filter(page=contact, key='contact-form').first()
        if form:
            extra = dict(form.extra or {})
            placeholders = {'first_name': 'Enter your first name', 'last_name': 'Enter your last name', 'email': 'Enter your email address', 'phone': 'Enter your phone number', 'country': 'Select your country', 'message': 'How can we help you?'}
            fields = []
            for field in extra.get('fields', []):
                field = dict(field)
                value = placeholders.get(field.get('name'))
                if value and not field.get('placeholder'):
                    field['placeholder'] = value
                fields.append(field)
            if fields:
                extra['fields'] = fields
            extra.setdefault('terms_text', 'I accept the')
            extra.setdefault('terms_links', [
                {'label': 'Terms & Conditions', 'href': extra.get('terms_href') or '/terms-and-conditions'},
                {'label': 'Privacy Policy', 'href': extra.get('privacy_href') or '/privacy-policy'},
            ])
            form.extra = extra
            form.save(update_fields=['extra'])
        benefits, _ = PageSection.objects.using(db).get_or_create(
            page=contact, key='why-us',
            defaults={'heading': 'Why Fans Choose 1boxoffice For Live Event Tickets', 'subheading': 'Our Benefits', 'sort_order': 40, 'extra': {'source': 'cms', 'layout': 'benefits_grid'}},
        )
        _ensure_benefits(SectionItem, db, benefits)

    if track:
        form = PageSection.objects.using(db).filter(page=track, key='tracking-form').first()
        if form:
            extra = dict(form.extra or {})
            placeholders = {'order_reference': 'Enter Your Order Reference', 'email': 'Enter your Email Address', 'surname': 'Enter your Surname'}
            fields = []
            for field in extra.get('fields', []):
                field = dict(field)
                value = placeholders.get(field.get('name'))
                if value and not field.get('placeholder'):
                    field['placeholder'] = value
                fields.append(field)
            if fields:
                extra['fields'] = fields
            form.extra = extra
            form.save(update_fields=['extra'])
        delivery = PageSection.objects.using(db).filter(page=track, key='delivery').first()
        if delivery:
            extra = dict(delivery.extra or {})
            extra.setdefault('support_note', 'Event within 48 hours and no delivery yet?')
            extra.setdefault('support_links', [
                {'label': 'Contact support', 'href': '/contact'},
                {'label': 'message us on WhatsApp', 'href': 'https://wa.me/+447498070285'},
            ])
            delivery.extra = extra
            delivery.save(update_fields=['extra'])
        benefits, _ = PageSection.objects.using(db).get_or_create(
            page=track, key='why-us',
            defaults={'heading': 'Why Fans Choose 1boxoffice For Live Event Tickets', 'subheading': 'Our Benefits', 'sort_order': 40, 'extra': {'source': 'cms', 'layout': 'benefits_grid'}},
        )
        _ensure_benefits(SectionItem, db, benefits)


def _ensure_benefits(SectionItem, db, section):
    if not section.heading:
        section.heading = 'Why Fans Choose 1boxoffice For Live Event Tickets'
    if not section.subheading:
        section.subheading = 'Our Benefits'
    if not section.extra:
        section.extra = {'source': 'cms', 'layout': 'benefits_grid'}
    section.save(update_fields=['heading', 'subheading', 'extra'])
    for index, (title, body) in enumerate(BENEFITS, start=1):
        slug = f'benefit-{index}'
        SectionItem.objects.using(db).get_or_create(
            section=section, slug=slug,
            defaults={'title': title, 'body': body, 'sort_order': index * 10},
        )


class Migration(migrations.Migration):
    dependencies = [('cms', '0021_common_sections')]
    operations = [migrations.RunPython(fill_missing_content, migrations.RunPython.noop)]
