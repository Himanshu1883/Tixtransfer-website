"""Seating arrangement option + the split types, restrictions and benefits the team uses (the same
names SeatsBrokers shows). Old restrictions/benefits are deleted when no listing uses them, hidden
otherwise. Split codes are kept (the code relies on them); only their names change."""
import re

import django.db.models.deletion
from django.db import migrations, models

SPLITS = [
    ('all', 'All Together', 'Buyers must purchase all of your tickets together.'),
    ('pairs', 'In Pairs', 'Tickets are sold in pairs (2, 4, 6 …).'),
    ('no_single', 'Avoid Leaving Odd', 'Buyers can purchase any quantity that doesn’t leave a single ticket behind.'),
    ('any', 'No Preferences', 'Buyers can purchase any number of your tickets.'),
    ('single_seats', 'Single Seats', 'Your seats aren’t next to each other. Buyers can purchase any number of them.'),
]

SEATING = [
    'Not Seated Together',
    'All Tickets Seated Together',
    'Standing Only',
    'Food Token',
    'Tickets Seated In Pairs',
    'Up To Four Seats Together',
    'Unreserved Seating',
]

RESTRICTIONS = [
    'Under 14s accompanied by An Adult',
    'No under 16s',
    'No under 12s',
    'App Transfer Only',
    'Non Transferable',
    'No View',
    'Under 16s accompanied by An Adult',
    'Padded Seats',
    'Under 25 Ticket',
    'Original Buyer ID Required',
    'No Resale',
    'Concession Ticket - Student',
    'Adult + Junior',
    'Wheelchair & Easy Access Amenity',
    'Family Stand - 1 x Adult & 1 x Junior',
    'Concession Ticket - Child',
    'Concession Ticket - Senior Citizen',
    'Under 21 Ticket',
    'Under 18 Ticket',
    'No under 14s',
    'Purchase restricted to tessera del tifoso card owners',
    'Limited Or Restricted View',
    'Restricted Leg Room',
    'Away team passport holders not allowed - Passport copy required',
    'Passo card required',
    'Away fans not allowed',
    'Tickets not available for purchase by Italian citizens',
    'Wheelchair User Only',
    '21 And Over Ticket',
    'Over 18 Ticket',
    'Under 15s accompanied by An Adult',
    'Meet Up With Seller',
    'Side Or Rear View',
    'Screenshot',
    'Event Day Delivery',
]

BENEFITS = [
    'Food and drink voucher included',
    'Complimentary Tea and Coffee',
    'Matchday Program',
    'Complimentary Beer/Wine/Soft Drinks',
    'Welcome Drink on Arrival',
    'Half Time Drinks',
    'Includes Parking',
    'Includes VIP Pass',
    'Premium Seat',
    'Complimentary Drinks',
    'Buffet Style Food',
    'Lounge Access',
    'Sponsor / Federation Tickets',
    'Lounge Access 2H Before',
    'Multicourse Dinner',
    'Half Time Snacks',
    'Lounge Access 1 5H Before',
    'Multicourse Dinner Or Lunch',
    'Alcohol Free Area',
    'Vip Entrance',
    'Lounge Access 3H Before',
    'Exclusive Gifts',
    'Seating In Box',
    'Covered Vip Balcony',
    'Balcony Area Access',
    'Premium Restaurant Access',
    'Access To VIP Lounge',
    'Ticket with meal',
    'Drink Vouchers',
    'Meal Deal',
    'Off Site Hospitality',
    'Souvenir',
    'Stadium Tour Non Matchday',
    'Premium Bar Access',
    'Two Course Self Serve Buffet',
    'Dinner',
    'Hotel Stay',
    'Private Lounge',
    'Two Course Meal',
    'Post Match Drinks',
]


def _code(name):
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')[:48].rstrip('_')


def _replace_list(ListingOption, Listing, kind, names, field):
    codes = []
    for order, name in enumerate(names, start=1):
        code = _code(name)
        codes.append(code)
        ListingOption.objects.update_or_create(
            kind=kind, code=code,
            defaults={'name': name, 'description': '', 'sort_order': order * 10, 'is_active': True},
        )
    old = ListingOption.objects.filter(kind=kind).exclude(code__in=codes)
    used = set(Listing.objects.exclude(**{f'{field}__isnull': True}).values_list(field, flat=True))
    old.exclude(pk__in=used).delete()
    old.update(is_active=False)


def seed(apps, schema_editor):
    ListingOption = apps.get_model('listings', 'ListingOption')
    Listing = apps.get_model('listings', 'Listing')
    for order, (code, name, description) in enumerate(SPLITS, start=1):
        ListingOption.objects.update_or_create(
            kind='split', code=code,
            defaults={'name': name, 'description': description, 'sort_order': order * 10, 'is_active': True},
        )
    _replace_list(ListingOption, Listing, 'seating', SEATING, 'seating')
    _replace_list(ListingOption, Listing, 'disclosure', RESTRICTIONS, 'disclosures')
    _replace_list(ListingOption, Listing, 'attribute', BENEFITS, 'attributes')


class Migration(migrations.Migration):

    dependencies = [
        ('listings', '0006_card_holds_and_sales'),
    ]

    operations = [
        migrations.AddField(
            model_name='listing',
            name='seating',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='listings.listingoption'),
        ),
        migrations.AlterField(
            model_name='listingoption',
            name='kind',
            field=models.CharField(choices=[('ticket_type', 'Ticket type (delivery)'), ('split', 'Split type'), ('seating', 'Seating arrangement'), ('disclosure', 'Restriction'), ('attribute', 'Benefit')], max_length=16),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
