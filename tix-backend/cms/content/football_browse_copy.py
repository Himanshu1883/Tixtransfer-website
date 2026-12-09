"""Exact storefront copy from 1boxoffice.com football-teams and football-tournaments."""

from __future__ import annotations

LIVE_WHY_US_HEADING = 'Why Fans Choose 1BoxOffice for Football Tickets'
LIVE_WHY_US_SUBHEADING = 'Our benefits'
LIVE_WHY_US_INTRO = 'We provide our customers with top-tier resources, infrastructure and support.'
LIVE_WHY_US_CTA = 'Join Now'
LIVE_WHY_US_CARDS = [
    ('20+ Years Online', 'We have been online helping fans for more than 20+ years.'),
    (
        'SSL Secure Checkout',
        'We use high levels of data encryption here and do not share your data with any third party vendors!',
    ),
    (
        'Fast Secure Delivery',
        'All tickets are guaranteed to be delivered on time so you don’t miss the events!',
    ),
    ('150% Ticket Guarantee', 'Your tickets are guaranteed no matter what.'),
    ('Trusted and Verified Tickets', 'Providing your audience with a secure and reliable experience.'),
    ('Top-rated Support and Transparency', 'Ensuring clear communication and collaboration.'),
]

TEAMS_SEO_TITLE = 'Football Teams 2025/2026 | Buy & Sell Tickets | 1BoxOffice'
TEAMS_SEO_DESCRIPTION = (
    'Looking for official football team tickets? 1BoxOffice connects you to the biggest matches '
    'across Europe and beyond from international football matches such as the 2026 World Cup to top '
    'club competitions like the Champions League & Premier League.'
)
TEAMS_HERO_HEADING = 'Football Teams'
TEAMS_HERO_SUBHEADING = 'Browse All Football Teams'
TEAMS_HERO_BODY = (
    'Looking for official football team tickets? 1BoxOffice connects you to the biggest matches '
    'across Europe and beyond from international football matches such as the 2026 World Cup to top '
    'club competitions like the Champions League & Premier League. Whether you are planning ahead or '
    'buying last minute, secure your seats safely with instant booking, trusted sellers, and '
    'guaranteed delivery.'
)
TEAMS_GRID_HEADING = 'Browse by Football Team'

TOURNAMENTS_SEO_TITLE = 'Football Tournament Tickets 2026/27 | 1BoxOffice'
TOURNAMENTS_SEO_DESCRIPTION = (
    'Football tournament tickets behave nothing like league tickets. Buy verified tickets for the '
    'Champions League, Premier League, World Cup, Euro 2028 and every major football competition.'
)
TOURNAMENTS_HERO_BODY = (
    'Football tournament tickets behave nothing like league tickets, and buyers who treat them the same '
    'way tend to lose out. A league seat goes on sale months ahead against a fixed fixture list. A knockout '
    'tie does not exist until the previous round finishes, which compresses the entire buying window into a '
    'handful of days and puts every supporter of both clubs into the market at the same moment. That single '
    'structural difference explains most of what follows on this page.'
)
TOURNAMENTS_INTRO_BODY = (
    'The 2026/27 campaign is unusually dense. A summer World Cup pushed the European season back by a week, '
    'and the calendar then runs almost without pause into the AFC Asian Cup in January 2027, the Nations '
    'League Finals in June 2027 and on towards Euro 2028. Between the start of this season and the summer '
    'of 2030 there are more major national team tournaments scheduled than in any comparable four-year stretch.\n\n'
    'This page covers every competition currently listed on 1BoxOffice, when seats for each one realistically '
    'reach the resale market, what the pricing tiers mean and how to choose a seat when a venue uses a category '
    'system rather than named stands. It is written for buyers, so each competition links straight through to '
    'the fixtures on sale.'
)

