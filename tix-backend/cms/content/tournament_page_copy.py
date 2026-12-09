from __future__ import annotations

from cms.content.football_browse_copy import (
    LIVE_WHY_US_CARDS,
    LIVE_WHY_US_CTA,
    LIVE_WHY_US_HEADING,
    LIVE_WHY_US_INTRO,
    LIVE_WHY_US_SUBHEADING,
)


def generic_tournament_section_defaults(name: str) -> dict[str, dict]:
    """Fallback copy for tournament entity pages without a league-specific pack."""
    from cms.content.core import TRUSTPILOT_REVIEW_URL

    return {
        'hero': {
            'heading': f'{name} Tickets',
            'body': (
                f'Find verified {name} tickets on 1BoxOffice. Listings update as fixtures are confirmed — '
                'every order is covered by our 150% money-back guarantee.'
            ),
            'extra': {'heading_tag': 'h1', 'content_source': 'cms'},
        },
        'featured-fixtures': {
            'heading': 'Featured Football Fixtures',
            'subheading': "Don't Miss These",
            'extra': {
                'source': 'catalog',
                'template_key': 'featured-fixtures',
                'limit': 7,
            },
        },
        'upcoming-events': {
            'heading': f'Upcoming {name} Matches',
            'subheading': 'Live availability',
            'extra': {
                'source': 'catalog',
                'template_key': 'upcoming-events',
                'layout': 'fixtures_with_filters',
            },
        },
        'browse-teams': {
            'heading': f'{name} Teams',
            'subheading': 'Browse tickets by club',
            'extra': {'source': 'catalog', 'template_key': 'browse-teams', 'limit': 32},
        },
        'popular-competitions': {
            'heading': 'Popular Competitions',
            'subheading': 'The Biggest Stages',
            'extra': {'source': 'catalog', 'layout': 'competition_grid',
                      'tabs': ['Trending', 'Sports', 'Concerts']},
        },
        'related-competitions': {
            'heading': 'Other Football Competitions',
            'subheading': 'Explore More',
            'extra': {'layout': 'competition_grid'},
        },
        'average-prices': {
            'extra': {'layout': 'pricing_with_benefits', 'sidebar': {
                'heading': 'Every order includes',
                'items': [{'title': LIVE_WHY_US_CARDS[index][0], 'body': LIVE_WHY_US_CARDS[index][1]}
                          for index in (3, 1, 5, 2)],
                'reviews_section_key': 'reviews',
            }},
        },
        'how-to-buy': {
            'heading': f'How to Buy {name} Tickets on 1BoxOffice',
            'extra': {'layout': 'steps', 'content_source': 'cms'},
        },
        'faqs': {
            'heading': f'Frequently Asked Questions About {name} Tickets',
            'extra': {'content_source': 'cms'},
        },
        'reviews': {
            'heading': 'What Football Fans Say About Us',
            'subheading': 'Verified Reviews',
            'cta_label': 'Read on Trustpilot',
            'cta_href': TRUSTPILOT_REVIEW_URL,
            'extra': {'content_source': 'cms', 'rating': '4.0', 'review_count': 330,
                      'source': 'cms', 'review_source': 'Trustpilot', 'layout': 'reviews_carousel'},
        },
        'why-us': {
            'heading': LIVE_WHY_US_HEADING,
            'subheading': LIVE_WHY_US_SUBHEADING,
            'body': LIVE_WHY_US_INTRO,
            'cta_label': LIVE_WHY_US_CTA,
            'cta_href': '/register',
            'extra': {'layout': 'benefits_grid', 'content_source': 'cms'},
        },
        'stats': {
            'extra': {'source': 'cms', 'layout': 'stat_row', 'content_source': 'cms'},
        },
    }


def is_premier_league_page(slug: str, title: str) -> bool:
    slug = (slug or '').strip().lower()
    title = (title or '').strip().lower()
    return slug == 'premier-league-tickets' or title == 'premier league'
