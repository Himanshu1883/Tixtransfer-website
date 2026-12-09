"""The ticket types the team uses (the same names SeatsBrokers shows), plus "My ticket type is not
listed". The PDF, mobile, paper and "other" types keep their codes (existing listings use them);
any other old type is deleted when no listing uses it, hidden otherwise."""
from django.db import migrations

# code, name, allows_upload, description
TICKET_TYPES = [
    ('local_delivery', 'Local Delivery', False,
     "You'll hand the tickets to the buyer in person, e.g. near the venue or at their hotel. Once they sell, "
     "we'll arrange the hand-over with you."),
    ('external_transfer', 'External Transfer', False,
     "Tickets sent to the buyer through the club's or ticketing site's own transfer (e.g. by email or a "
     "transfer link). We'll send you the buyer's details so you can transfer them."),
    ('season_card', 'Season Card', False,
     "A season card or membership card that gets the holder in. Once it sells, we'll tell you how to get the "
     'card to the buyer.'),
    ('paper', 'Paper Ticket', False,
     'Printed tickets, cards or wristbands that were posted to you. Once they sell, we\'ll tell you how to send '
     'them to the buyer.'),
    ('e_ticket', 'E-Ticket', True,
     'You received your tickets as a printable PDF, or as a QR code you show on a phone. Static QR codes and '
     'barcodes are accepted; screenshots of rotating barcodes are not.'),
    ('mobile_transfer', 'Mobile Ticket', False,
     "Tickets in the club's or ticket agency's app on your phone. We'll send you the buyer's details so you can "
     'transfer them in the app.'),
    ('other', 'My ticket type is not listed', False,
     'Your ticket type is not listed above. Our team will contact you about how to deliver them.'),
]


def seed(apps, schema_editor):
    ListingOption = apps.get_model('listings', 'ListingOption')
    Listing = apps.get_model('listings', 'Listing')
    for order, (code, name, upload, description) in enumerate(TICKET_TYPES, start=1):
        ListingOption.objects.update_or_create(
            kind='ticket_type', code=code,
            defaults={'name': name, 'allows_upload': upload, 'description': description,
                      'sort_order': order * 10, 'is_active': True},
        )
    old = ListingOption.objects.filter(kind='ticket_type').exclude(code__in=[row[0] for row in TICKET_TYPES])
    old.exclude(pk__in=Listing.objects.values_list('ticket_type', flat=True)).delete()
    old.update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [('listings', '0007_seating_and_option_lists')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
