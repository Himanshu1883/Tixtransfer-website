"""Default choices for the "List tickets" form. Editable afterwards in Django admin (Listing options)."""
from django.db import migrations

TICKET_TYPES = [
    ('e_ticket', 'E-Tickets (PDF)', True,
     'You received your tickets as a printable PDF, or as a QR code you show on a phone. Static QR codes and '
     'barcodes are accepted; screenshots of rotating barcodes are not.'),
    ('mobile_transfer', 'Mobile Transfer Tickets', False,
     "Tickets in the club's or ticket agency's app, or a transfer link. We'll send you the buyer's details "
     'so you can transfer them.'),
    ('paper', 'Paper / Hard-stock Tickets', False,
     'Printed tickets, cards or wristbands that were posted to you. Once they sell, we\'ll tell you how to send '
     'them to the buyer.'),
    ('other', 'My ticket type is not shown', False, 'Your ticket type is not listed above. Our team will contact you.'),
]

SPLITS = [
    ('any', 'Any quantity', 'Buyers can purchase any number of your tickets.'),
    ('pairs', 'Sell in pairs', 'Tickets are only sold in pairs (2, 4, 6 …).'),
    ('no_single', "Don't leave a single ticket", 'Buyers can purchase any quantity that doesn\'t leave one ticket behind.'),
    ('all', 'Sell all together', 'All tickets in this listing must be bought together.'),
]

DISCLOSURES = [
    ('restricted_view', 'Restricted view'),
    ('partial_view', 'Partial view'),
    ('side_view', 'Side view'),
    ('standing_only', 'Standing only'),
    ('home_fans_only', 'Home supporters only'),
    ('away_fans_only', 'Away supporters only'),
    ('age_18_plus', '18+ section'),
    ('under_16_accompanied', 'Under 16s must be accompanied'),
    ('alcohol_free', 'Alcohol-free section'),
    ('wheelchair_accessible', 'Wheelchair accessible'),
]

ATTRIBUTES = [
    ('aisle_seat', 'Aisle seat'),
    ('seated_together', 'Seated together'),
    ('vip_hospitality', 'VIP / hospitality access'),
    ('food_drink', 'Food & drinks included'),
    ('parking', 'Parking included'),
    ('lounge_access', 'Lounge access'),
    ('commemorative', 'Commemorative tickets'),
]


def seed(apps, schema_editor):
    ListingOption = apps.get_model('listings', 'ListingOption')
    rows = [
        *[dict(kind='ticket_type', code=c, name=n, allows_upload=u, description=d) for c, n, u, d in TICKET_TYPES],
        *[dict(kind='split', code=c, name=n, description=d) for c, n, d in SPLITS],
        *[dict(kind='disclosure', code=c, name=n) for c, n in DISCLOSURES],
        *[dict(kind='attribute', code=c, name=n) for c, n in ATTRIBUTES],
    ]
    order: dict[str, int] = {}
    for row in rows:
        order[row['kind']] = order.get(row['kind'], 0) + 10
        ListingOption.objects.update_or_create(
            kind=row['kind'], code=row['code'], defaults={**row, 'sort_order': order[row['kind']]},
        )


class Migration(migrations.Migration):
    dependencies = [('listings', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