LEAGUE_CALENDAR_BODY = (
    'Domestic leagues offer the longest lead time of anything on this page. Full fixture lists are published '
    'two months before a ball is kicked, which means a seat can be bought before the opposition has signed a '
    'player. Kick-off times still move for broadcast, usually three to five weeks ahead of each round, so a '
    'date is firmer than a time.'
)
LEAGUE_CALENDAR_TABLE = {
    'columns': ['League', '2026/27 window', 'Format', 'Practical buying note'],
    'rows': [
        {
            'href': '/premier-league-tickets',
            'cells': [
                'Premier League',
                '21 August 2026 to 30 May 2027',
                '20 clubs, 38 rounds',
                'Started a week later than usual to allow recovery after the summer World Cup. Final round played simultaneously.',
            ],
        },
        {
            'href': '/efl-championship-tickets',
            'cells': [
                'EFL Championship',
                '14 August 2026 to May 2027',
                '24 clubs, 46 rounds',
                'Play-offs expand from four clubs to six this season, adding two more knockout dates at the end.',
            ],
        },
        {
            'href': '/la-liga-tickets',
            'cells': [
                'La Liga',
                '15 August 2026 to 30 May 2027',
                '20 clubs, 38 rounds',
                'Earliest start of the major European leagues. The two Clasico dates clear faster than anything else on the calendar.',
            ],
        },
        {
            'href': '/serie-a-tickets',
            'cells': [
                'Serie A',
                '23 August 2026 to 30 May 2027',
                '20 clubs, 38 rounds',
                'Away allocations in Italy are tightly controlled and often restricted to registered supporters.',
            ],
        },
        {
            'href': '/bundesliga-tickets',
            'cells': [
                'Bundesliga',
                '28 August 2026 to 22 May 2027',
                '18 clubs, 34 rounds',
                'Latest start of the major leagues. Standing terraces are not resold, which caps supply at several grounds.',
            ],
        },
        {
            'href': '/ligue1-tickets',
            'cells': [
                'Ligue 1',
                '23 August 2026 to 29 May 2027',
                '18 clubs, 34 rounds',
                'Two fewer clubs than the other major leagues, so fewer home dates per club per season.',
            ],
        },
        {
            'href': '/liga-portugal-tickets',
            'cells': [
                'Liga Portugal',
                'August 2026 to May 2027',
                '18 clubs, 34 rounds',
                'Lisbon and Porto derbies clear first. Smaller grounds elsewhere mean thin resale supply.',
            ],
        },
        {
            'href': '/scottish-premiership-tickets',
            'cells': [
                'Scottish Premiership',
                '1 August 2026 to 16 May 2027',
                '12 clubs, split after 33 rounds',
                'Starts before every other league here. The post-split fixture list is not confirmed until April.',
            ],
        },
        {
            'href': '/super-lig-tickets',
            'cells': [
                'Super Lig',
                'August 2026 to May 2027',
                '18 clubs, 34 rounds',
                'Istanbul derbies carry the sharpest demand. Away allocations are frequently reduced or withdrawn.',
            ],
        },
        {
            'href': '/saudi-pro-league-tickets',
            'cells': [
                'Saudi Pro League',
                '13 August 2026 to 29 May 2027',
                '18 clubs, 34 rounds, 306 matches',
                'Pauses from mid-December to February while Saudi Arabia hosts the AFC Asian Cup, leaving 16 rounds after the restart.',
            ],
        },
    ],
}

