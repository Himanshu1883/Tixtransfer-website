from cms.api.analytics import AnalyticsConfigurationView
from cms.indexnow import key_file
from cms.api.sitemap_views import CmsSitemapXmlView
from cms.website_files import robots_txt
from cms.api.desktop_standings import DesktopStandingsUploadView
from cms.api.league_standings import LeagueStandingsView
from cms.api.live_modules import LiveModulesView
from cms.api.routing import RoutingRulesView
from cms.api.redirects import RedirectUrlsView
from cms.api.resolve import CmsResolveSlugView
from cms.api.inventory_snapshots import InventorySummaryView
from api.views.account import VerifyAccountEmailView, PaymentMethodSetupView, PaymentMethodDetailView, MyAccountView, ProfileView, OrdersView, OrderDetailView, PasswordView, PaymentMethodsView
from listings import views as listing_views
from cms.api.cities import CmsCityDetailView
from cms.api.countries import CmsCountryDetailView
from cms.api.music_categories import MusicShowCategoriesView
from cms.api.venues import CmsVenueDetailView
from django.urls import path
from cms.api.media import PageMediaView
from cms.api.not_found import StorefrontNotFoundView
from cms.api.seo_views import CmsSeoPageView, CmsSeoSiteView, CmsSitemapView

from cms.api.blog_posts import CmsBlogAuthorView, CmsBlogPostDetailView, CmsBlogPostsView
from cms.api.views import (
    CmsArtistDetailView,
    CmsArtistsView,
    CmsTeamDetailView,
    CmsTournamentDetailView,
    CmsPerformerDetailView,
    CmsAuthModalView,
    CmsAuthView,
    CmsEventDetailView,
    CmsEventsView,
    CmsFooterView,
    CmsLayoutView,
    CmsFootballTeamsView,
    CmsTeamsBrowseView,
    CmsFootballTicketsView,
    CmsFootballTournamentsView,
    CmsTournamentsBrowseView,
    CmsCitiesDirectoryView,
    CmsCountriesDirectoryView,
    CmsMoreTicketsView,
    CmsVenuesDirectoryView,
    CmsMusicShowTicketsView,
    CmsSportsTicketsView,
    CmsSportsCategoriesView,
    CmsSportsCategoryDetailView,
    CmsHomepageView,
    CmsPopularTournamentsView,
    CmsFootballCompetitionsView,
    CmsPopularTeamsView,
    CmsMediaAssetView,
    CmsLocalesView,
    CmsCurrenciesView,
    CmsTrustpilotView,
    CmsNavigationView,
    CmsPageDetailView,
    CmsRequestTicketView,
)

