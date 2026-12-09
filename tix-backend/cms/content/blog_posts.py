"""Seed published blog posts for the paginated /api/cms/blog/posts/ API."""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.utils.text import slugify

from cms.models import BlogPost
from cms.content.force import seed_force_enabled

_MEDIA = 'https://media.1boxoffice.com/backend-uploads/blog'


def _row(
    path_slug: str,
    title: str,
    excerpt: str,
    *,
    image: str,
    category_slug: str,
    category_label: str,
    published: date,
    sort_order: int,
    topic_label: str = '',
    is_featured: bool = False,
) -> dict:
    slug = slugify(path_slug) or path_slug
    return {
        'slug': slug,
        'title': title,
        'excerpt': excerpt,
        'href': f'/blog/{path_slug}',
        'image_url': image,
        'category_slug': category_slug,
        'category_label': category_label,
        'topic_label': topic_label,
        'published_at': published,
        'sort_order': sort_order,
        'is_featured': is_featured,
        'is_published': True,
    }


BLOG_POST_ROWS: list[dict] = [
    _row(
        'uefa-euro-host-cities-and-stadiums',
        'Euro 2028 Host Cities and Stadiums: The Complete Guide',
        'All nine Euro 2028 venues confirmed: capacities, match allocation, tournament name changes, travel between host cities and when tickets go on sale.',
        image=f'{_MEDIA}/uefa-euro-2028-guide.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 8, 12),
        sort_order=1,
        is_featured=True,
    ),
    _row(
        'how-to-buy-bayern-munich-tickets-without-membership',
        'How to Buy Bayern Munich Tickets Without Membership',
        'Every Bayern Bundesliga home game is overbooked in 2026/27. The routes non-members can still use, with real prices, fees and the digital-ticket rule.',
        image=f'{_MEDIA}/bayern-munich-tickets-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 10, 7),
        sort_order=10,
    ),
    _row(
        'best-and-worst-seats-at-etihad-stadium',
        'Best and Worst Seats at the Etihad Stadium',
        "Best and worst seats at Man City's Etihad Stadium for 2026/27: new block numbers, Level 3, rail seats, the away end and the rows that get wet.",
        image=f'{_MEDIA}/etihad-stadium-view-guide.webp',
        category_slug='stadium-guides',
        category_label='Stadiums & Venues',
        topic_label='Fan Experience & Culture',
        published=date(2026, 10, 6),
        sort_order=20,
    ),
    _row(
        'ipswich-town-hospitality-packages-guide',
        'Ipswich Town Hospitality Packages: Lounges and Prices',
        'Ipswich Town hospitality at Portman Road in 2026/27: 12 packages from £132 per person to £16,800 a suite, with what each price includes.',
        image=f'{_MEDIA}/ipswich-town-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        topic_label='Fan Experience & Culture',
        published=date(2026, 10, 5),
        sort_order=30,
    ),
    _row(
        'best-and-worst-seats-at-anfield',
        'Best and Worst Seats at Anfield',
        'Where to sit at Anfield for view, noise and value, plus the blocks fans warn about: Kop corners, tight legroom, standing areas and the away end.',
        image=f'{_MEDIA}/anfield-view-guide.webp',
        category_slug='stadium-guides',
        category_label='Stadiums & Venues',
        topic_label='Fan Experience & Culture',
        published=date(2026, 10, 4),
        sort_order=40,
    ),
    _row(
        'how-to-buy-napoli-tickets-without-membership',
        'How to Buy Napoli Tickets Without Membership',
        'Buy Napoli tickets without membership in 2026/27: general sale dates, Fan Stadium Card rules, prices by sector and ID checks at the Maradona.',
        image=f'{_MEDIA}/napoli-tickets-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 10, 3),
        sort_order=50,
    ),
    _row(
        'coventry-city-hospitality-packages-guide',
        'Coventry City Hospitality Packages and Prices',
        'Every Coventry City hospitality lounge for 2026/27: what each includes, the seasonal prices, who can book single matches and the two dress codes.',
        image=f'{_MEDIA}/coventry-city-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        topic_label='Fan Experience & Culture',
        published=date(2026, 10, 2),
        sort_order=60,
    ),
    _row(
        'best-and-worst-seats-at-emirates-stadium',
        'Best and Worst Seats at the Emirates Stadium',
        'Where to sit at the Emirates in 2026/27: the upper tier verdict, Clock End safe standing, family blocks, the away corner and the seats fans say to avoid.',
        image=f'{_MEDIA}/emirates-stadium-view-guide.webp',
        category_slug='stadium-guides',
        category_label='Stadiums & Venues',
        topic_label='Fan Experience & Culture',
        published=date(2026, 10, 1),
        sort_order=70,
    ),
    _row(
        'how-to-buy-juventus-tickets-without-membership',
        'How to Buy Juventus Tickets Without Membership',
        'Buy Juventus tickets without membership in 2026/27: general sale dates, Juventus Card rules by sector, prices by stand and ID checks at Allianz Stadium.',
        image=f'{_MEDIA}/juve-tickets-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 9, 30),
        sort_order=80,
    ),
    _row(
        'nottingham-forest-hospitality-packages-guide',
        'Nottingham Forest Hospitality Packages and Prices',
        'Every City Ground lounge from Trentside to the Boardroom, the 2026/27 seasonal price freeze, which packages include drinks and how to get into big games.',
        image=f'{_MEDIA}/nottingham-forest-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        topic_label='Fan Experience & Culture',
        published=date(2026, 9, 29),
        sort_order=90,
    ),
    _row(
        'best-and-worst-seats-at-old-trafford',
        'Best and Worst Seats at Old Trafford',
        'Best seats at Old Trafford for view, noise and value, plus the blocks fans warn you about: restricted views, legroom, roof leaks and where the away end is.',
        image=f'{_MEDIA}/old-trafford-view-guide.webp',
        category_slug='stadium-guides',
        category_label='Stadiums & Venues',
        published=date(2026, 9, 28),
        sort_order=100,
    ),
    _row(
        'bournemouth-hospitality-packages-guide',
        'Bournemouth Hospitality: Packages and Prices',
        'Bournemouth hospitality for 2026/27: Club 1899, The Orchard, 2:21 and The Gallery, dated prices, fixture categories and how to book at Vitality Stadium.',
        image=f'{_MEDIA}/bournemouth-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 27),
        sort_order=110,
    ),
    _row(
        'how-to-buy-inter-milan-tickets-without-membership',
        'How to Buy Inter Milan Tickets Without Membership',
        'Buy Inter Milan tickets without membership in 2026/27: sale phases, BASE and PLUS fares, name-change rules, the free INTERISTA route and the derby.',
        image=f'{_MEDIA}/inter-milan-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 9, 26),
        sort_order=120,
    ),
    _row(
        'brentford-hospitality-packages-guide',
        'Brentford Hospitality Packages and Prices',
        'Brentford hospitality at the Gtech Community Stadium: lounges, seasonal prices and what each package includes for 2026/27.',
        image=f'{_MEDIA}/brentford-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 25),
        sort_order=130,
    ),
    _row(
        'richest-football-clubs-in-europe',
        'Richest Football Clubs in Europe',
        'How European clubs rank by revenue, wage bills and matchday income — and what it means for ticket prices and hospitality.',
        image=f'{_MEDIA}/richest-football-clubs-europe.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 24),
        sort_order=140,
    ),
    _row(
        'how-to-buy-ac-milan-tickets-without-membership',
        'How to Buy AC Milan Tickets Without Membership',
        'AC Milan general sales, Curva Sud rules and how non-members can still get San Siro seats in 2026/27.',
        image=f'{_MEDIA}/ac-milan-tickets-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 9, 23),
        sort_order=150,
    ),
    _row(
        'london-nye-fireworks-cost-guide',
        'London NYE Fireworks: Cost and Ticket Guide',
        'What London New Year fireworks tickets cost, when they sell out and how to plan a matchday weekend around the event.',
        image=f'{_MEDIA}/london-nye-fireworks-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 22),
        sort_order=160,
    ),
    _row(
        'sunderland-hospitality-packages-guide',
        'Sunderland Hospitality Packages and Prices',
        'Stadium of Light hospitality lounges, seasonal prices and matchday inclusions for Sunderland AFC in 2026/27.',
        image=f'{_MEDIA}/sunderland-hospitality-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 21),
        sort_order=170,
    ),
    _row(
        'how-to-buy-saudi-pro-league-tickets-without-membership',
        'How to Buy Saudi Pro League Tickets Without Membership',
        'General sale windows, ID checks and pricing for Riyadh and Jeddah clubs when you are not a local member.',
        image=f'{_MEDIA}/saudi-pro-league-tickets-guide.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 9, 20),
        sort_order=180,
    ),
    _row(
        'leeds-united-hospitality-packages-guide',
        'Leeds United Hospitality Packages and Prices',
        'Elland Road hospitality for 2026/27: lounges, seasonal rates and how to book for high-demand fixtures.',
        image=f'{_MEDIA}/leeds-united-hospitality-guide.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 19),
        sort_order=190,
    ),
    _row(
        'how-to-buy-la-liga-tickets-without-membership',
        'How to Buy La Liga Tickets Without Membership',
        'Spanish club membership rules, general sales and tourist routes for Barcelona, Real Madrid and other La Liga grounds.',
        image=f'{_MEDIA}/la-liga-tickets-without-membership.webp',
        category_slug='ticket-buying-guides',
        category_label='Ticket Buying Guides',
        published=date(2026, 9, 18),
        sort_order=200,
    ),
    _row(
        'everton-hospitality-packages-guide',
        'Everton Hospitality Packages and Prices',
        'Goodison Park and future Bramley-Moore hospitality options, prices and what each lounge includes.',
        image=f'{_MEDIA}/everton-hospitality-guide.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 17),
        sort_order=210,
    ),
    _row(
        'crystal-palace-hospitality-packages-guide',
        'Crystal Palace Hospitality Packages and Prices',
        'Selhurst Park hospitality packages, dress codes and seasonal pricing for 2026/27.',
        image=f'{_MEDIA}/crystal-palace-hospitality-guide.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 16),
        sort_order=220,
    ),
    _row(
        'fulham-hospitality-packages-guide',
        'Fulham Hospitality Packages and Prices',
        'Craven Cottage hospitality lounges, riverside packages and how to book for Premier League matchdays.',
        image=f'{_MEDIA}/fulham-hospitality-guide.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 15),
        sort_order=230,
    ),
    _row(
        'riyadh-derby-explained',
        'Riyadh Derby Explained',
        'Al-Hilal vs Al-Nassr: rivalry history, ticket demand, away rules and how to plan a Saudi Pro League derby trip.',
        image=f'{_MEDIA}/riyadh-derby-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 14),
        sort_order=240,
    ),
    _row(
        'away-matchday-guide-lisbon',
        'Away Matchday Guide: Lisbon',
        'Getting to Lisbon for European away days: flights, metro, stadium areas and where away fans gather.',
        image=f'{_MEDIA}/lisbon-away-matchday-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 13),
        sort_order=250,
    ),
    _row(
        'brighton-hospitality-packages-guide',
        'Brighton Hospitality Packages and Prices',
        'Amex Stadium hospitality for 2026/27: lounges, coastal views and seasonal package prices.',
        image=f'{_MEDIA}/brighton-hospitality-guide.webp',
        category_slug='premier-league',
        category_label='English Premier League',
        published=date(2026, 9, 12),
        sort_order=260,
    ),
    _row(
        'flying-to-f1-grand-prix-from-gulf',
        'Flying to an F1 Grand Prix from the Gulf',
        'Flight routes, visa tips and how to pair a Gulf departure with European football weekends.',
        image=f'{_MEDIA}/f1-gulf-travel-guide.webp',
        category_slug='fan-guides',
        category_label='Fan Guides',
        published=date(2026, 9, 11),
        sort_order=270,
    ),
]


@transaction.atomic
def seed_blog_posts() -> int:
    created = 0
    for row in BLOG_POST_ROWS:
        slug = row['slug']
        defaults = {**row}
        post, was_created = BlogPost.objects.get_or_create(slug=slug, defaults=defaults)
        if was_created:
            created += 1
        elif seed_force_enabled():
            for field, value in defaults.items():
                setattr(post, field, value)
            post.save()
    if seed_force_enabled():
        BlogPost.objects.exclude(slug__in=[row['slug'] for row in BLOG_POST_ROWS]).update(is_published=False)
    return created