CONTINENTAL_BODY = (
    'Continental competitions split into two halves that behave completely differently. A league or group phase '
    'gives months of notice. A knockout round gives roughly three weeks between the draw and the first leg, and '
    'that is where supply tightens and prices move.'
)
CONTINENTAL_TABLE = {
    'columns': ['Competition', '2026/27 window', 'Final', 'Practical buying note'],
    'rows': [
        {
            'href': '/champions-league-tickets',
            'cells': [
                'Champions League',
                'Qualifying from 7 July 2026, league phase from 8 September',
                'Estadio Metropolitano, Madrid, 5 June 2027',
                'League phase draw on 27 August 2026. Every club knows its four home opponents from that date.',
            ],
        },
        {
            'href': '/europa-league-tickets',
            'cells': [
                'Europa League',
                '16 September 2026 to 26 May 2027',
                'Waldstadion, Frankfurt, 26 May 2027',
                'Eight league phase matches per club. Larger away allocations than the Champions League at most grounds.',
            ],
        },
        {
            'href': '/conference-league-tickets',
            'cells': [
                'Conference League',
                '15 October 2026 to 2 June 2027',
                'Besiktas Stadium, Istanbul, 2 June 2027',
                'Smaller grounds throughout, so a sell-out is common even for a league phase fixture.',
            ],
        },
        {
            'href': '/uefa-super-cup-tickets',
            'cells': [
                'UEFA Super Cup',
                'Single match each August',
                'Neutral venue announced years ahead',
                'Champions League holders against Europa League holders. One allocation, no replay, no second chance.',
            ],
        },
        {
            'href': '/afc-champions-league-elite-tickets',
            'cells': [
                'AFC Champions League Elite',
                'Qualifying from 11 August 2026, competition proper 14 September 2026 to 1 May 2027',
                'Saudi Arabia hosts the finals through 2029',
                '32 clubs. The centralised finals format concentrates the closing rounds into one country.',
            ],
        },
        {
            'href': '/afc-champions-league-two-tickets',
            'cells': [
                'AFC Champions League Two',
                'September 2026 to May 2027',
                'Two-legged final',
                "Asia's secondary club competition. Grounds are smaller and allocations correspondingly tighter.",
            ],
        },
        {
            'href': '/intercontinental-cup-tickets',
            'cells': [
                'Intercontinental Cup',
                'Short knockout series, staged in December',
                'Single match',
                'Contested by continental champions. A handful of matches only, so pricing behaves like a final.',
            ],
        },
        {
            'href': '/club-world-cup-tickets',
            'cells': [
                'Club World Cup',
                'Four-year cycle, next edition 2029',
                'Single match',
                'Group and knockout format across a single host country. Longest lead time of any knockout tournament here.',
            ],
        },
    ],
}
CONTINENTAL_BULLETS = [
    'Home and away order is set by seeding, not by the draw. The seeded club plays the return leg at home. The draw decides only who plays whom.',
    'The away allocation minimum is 5% of capacity under UEFA safety regulations. How a club then distributes that allocation, whether by loyalty points or ballot, is a club practice rather than a competition rule.',
    'Season ticket coverage of European home fixtures varies materially by club. Some of the largest clubs bundle league phase matches into the season ticket, which removes those seats from general sale entirely. Others sell them separately.',
]
CONTINENTAL_FOOTNOTE = (
    'The Champions League knockout dates are fixed in advance and do not move: play-offs on 16, 17, 23 and 24 February 2027, '
    'the round of 16 on 9, 10, 16 and 17 March, quarter-finals on 6, 7, 13 and 14 April and semi-finals across 27 and 28 April '
    'and 4 and 5 May. England has six clubs in the league phase this season, Spain five and Germany, Italy and France four each.'
)