urlpatterns = [
    path("analytics/", AnalyticsConfigurationView.as_view(), name="cms-analytics"),
    path('seo/indexnow-key.txt', key_file, name='indexnow-key'),
    path('seo/robots.txt', robots_txt, name='cms-robots-txt'),
    path('diagnostics/not-found/', StorefrontNotFoundView.as_view(), name='cms-report-not-found'),
    path('league-standings/upload/', DesktopStandingsUploadView.as_view(), name='cms-league-standings-upload'),
    path('league-standings/', LeagueStandingsView.as_view(), name='cms-league-standings'),
    path('live-modules/', LiveModulesView.as_view(), name='cms-live-modules'),
    path('seo/routing/', RoutingRulesView.as_view(), name='cms-seo-routing'),
    path('redirect-urls/', RedirectUrlsView.as_view(), name='cms-redirect-urls'),
    path('inventory-summaries/', InventorySummaryView.as_view(), name='cms-inventory-summaries'),
    path('my-account/verify-email/', VerifyAccountEmailView.as_view(), name='cms-account-verify-email'),
    path('my-account/', MyAccountView.as_view(), name='cms-my-account'),
    path('my-account/profile/', ProfileView.as_view(), name='cms-account-profile'),
    path('my-account/orders/', OrdersView.as_view(), name='cms-account-orders'),
    path('my-account/orders/<str:booking_no>/', OrderDetailView.as_view(), name='cms-account-order'),
    path('my-account/password/', PasswordView.as_view(), name='cms-account-password'),
    path('my-account/payment-methods/setup/', PaymentMethodSetupView.as_view(), name='cms-account-card-setup'),
    path('my-account/payment-methods/<str:method_id>/', PaymentMethodDetailView.as_view(), name='cms-account-card-detail'),
    path('my-account/payment-methods/', PaymentMethodsView.as_view(), name='cms-account-payment-methods'),
    path('my-account/listings/', listing_views.ListingsView.as_view(), name='cms-account-listings'),
    path('my-account/listings/events/', listing_views.ListingEventSearchView.as_view(), name='cms-account-listing-events'),
    path('my-account/listings/events/<str:event_id>/options/', listing_views.ListingEventOptionsView.as_view(),
         name='cms-account-listing-event-options'),
    path('my-account/listings/<uuid:pk>/', listing_views.ListingDetailView.as_view(), name='cms-account-listing'),
    path('my-account/listings/<uuid:pk>/withdraw/', listing_views.ListingWithdrawView.as_view(),
         name='cms-account-listing-withdraw'),
    path('my-account/listings/<uuid:pk>/files/', listing_views.ListingFilesView.as_view(), name='cms-account-listing-files'),
    path('my-account/listings/<uuid:pk>/files/<int:file_id>/', listing_views.ListingFileDetailView.as_view(),
         name='cms-account-listing-file'),
    path('my-account/listings/cards/', listing_views.ListingCardsView.as_view(), name='cms-account-listing-cards'),
    path('listings/', listing_views.PublicEventListingsView.as_view(), name='cms-public-listings'),
    path('music-show-categories/', MusicShowCategoriesView.as_view()),
    path('music-show-categories/<slug:slug>/', MusicShowCategoriesView.as_view()),
    path('seo/page/', CmsSeoPageView.as_view(), name='cms-seo-page'),
    path('sitemap.xml', CmsSitemapXmlView.as_view(), name='cms-sitemap-xml'),
    path('sitemap/<str:name>/<str:group>.xml', CmsSitemapXmlView.as_view(), name='cms-sitemap-group-xml'),
    path('sitemap/<str:name>.xml', CmsSitemapXmlView.as_view(), name='cms-sitemap-language-xml'),
    path('sitemap/', CmsSitemapView.as_view(), name='cms-sitemap'),
    path('seo/site/', CmsSeoSiteView.as_view(), name='cms-seo-site'),
    path('locales/', CmsLocalesView.as_view(), name='cms-locales'),
    path('layout/', CmsLayoutView.as_view(), name='cms-layout'),
    path('layout', CmsLayoutView.as_view()),
    path('navigation/', CmsNavigationView.as_view(), name='cms-navigation'),
    path('currencies/', CmsCurrenciesView.as_view(), name='cms-currencies'),
    path('trustpilot/', CmsTrustpilotView.as_view(), name='cms-trustpilot'),
    path('footer/', CmsFooterView.as_view(), name='cms-footer'),
    path('resolve/<str:slug>/', CmsResolveSlugView.as_view(), name='cms-resolve-slug'),
    path('homepage/', CmsHomepageView.as_view(), name='cms-homepage'),
    path('popular-tournaments/', CmsPopularTournamentsView.as_view(), name='cms-popular-tournaments'),
    path('football-competitions/', CmsFootballCompetitionsView.as_view(), name='cms-football-competitions'),
    path('popular-teams/', CmsPopularTeamsView.as_view(), name='cms-popular-teams'),
    path('media/<uuid:pk>/', CmsMediaAssetView.as_view(), name='cms-media-asset'),
    path('media/page/', PageMediaView.as_view(), name='cms-page-media'),
    path('football-tickets/', CmsFootballTicketsView.as_view(), name='cms-football-tickets'),
    path('football-teams/', CmsFootballTeamsView.as_view(), name='cms-football-teams'),
    path('teams/', CmsTeamsBrowseView.as_view(), name='cms-teams-browse'),
    path('football-teams/<slug:slug>/', CmsTeamDetailView.as_view(), name='cms-football-team-detail'),
    path('football-tournaments/', CmsFootballTournamentsView.as_view(), name='cms-football-tournaments'),
    path('tournaments/', CmsTournamentsBrowseView.as_view(), name='cms-tournaments-browse'),
    path(
        'football-tournaments/<str:slug>/',
        CmsTournamentDetailView.as_view(),
        name='cms-football-tournament-detail',
    ),
    path('artists/', CmsArtistsView.as_view(), name='cms-artists'),
    path('artists/<slug:slug>/', CmsArtistDetailView.as_view(), name='cms-artist-detail'),
    path('teams/<slug:slug>/', CmsTeamDetailView.as_view(), name='cms-team-detail'),
    path('performers/<slug:slug>/', CmsPerformerDetailView.as_view(), name='cms-performer-detail'),
    path('tournaments/<str:slug>/', CmsTournamentDetailView.as_view(), name='cms-tournament-detail'),
    path('music-show-tickets/', CmsMusicShowTicketsView.as_view(), name='cms-music-show-tickets'),
    path('sports-tickets/', CmsSportsTicketsView.as_view(), name='cms-sports-tickets'),
    path('sports-categories/', CmsSportsCategoriesView.as_view(), name='cms-sports-categories'),
    path(
        'sports-categories/<slug:slug>/',
        CmsSportsCategoryDetailView.as_view(),
        name='cms-sports-category-detail',
    ),
    path('more-tickets/', CmsMoreTicketsView.as_view(), name='cms-more-tickets'),
    path('venues/<slug:slug>/seating-plan/', CmsVenueDetailView.as_view(), {'seating': True}, name='cms-venue-seating-plan'),
    path('venues/<slug:slug>/', CmsVenueDetailView.as_view(), name='cms-venue-detail'),
    path('venues/', CmsVenuesDirectoryView.as_view(), name='cms-venues'),
    path('cities/<slug:slug>/', CmsCityDetailView.as_view(), name='cms-city-detail'),
    path('cities/', CmsCitiesDirectoryView.as_view(), name='cms-cities'),
    path('countries/<slug:slug>/', CmsCountryDetailView.as_view(), name='cms-country-detail'),
    path('countries/', CmsCountriesDirectoryView.as_view(), name='cms-countries'),
    path('events/', CmsEventsView.as_view(), name='cms-events'),
    path('events/<slug:slug>/', CmsEventDetailView.as_view(), name='cms-event-detail'),
    path('request-ticket/', CmsRequestTicketView.as_view(), name='cms-request-ticket'),
    path('auth/', CmsAuthView.as_view(), name='cms-auth'),
    path('auth/<slug:key>/', CmsAuthModalView.as_view(), name='cms-auth-modal'),
    path('pages/<slug:slug>/', CmsPageDetailView.as_view(), name='cms-page-detail'),
    path('blog/posts/', CmsBlogPostsView.as_view(), name='cms-blog-posts'),
    path('blog/posts/<slug:slug>/', CmsBlogPostDetailView.as_view(), name='cms-blog-post-detail'),
    path('blog/authors/<slug:slug>/', CmsBlogAuthorView.as_view(), name='cms-blog-author'),
]


# These pages use the same publication, localization and serialization as /pages/<slug>/.
from cms.content.company_pages import COMPANY_PAGE_SLUGS

urlpatterns += [
    path(f'{slug}/', CmsPageDetailView.as_view(), {'slug': slug}, name=f'cms-{slug}')
    for slug in COMPANY_PAGE_SLUGS
]
urlpatterns += [
    path('faq/', CmsPageDetailView.as_view(), {'slug': 'faqs'}, name='cms-faq'),
    path('sell-your-tickets/', CmsPageDetailView.as_view(), {'slug': 'sell-tickets'}, name='cms-sell-your-tickets'),
]
