"""Trustpilot-style review cards shared across football-tickets and related CMS pages."""

from __future__ import annotations

# title, body, author, country, date, review_stars (1–5, string for API)
FOOTBALL_TICKETS_REVIEWS: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        'Amazing experience',
        'Everything went well with the reservation and the delivery. The company truly delivers what is promised.',
        'Lucas Pinto',
        'PT',
        '18 May 2026',
        '5',
    ),
    (
        'A great experience, very professional',
        'Very professional and trusted — I received my ticket almost 36 hours before the game. Highly recommended.',
        'Houssam',
        'DE',
        '7 May 2026',
        '5',
    ),
    (
        'Kept in the loop the whole way',
        'The staff and admin answered all my queries and kept me updated on my tickets throughout the process.',
        'David Norton',
        'IE',
        '5 May 2026',
        '5',
    ),
    (
        'Great and fast customer support',
        'Tickets and service were exactly as described. Happy to buy again.',
        'Mac',
        'HR',
        '5 May 2026',
        '4',
    ),
    (
        'Trustworthy',
        'Perfect service, quick responses.',
        'Elvin Tahirli',
        'GB',
        '5 May 2026',
        '5',
    ),
    (
        'Everything was good!',
        'I received my tickets fast, and everything worked well on match day.',
        'Juan David Delgado',
        'CO',
        '21 Apr 2026',
        '4',
    ),
    (
        'Impressed with how fast tickets arrived',
        'Everything was handled efficiently, with updates throughout the process. Great job, 1BoxOffice!',
        'Dazza Slattery',
        'CA',
        '6 Apr 2026',
        '5',
    ),
    (
        'Great seats',
        'Great seats at Stamford Bridge.',
        'Jean-Marie',
        'FR',
        '20 Mar 2026',
        '5',
    ),
    (
        'Enjoyed every minute of the game!',
        'The ticket arrived right on schedule and the whole experience was seamless. Loved the game and the service.',
        'Robert Ruiz',
        'DK',
        '6 Mar 2026',
        '5',
    ),
    (
        'Smooth ticket purchase',
        'Simple booking process and the ticket delivery was successful. Happy with the service.',
        'Matthew Phillips',
        'IE',
        '5 Mar 2026',
        '4',
    ),
)

MUSIC_SHOW_TICKETS_REVIEWS: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        'Amazing experience',
        'Everything went well with the reservation and the delivery. The company truly delivers what is promised.',
        'Lucas Pinto',
        'PT',
        '18 May 2026',
        '5',
    ),
    (
        'A great experience, very professional',
        'Very professional and trusted — I received my ticket almost 36 hours before the game. Highly recommended.',
        'Houssam',
        'DE',
        '7 May 2026',
        '5',
    ),
    (
        'Kept in the loop the whole way',
        'The staff and admin answered all my queries and kept me updated on my tickets throughout the process.',
        'David Norton',
        'IE',
        '5 May 2026',
        '5',
    ),
    (
        'Great and fast customer support',
        'Tickets and service were exactly as described. Happy to buy again.',
        'Mac',
        'HR',
        '5 May 2026',
        '4',
    ),
    (
        'Trustworthy',
        'Perfect service, quick responses.',
        'Elvin Tahirli',
        'GB',
        '5 May 2026',
        '5',
    ),
    (
        'Everything was good!',
        'I received my tickets fast, and everything worked well on match day.',
        'Juan David Delgado',
        'CO',
        '21 Apr 2026',
        '4',
    ),
    (
        'Impressed with how fast tickets arrived',
        'Everything was handled efficiently, with updates throughout the process. Great job, 1BoxOffice!',
        'Dazza Slattery',
        'CA',
        '6 Apr 2026',
        '5',
    ),
    (
        'Great seats',
        'Great seats at Stamford Bridge.',
        'Jean-Marie',
        'FR',
        '20 Mar 2026',
        '5',
    ),
    (
        'Enjoyed every minute of the game!',
        'The ticket arrived right on schedule and the whole experience was seamless. Loved the game and the service.',
        'Robert Ruiz',
        'DK',
        '6 Mar 2026',
        '5',
    ),
    (
        'Smooth ticket purchase',
        'Simple booking process and the ticket delivery was successful. Happy with the service.',
        'Matthew Phillips',
        'IE',
        '5 Mar 2026',
        '4',
    ),
)


def review_item_extra(author: str, country: str, date: str, review_stars: str) -> dict[str, str]:
    stars = str(review_stars).strip()
    if stars not in {'1', '2', '3', '4', '5'}:
        stars = '5'
    return {
        'author': author,
        'country': country,
        'date': date,
        'review_stars': stars,
    }