DOMESTIC_CUPS_BODY = (
    'Domestic cups offer the lowest entry price of any route into a major stadium, and they are the most overlooked '
    'part of the football cups market. A third round tie at a Premier League ground routinely sells below a league fixture '
    'at the same venue because the opposition is lower ranked and the crowd is smaller. That gap closes sharply from the '
    'quarter-finals onward.'
)
DOMESTIC_CUPS_TABLE = {
    'columns': ['Cup competition', 'Country', 'Final', 'What shapes availability'],
    'rows': [
        {
            'href': '/fa-cup-tickets',
            'cells': [
                'FA Cup',
                'England',
                'Wembley Stadium, 22 May 2027',
                'Qualifying opens in early August, the tournament proper starts on 7 November 2026 and top-flight clubs enter in January.',
            ],
        },
        {
            'href': '/efl-cup-tickets',
            'cells': [
                'EFL Cup',
                'England',
                'Wembley Stadium, 21 March 2027',
                'Early rounds are the lowest-priced route into a Premier League ground all season. Semi-finals are two-legged.',
            ],
        },
        {
            'href': '/fa-community-shield-tickets',
            'cells': [
                'FA Community Shield',
                'England',
                'Single match in August',
                'League champions against FA Cup holders. Normally at Wembley Stadium, though it relocates when the venue is unavailable.',
            ],
        },
        {
            'href': '/copa-del-rey-tickets',
            'cells': [
                'Copa del Rey',
                'Spain',
                'Neutral ground, scheduled for La Cartuja in Seville',
                'Lower division sides host the early rounds at small capacities. Seeded clubs enter later with a bye.',
            ],
        },
        {
            'href': '/spanish-super-cup-tickets',
            'cells': [
                'Supercopa de Espana',
                'Spain',
                'Four-team mini tournament',
                'Staged abroad in recent editions, which changes the travel calculation entirely.',
            ],
        },
        {
            'href': '/coppa-italia-tickets',
            'cells': [
                'Coppa Italia',
                'Italy',
                'Single match, historically in Rome',
                'Seeded clubs enter late, so their first tie is usually a home last-16 match.',
            ],
        },
        {
            'href': '/italian-super-cup-tickets',
            'cells': [
                'Supercoppa Italiana',
                'Italy',
                'Four-team mini tournament',
                'Also staged abroad in recent editions, with semi-finals and final inside a single week.',
            ],
        },
        {
            'href': '/french-cup-tickets',
            'cells': [
                'Coupe de France',
                'France',
                'Neutral ground',
                'Amateur clubs host top-flight opposition in the early rounds at very small grounds.',
            ],
        },
        {
            'href': '/trophee-des-champions-tickets',
            'cells': [
                'Trophee des Champions',
                'France',
                'Single match',
                'Played before the league season starts, often outside France.',
            ],
        },
        {
            'href': '/taca-de-portugal-tickets',
            'cells': [
                'Taca de Portugal',
                'Portugal',
                'Neutral ground',
                'Two-legged semi-finals split demand across four dates rather than two.',
            ],
        },
        {
            'href': '/portuguese-super-cup-tickets',
            'cells': [
                'Supertaca Candido de Oliveira',
                'Portugal',
                'Single match',
                'Curtain-raiser to the Portuguese season with one allocation and no replay.',
            ],
        },
        {
            'href': '/kings-cup-tickets',
            'cells': [
                "King's Cup",
                'Saudi Arabia',
                'Single match, usually in May',
                'Season-long knockout running alongside the league. Later rounds pull the largest crowds of the domestic calendar.',
            ],
        },
        {
            'href': '/saudi-super-cup-tickets',
            'cells': [
                'Saudi Super Cup',
                'Saudi Arabia',
                'Four-team mini tournament',
                'Frequently staged outside Saudi Arabia, so check the host city before booking travel.',
            ],
        },
        {
            'href': '/egyptian-super-cup-tickets',
            'cells': [
                'Egyptian Super Cup',
                'Egypt',
                'Single match or mini tournament',
                'Regularly staged in the United Arab Emirates rather than in Egypt.',
            ],
        },
    ],
}
DOMESTIC_CUPS_FOOTNOTE = (
    'Super cups are worth flagging separately. Six of the fourteen entries above are one-off matches or short mini '
    'tournaments, which means there is no second chance if a date is missed. Unlike a league fixture, there is no '
    'comparable match later in the season.'
)

NATIONAL_BODY = (
    'Four major international football tournaments fall inside the next four years, and the qualifying campaigns for '
    'three of them are already running. This is the cluster that drives the sharpest price movement, because a national '
    'team match sells to an entire country rather than to a club\'s supporter base.'
)
NATIONAL_TABLE = {
    'columns': ['Tournament', 'Dates', 'Hosts', 'Format and buying note'],
    'rows': [
        {
            'href': '/afc-asian-cup-tickets',
            'cells': [
                'AFC Asian Cup',
                '7 January to 5 February 2027',
                'Saudi Arabia',
                '24 teams across eight stadiums in Riyadh, Jeddah and Al Khobar. Opening match and final at King Fahd Sports City Stadium.',
            ],
        },
        {
            'href': '',
            'cells': [
                'Africa Cup of Nations',
                '19 June to 17 July 2027',
                'Kenya, Tanzania and Uganda',
                '24 teams. The first edition hosted by three countries and the first in East Africa since 1976.',
            ],
        },
        {
            'href': '/uefa-euro-tickets',
            'cells': [
                'Euro 2028',
                '9 June to 9 July 2028',
                'England, Scotland, Wales and the Republic of Ireland',
                '24 teams, 51 matches, nine stadiums in eight cities. Around three million tickets expected.',
            ],
        },
        {
            'href': '',
            'cells': [
                'World Cup 2030',
                'June and July 2030',
                'Morocco, Spain and Portugal',
                'Centenary edition, with opening matches in Uruguay, Argentina and Paraguay. Longest planning horizon on this page.',
            ],
        },
        {
            'href': '/uefa-nations-league-tickets',
            'cells': [
                'Nations League',
                '24 September 2026 to 13 June 2027',
                'Home and away, finals hosted later',
                'League phase across two autumn windows, quarter-finals in March 2027 and the finals from 9 to 13 June 2027.',
            ],
        },
        {
            'href': '/afc-asian-qualifiers-tickets',
            'cells': [
                'AFC Asian qualifiers',
                'International windows through the cycle',
                'Home and away',
                'Single-match deciders produce demand out of proportion to the size of the ground.',
            ],
        },
        {
            'href': '/copa-america-tickets',
            'cells': [
                'Copa America',
                'Next edition 2028',
                'Rotating',
                'The South American championship, running on a four-year cycle alongside the European Championship.',
            ],
        },
        {
            'href': '/finalissima-tickets',
            'cells': [
                'Finalissima',
                'Irregular, between tournament cycles',
                'Neutral venue',
                'A single match between the European and South American champions. One allocation only.',
            ],
        },
        {
            'href': '/arab-cup-tickets',
            'cells': [
                'Arab Cup',
                'Four-year cycle',
                'Rotating, most recently Qatar',
                'Regional tournament with a compressed fixture list and heavy local demand.',
            ],
        },
    ],
}
NATIONAL_FOOTNOTE = (
    'Euro 2028 is the one to plan around if you are based in the United Kingdom or Ireland. The opening match is at the '
    'National Stadium of Wales in Cardiff, and both semi-finals and the final are at Wembley Stadium on Sunday 9 July 2028. '
    'The other seven venues are Tottenham Hotspur Stadium in London, Manchester City Stadium, Everton Stadium in Liverpool, '
    'St James\' Park in Newcastle, Villa Park in Birmingham, Hampden Park in Glasgow and Dublin Arena. Northern Ireland is a '
    'host association but stages no matches, because the proposed Belfast venue was dropped in 2024.\n\n'
    'The qualifying draw is in Belfast on Sunday 6 December 2026, group matches run through 2027 and the play-off round is in '
    'March 2028. Two automatic places are reserved for the highest-ranked host nations that fail to qualify on the pitch. '
    'Seats will not be priced by the organiser until autumn 2027, after the final draw.\n\n'
    'The 2030 World Cup will be the first staged across six countries and three continents, and the first held in North Africa. '
    'The tournament is planned for 48 teams, though a one-off expansion to 64 for the centenary edition has been proposed and '
    'remains unresolved. Morocco\'s involvement makes this the strongest tournament prospect for supporters travelling from the '
    'Middle East and North Africa in a generation.'
)

PRICING_BODY = (
    'Tournament pricing is driven by scarcity of the fixture rather than quality of the seat, which is the reverse of how '
    'league pricing works. A mid-table league match has thirty-eight equivalents across a season. A semi-final second leg has '
    'one. Five factors set the price on any given listing.'
)
PRICING_BULLETS = [
    'Round. Price roughly doubles at each knockout stage. The step from quarter-final to semi-final is usually the sharpest.',
    'Whether the tie is decided. A second leg where the first finished level attracts a different market from one where the tie is already settled.',
    'Neutral venue status. Finals split allocations between two sets of supporters plus a neutral pool, which removes the home advantage in supply that exists all season.',
    'Travel distance. A final staged far from both competing clubs releases more seats into resale than one staged near either.',
    'Category or zone. Tournament venues price by category rather than by stand, so two seats in the same physical block can carry different prices.',
]
PRICING_TABLE = {
    'columns': ['Ticket tier', 'Typical resale range', 'Best for', 'Notes'],
    'rows': [
        {
            'cells': [
                'Category 4 and upper tiers',
                '£45 – £130',
                'Group and early knockout matches',
                'Widest availability. Behind the goal or high in the corners at most venues.',
            ]
        },
        {
            'cells': [
                'Category 3',
                '£90 – £240',
                'Balancing view against outlay',
                'Upper longside or lower corner. The tier that clears first at group stage.',
            ]
        },
        {
            'cells': [
                'Category 2',
                '£170 – £430',
                'Quarter-finals and semi-finals',
                'Lower tier away from halfway, or upper tier central at larger grounds.',
            ]
        },
        {
            'cells': [
                'Category 1',
                '£300 – £800+',
                'Finals and marquee ties',
                'Central lower and middle tiers. Smallest allocation of the four categories.',
            ]
        },
        {
            'cells': [
                'Hospitality and VIP',
                '£650 – £2,500+',
                'Guaranteed seat with catering',
                'Sold as packages rather than single seats. Released earlier than general tickets.',
            ]
        },
    ],
}
PRICING_FOOTNOTE = (
    'Prices reflect typical resale ranges across the competitions listed on this page and may change as demand and '
    'availability shift closer to each match.'
)

SEAT_BODY = (
    'Category numbering describes price band, not physical position, and that catches out buyers used to named stands. '
    'A Category 1 seat at one venue can sit in a completely different part of the ground from a Category 1 seat at another, '
    'because each organiser maps its own categories onto the stadium it is using.'
)
SEAT_TABLE = {
    'columns': ['Area', 'What it suits', 'Pricing bracket', 'General guidance'],
    'rows': [
        {
            'cells': [
                'Lower tier central',
                'Closest view of play at pitch level',
                'Category 1',
                'Sightlines are lowest, so play on the far side can be partially screened by the near touchline.',
            ]
        },
        {
            'cells': [
                'Lower tier corner and wide',
                'Atmosphere near the supporter blocks',
                'Category 2',
                'Often adjacent to the loudest sections. Expect standing for long periods regardless of the seat designation.',
            ]
        },
        {
            'cells': [
                'Upper tier central',
                'Reading the shape of the match',
                'Category 2 or 3',
                'The most consistently underrated tier at tournament venues. Full pitch visible.',
            ]
        },
        {
            'cells': [
                'Behind the goal',
                'Lowest outlay for a big fixture',
                'Category 3 or 4',
                'One end is usually allocated to each set of supporters. Check which before buying.',
            ]
        },
        {
            'cells': [
                'Hospitality tiers',
                'Seat plus food and a lounge',
                'Premium',
                'Padded seating at or near halfway. Access times start well before kick-off.',
            ]
        },
    ],
}
SEAT_FOOTNOTE = (
    'One practical rule for two-legged ties: buy the leg at the smaller ground first if you can only attend one. '
    'Supply is thinner there, so it moves faster and rises further.'
)

RIVAL_BODY = (
    'A neutral venue final splits the ground into three, and buying into the wrong section is the most common mistake at '
    'this level. Club colours in the opposing end can result in refused entry or relocation by stewards, and that applies '
    'to scarves and replica shirts as much as anything else.'
)
RIVAL_TABLE = {
    'columns': ['Supporter type', 'Best approach'],
    'rows': [
        {
            'cells': [
                'Supporters of either finalist',
                'Buy into the end allocated to your club. Listings for finals normally state the section, so read the listing notes before checkout rather than after.',
            ]
        },
        {
            'cells': [
                'Neutral buyers',
                'Target the longside sections between the two ends. These carry the mixed allocation and have the fewest restrictions on what you can wear.',
            ]
        },
        {
            'cells': [
                'Groups travelling together',
                'Buy as a single order. Seats are allocated together only when listed together, so splitting an order across two listings usually splits the party.',
            ]
        },
    ],
}

HOSPITALITY_BODY = (
    'Hospitality is released earlier than general seating for almost every tournament, which makes it the one reliable '
    'route into a final that does not depend on a ballot. The trade-off is that packages are priced per person and rarely refundable.'
)
HOSPITALITY_TABLE = {
    'columns': ['Hospitality option', 'Typical buyer', 'Main appeal'],
    'rows': [
        {
            'cells': [
                'Lounge and padded seat',
                'Supporters wanting comfort over atmosphere',
                'Entry two to three hours before kick-off with a bar and seating area.',
            ]
        },
        {
            'cells': [
                'Dining package',
                'Groups marking an occasion',
                'A served meal before the match and a return to the lounge at half-time.',
            ]
        },
        {
            'cells': [
                'Executive box',
                'Parties of eight to sixteen',
                'Private space with a dedicated view. The only tier that guarantees the whole group sits together.',
            ]
        },
        {
            'cells': [
                'Premium pitchside',
                'Buyers prioritising proximity',
                'Closest seating to the touchline with lounge access included.',
            ]
        },
    ],
}

DELIVERY_BODY = (
    'Tournament matches are increasingly digital-only, and the transfer process differs from a normal league fixture '
    'because allocations are confirmed later. Read the delivery method on the listing before you buy, not after.'
)
DELIVERY_TABLE = {
    'columns': ['Delivery type', 'What to check'],
    'rows': [
        {
            'cells': [
                'Mobile transfer',
                'Whether the transfer arrives before travel or on matchday. Late allocation ties often release closer to kick-off than league fixtures.',
            ]
        },
        {
            'cells': [
                'Electronic ticket',
                'That your phone is charged and the pass is downloaded before you reach the ground. Signal around large venues is unreliable at peak arrival.',
            ]
        },
        {
            'cells': [
                'Collection near the venue',
                'The collection window and address. Some tournament collections close earlier than kick-off.',
            ]
        },
        {
            'cells': [
                'Courier delivery',
                'Whether the address can receive a signed delivery. This matters most for buyers travelling from abroad.',
            ]
        },
    ],
}
DELIVERY_FOOTNOTE = (
    'Bring photo identification that matches the booking name. A growing number of tournament venues check identification '
    'at the turnstile as well as at the ticket check, and hospitality entry almost always requires it.'
)

HOW_TO_BUY_STEPS = [
    (
        'Find your fixture',
        'Open the competition you want from the calendar above and select the match. Group stage fixtures are listed as soon as the draw is made. Knockout ties appear once the previous round is complete.',
    ),
    (
        'Create an account or log in',
        'Complete 1BoxOffice register before a draw is made rather than after. Knockout ties move quickly and an existing account removes a step at the point when supply is thinnest.',
    ),
    (
        'Select your seat',
        'Filter by category, quantity and price. Check the section note on each listing, particularly for neutral venue matches where supporter allocations are separated.',
    ),
    (
        'Review your order at checkout',
        'Confirm the quantity, category, delivery method and the total including fees before proceeding. Seats are only guaranteed together when they are listed together.',
    ),
    (
        'Complete payment',
        '1BoxOffice has operated as a verified marketplace since 2006, with encrypted checkout and a 150% money-back guarantee applied to every order.',
    ),
    (
        'Track your order',
        'Use track order to follow delivery through to arrival. This matters more for tournaments than for league football because allocations are confirmed later in the cycle.',
    ),
]

VALUE_BODY = 'Finding Better-Value Seats for Knockout Ties'
VALUE_BULLETS = [
    'Buy the first leg rather than the second. Second legs carry the decisive result and price accordingly, so the same category costs less in the opening match.',
    'Target upper tier central over lower tier wide at the same price point. The view of the full pitch is better and the category is usually one band lower.',
    'Consider early rounds of domestic cups. A third round tie at a Premier League ground is the lowest-priced route into that stadium all season.',
    'Watch the window immediately after a draw. Supply peaks in the first forty-eight hours as club allocations are confirmed, then tightens.',
    'For a four-team super cup staged abroad, price the semi-final rather than the final. Both are played at the same venue within days.',
]

INTERNATIONAL_BODY = (
    'International buyers face two constraints that domestic buyers do not: delivery timing and fixture movement. Digital '
    'transfer solves most of the first problem, because a mobile ticket can be sent to a phone anywhere in the world, but the '
    'transfer window is set by the seller\'s original allocation rather than by your travel dates. Where a listing offers instant '
    'or electronic delivery, that is the safer choice when travelling.\n\n'
    'Fixture movement is the larger risk. Kick-off times for European ties and domestic cup rounds are confirmed later than '
    'league fixtures, and broadcast selection can move a match by a day. Book flexible travel where the fixture date is not yet '
    'fixed, and treat any published time more than six weeks out as provisional. For matches at a neutral venue, check the host '
    'city before booking accommodation, since super cups and some finals are staged outside the country of either competing club.'
)

TOURNAMENT_FAQS = [
    (
        'Which football tournament is going on now?',
        'European club qualifying and the domestic super cups run through July and August, the major leagues start across mid to late August and the three UEFA club competitions begin their league phases in September and October. Between January and July the calendar switches to knockout football and, in most years, a major national team tournament.',
    ),
    (
        'When is the next major football tournament?',
        'The AFC Asian Cup in Saudi Arabia is the next major national team tournament, running from 7 January to 5 February 2027. The Africa Cup of Nations follows from 19 June to 17 July 2027 and Euro 2028 from 9 June to 9 July 2028.',
    ),
    (
        'What are the biggest upcoming football tournaments to buy tickets for?',
        'Euro 2028 across England, Scotland, Wales and the Republic of Ireland is the largest tournament reaching the market for buyers based in Britain and Ireland, with around three million tickets expected. The 2030 World Cup in Morocco, Spain and Portugal follows two years later.',
    ),
    (
        'Can you buy football cup tickets without a club membership?',
        'Yes. Club membership schemes control the initial sale, not the resale market, so a marketplace listing is available to any buyer. This matters most for domestic cup ties and European knockout rounds, where clubs restrict early sales to members and season ticket holders.',
    ),
    (
        'What is the best price comparison for football tournament tickets?',
        'Compare on category and section rather than on headline price alone, because a Category 2 seat at one venue may sit where a Category 1 seat sits at another. Check the delivery method and the total including fees before comparing two listings.',
    ),
    (
        'Which international football tournaments are held in Europe?',
        'The European Championship, the Nations League and the three UEFA club competitions are the main international football tournaments staged in Europe. Euro 2028 runs across nine stadiums in eight cities, and the Nations League Finals are played from 9 to 13 June 2027.',
    ),
    (
        'How much do tournament tickets cost?',
        'Typical resale ranges run from around £45 for upper tier group stage seats to £800 or more for Category 1 seats at a final. Hospitality packages start higher again, generally from £650 per person.',
    ),
    (
        'When do tickets for a tournament final go on sale?',
        'Hospitality packages are released first, often months ahead. General seating reaches the resale market once the two finalists are known, which for the Champions League is early May and for the FA Cup is mid-April.',
    ),
    (
        'What is the difference between Category 1 and Category 4 tickets?',
        'Category 1 is the highest price band and Category 4 the lowest, but the numbers describe price rather than a fixed physical location. Each organiser maps its own categories onto the stadium being used, so check the section on the listing.',
    ),
    (
        'Can international fans buy tickets for tournament matches?',
        'Yes. Digital transfer and electronic delivery allow tickets to reach a phone anywhere, which removes the address problem that used to affect overseas buyers. Choose instant or electronic delivery where a listing offers it.',
    ),
    (
        'Where do away supporters sit at a neutral venue final?',
        'Each finalist is allocated one end of the ground, with the longside sections between them carrying the mixed and neutral allocation. Buying into the opposing end while wearing club colours can result in refused entry or relocation by stewards.',
    ),
    (
        'Are hospitality tickets available for knockout ties?',
        'Hospitality is available for most knockout rounds and is usually released earlier than general seating. It is the most reliable route into a final that does not depend on a club ballot, though packages are priced per person and rarely refundable.',
    ),
    (
        'How are tournament tickets delivered?',
        'Mobile transfer and electronic tickets are the most common methods, with collection near the venue and courier delivery still used for some competitions. The listing states which method applies before you complete the order.',
    ),
    (
        'Is instant delivery available for tournament matches?',
        'Instant delivery is available on many listings and is the safest option for anyone travelling to a match. Late allocation ties sometimes release closer to kick-off, so check the stated delivery timing rather than assuming it matches a league fixture.',
    ),
    (
        'When is the best time to buy tickets for a knockout tie?',
        'The first forty-eight hours after a draw generally offer the widest supply, because club allocations are confirmed at that point and listings peak. Waiting past that window usually means fewer seats at higher prices.',
    ),
    (
        'What happens if a fixture date or kick-off time changes?',
        'Kick-off times for European ties and domestic cup rounds are confirmed later than league fixtures and broadcast selection can move a match by a day. Treat any time published more than six weeks ahead as provisional and book flexible travel where possible.',
    ),
    (
        'Can you buy seats together for a tournament match?',
        'Seats are guaranteed together only when they appear in a single listing, so buy the full quantity in one order. Splitting a party across two separate listings usually splits the seating as well.',
    ),
    (
        'What identification is needed to enter a tournament match?',
        'Bring photo identification matching the booking name. A growing number of tournament venues check identification at the turnstile as well as at the ticket check, and hospitality entry almost always requires it.',
    ),
    (
        'What is the bag policy at tournament venues?',
        'Most tournament venues restrict bags to a small size limit, typically around A4, and many operate a no-bag policy for showpiece matches. Check the venue rules before travelling, since there is often no storage facility nearby.',
    ),
    (
        'Are there age restrictions for children at tournament matches?',
        'Age rules vary by competition and venue rather than following a single standard. Most grounds require a ticket for any child occupying a seat, and some restrict infants in arms in specific sections.',
    ),
]

DATA_SOURCE_NOTE = (
    'Data sourced from Premier League, La Liga, Lega Serie A, Ligue de Football Professionnel, Deutsche Fussball Liga, '
    'UEFA, the Asian Football Confederation, the Confederation of African Football and the Football Association published '
    'fixture releases and competition regulations for the 2026/27 season.'
)
