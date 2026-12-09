from dashboard.storefront_settings import storefront_settings
from dashboard.cms.analytics_views import analytics_settings
from dashboard.contact_enquiries import contact_enquiries
from dashboard.cms.meta_bulk import meta_bulk
from dashboard.cms.seo_integrations_views import seo_integrations
from dashboard.cms.indexnow_views import indexnow
from dashboard.cms.seo_reports_views import seo_reports
from dashboard.cms.sitemap_views import sitemap_workspace
from dashboard.cms.seo_overview import seo_overview
from dashboard.cms.league_standings import league_standings
from dashboard.cms.homepage_heroes import homepage_heroes
from dashboard.cms.translation_settings import translation_settings
from dashboard import audit
from dashboard.cms.bilingual_views import bilingual_editor
from dashboard.cms.search_console_views import search_console
from dashboard.cms.release_views import release_readiness
from dashboard.cms.live_content_views import live_content
from dashboard.cms import editorial_views
from dashboard.cms.venue_pages import venue_cms_pages
from dashboard.cms.place_pages import city_cms_pages, country_cms_pages
from dashboard.cms.team_urls import team_url_suffix_editor
from django.urls import path
from django.views.generic import RedirectView

from dashboard.cms import item_actions as cms_item_actions
from dashboard.cms import media_views as cms_media_views
from dashboard.cms.not_found_views import not_found_urls
from dashboard.cms.redirect_views import url_redirects, url_redirect_edit
from dashboard.cms.breadcrumb_views import breadcrumb_manager, breadcrumb_edit
from dashboard.cms.arabic_panel import arabic_save
from dashboard.cms import more_tickets_workspace as cms_more_tickets
from dashboard.cms import views as cms_views
from dashboard import settings_views, views, customers, catalog_config, sellers, emails, email_templates
from dashboard import listings as customer_listings
from dashboard.cms import seo_manager, participant_directory
from dashboard.cms.website_files import website_files

app_name = 'dashboard'

from dashboard.cms.link_views import internal_links
from dashboard.cms.bulk_views import bulk_content

from dashboard.cms.lifecycle_views import lifecycle_workspace, editions_workspace

from dashboard.cms.job_views import bulk_jobs

from dashboard.cms.trust_views import trust_content

from dashboard.storefront_homepage import homepage_sections

urlpatterns = [
    path('storefront/settings/', storefront_settings, name='storefront-settings'),
    path('storefront/homepage/', homepage_sections, name='storefront-homepage'),
    path("settings/analytics/", analytics_settings, name="analytics-settings"),
    path('contact-enquiries/', contact_enquiries, name='contact-enquiries'),
    path('settings/storefront-cache/reset/', settings_views.reset_storefront_cache, name='reset-storefront-cache'),
    path('cms/sitemaps/', sitemap_workspace, name='sitemap-workspace'),
    path('cms/404-urls/', not_found_urls, name='not-found-urls'),
    path('cms/url-redirects/', url_redirects, name='url-redirects'),
    path('cms/breadcrumbs/', breadcrumb_manager, name='breadcrumb-manager'),
    path('cms/breadcrumbs/<str:kind>/<str:key>/edit/', breadcrumb_edit, name='breadcrumb-edit'),
    path('cms/url-redirects/add/', url_redirect_edit, name='url-redirect-add'),
    path('cms/url-redirects/<int:pk>/edit/', url_redirect_edit, name='url-redirect-edit'),
    path('cms/homepage/hero/<int:pk>/heroes/', homepage_heroes, name='cms-homepage-heroes'),
    path('cms/league-standings/', league_standings, name='league-standings'),
    path('cms/translation-settings/', translation_settings, name='translation-settings'),
    path('cms/trust-content/', trust_content, name='trust-content'),
    path('cms/publishing-jobs/', bulk_jobs, name='publishing-jobs'),
    path('cms/lifecycle/', lifecycle_workspace, name='event-lifecycle'),
    path('cms/editions/', editions_workspace, name='competition-editions'),
    path('audit-logs/', audit.audit_logs, name='audit-logs'),
    path('audit-logs/<str:kind>/<int:pk>/', audit.audit_log_detail, name='audit-log-detail'),
    path('cms/translations/', bilingual_editor, name='cms-bilingual'),
    path('cms/arabic-save/', arabic_save, name='arabic-save'),
    path('seller-applications/', sellers.seller_applications, name='seller-applications'),
    path('seller-applications/<int:pk>/', sellers.seller_application_detail, name='seller-application-detail'),
    path('emails/', emails.email_list, name='emails'),
    path('emails/overview/', email_templates.overview, name='emails-overview'),
    path('emails/failed/', emails.email_list, {'failed_only': True}, name='emails-failed'),
    path('emails/templates/', email_templates.template_list, name='email-templates'),
    path('emails/templates/<str:key>/', email_templates.template_edit, name='email-template'),
    path('emails/templates/<str:key>/preview/', email_templates.template_preview, name='email-template-preview'),
    path('emails/<int:pk>/', emails.email_detail, name='email-detail'),
    path('listings/', customer_listings.listing_list, name='listings'),
    path('listings/options/', customer_listings.listing_options, name='listing-options'),
    path('listings/options/new/', customer_listings.listing_option_edit, name='listing-option-add'),
    path('listings/options/<int:pk>/', customer_listings.listing_option_edit, name='listing-option-edit'),
    path('listings/<uuid:pk>/', customer_listings.listing_detail, name='listing-detail'),
    path('listings/<uuid:pk>/files/<int:file_id>/', customer_listings.listing_file, name='listing-file'),
    path('cms/bulk-content/', bulk_content, name='bulk-content'),
    path('cms/internal-links/', internal_links, name='internal-links'),
    path('cms/seo/integrations/', seo_integrations, name='seo-integrations'),
    path('cms/seo/indexnow/', indexnow, name='indexnow'),
    path('cms/seo/reports/', seo_reports, name='seo-reports'),
    path('cms/search-console/', search_console, name='search-console'),
    path('cms/release-readiness/', release_readiness, name='release-readiness'),
    path('cms/live-content/', live_content, name='live-content'),
    path('config/', catalog_config.catalog_config, name='catalog-config'),
    path('config/sync-status/', catalog_config.catalog_status, name='catalog-sync-status'),
    path('cms/editorial/', editorial_views.editorial_workspace, name='editorial-workspace'),
    path('cms/seo/files/', website_files, name='seo-files'),
    path('seo/meta-bulk-import/', meta_bulk, name='meta-bulk'),
    path('seo/', seo_overview, name='seo-overview'),
    path('cms/seo/', seo_manager.seo_manager, name='seo-manager'),
    path('cms/seo/new/', seo_manager.seo_route_add, name='seo-route-add'),
    path('cms/seo/<int:pk>/', seo_manager.page_seo_settings, name='page-seo-settings'),
    path('cms/company-pages/new/', cms_views.company_page_add, name='company-page-add'),
    path('cms/company-pages/', cms_views.company_pages, name='company-pages'),
    path('cms/company-pages/<slug:slug>/settings/', cms_views.company_page_settings, name='company-page-settings'),
    path('cms/company-pages/<slug:slug>/', cms_views.company_page_editor, name='company-page-editor'),
    path('cms/common-sections/', cms_views.common_sections, name='common-sections'),
    path('cms/sections/<int:pk>/save-common/', cms_views.save_common_section, name='save-common-section'),
    path('cms/pages/<int:page_pk>/sections/import/', cms_views.section_library_picker, name='section-library-picker'),
    path('cms/nav-items/<int:pk>/sports-navigation/', cms_views.sports_navigation_edit, name='cms-sports-navigation-edit'),
    path('', RedirectView.as_view(pattern_name='dashboard:home', permanent=False)),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_home, name='home'),
    path('customers/', customers.customer_list, name='customers'),
    path('customers/<int:pk>/', customers.customer_detail, name='customer-detail'),
    path('orders/', views.order_list, name='orders'),
    path('orders/<int:pk>/', views.order_detail, name='order-detail'),
    path('orders/<int:pk>/files/<int:file_id>/', views.order_file, name='order-file'),
    path('categories/', views.category_list, name='categories'),
    path('categories/<int:pk>/', views.category_detail, name='category-detail'),
    path('categories/<int:pk>/edit/', views.category_edit, name='category-edit'),
    path('tournaments/', views.tournament_list, name='tournaments'),
    path('tournaments/<str:pk>/', views.tournament_detail, name='tournament-detail'),
    path('tournaments/<str:pk>/edit/', views.tournament_edit, name='tournament-edit'),
    path('events/', views.event_list, name='events'),
    path('events/default-images/', views.event_default_images, name='event-default-images'),
    path('events/add/', views.event_add, name='event-add'),
    path('events/<str:pk>/', views.event_detail, name='event-detail'),
    path('events/<str:pk>/edit/', views.event_edit, name='event-edit'),
    path('events/<str:pk>/delete/', views.event_delete, name='event-delete'),
    path('events/<str:pk>/cms/', cms_views.event_cms_page, name='event-cms-page'),
    path('venues/', views.venue_list, name='venues'),
    path('venues/<str:pk>/edit/', views.venue_edit, name='venue-edit'),
    path('cities/', views.city_list, name='cities'),
    path('cities/add/', views.city_edit, name='city-add'),
    path('cities/<int:pk>/edit/', views.city_edit, name='city-edit'),
    path('countries/', views.country_list, name='countries'),
    path('countries/add/', views.country_edit, name='country-add'),
    path('countries/<int:pk>/edit/', views.country_edit, name='country-edit'),
    path('performers/', views.performer_list, name='performers'),
    path('performers/<str:pk>/edit/', views.performer_edit, name='performer-edit'),
    path('users/', views.user_list, name='users'),
    path('users/<int:pk>/edit/', views.user_edit, name='user-edit'),
    path('users/<int:pk>/delete/', views.user_delete, name='user-delete'),
    path('backend-users/', views.backend_user_list, name='backend-users'),
    path('backend-users/add/', views.backend_user_add, name='backend-user-add'),
    path('backend-users/<int:pk>/edit/', views.backend_user_edit, name='backend-user-edit'),
    path('backend-users/<int:pk>/delete/', views.backend_user_delete, name='backend-user-delete'),
    path('topbar/', cms_views.topbar_editor, name='topbar'),
    path('menu-order/', cms_views.menu_order, name='menu-order'),
    path('footer/', cms_views.footer_editor, name='footer'),
    path('1boxoffice/', cms_views.homepage_editor, name='homepage'),
    path('popular-tournaments/', cms_views.popular_tournaments_manager, name='popular-tournaments'),
    path(
        'popular-tournaments/save/',
        cms_views.popular_tournaments_save,
        name='popular-tournaments-save',
    ),
    path(
        'popular-tournaments/remove/',
        cms_views.popular_tournaments_remove,
        name='popular-tournaments-remove',
    ),
    path(
        'popular-tournaments/add/',
        cms_views.popular_tournaments_add,
        name='popular-tournaments-add',
    ),
    path('popular-teams/', cms_views.popular_teams_manager, name='popular-teams'),
    path(
        'cms/pages/<int:page_pk>/sections/reorder/',
        cms_views.cms_page_sections_reorder,
        name='cms-page-sections-reorder',
    ),
    path(
        'cms/sections/<int:pk>/toggle-visibility/',
        cms_views.cms_section_toggle_visibility,
        name='cms-section-toggle',
    ),
    path(
        'cms/homepage/sections/reorder/',
        cms_views.homepage_sections_reorder,
        name='cms-homepage-sections-reorder',
    ),
    path(
        'cms/homepage/sections/<int:pk>/toggle-visibility/',
        cms_views.homepage_section_toggle_visibility,
        name='cms-homepage-section-toggle',
    ),
    path('football-tickets/', cms_views.football_tickets_editor, name='football-tickets'),
    path('football-tickets/settings/', cms_views.football_tickets_page_settings, name='football-tickets-settings'),
    path('music-show-tickets/', cms_views.music_show_tickets_editor, name='music-show-tickets'),
    path('music-show-tickets/settings/', cms_views.music_show_tickets_page_settings, name='music-show-tickets-settings'),
    path('sports-tickets/', cms_views.sports_tickets_editor, name='sports-tickets'),
    path('sports-tickets/settings/', cms_views.sports_tickets_page_settings, name='sports-tickets-settings'),
    path('more-tickets/', cms_views.more_tickets_editor, name='more-tickets'),
    path('more-tickets/settings/', cms_views.more_tickets_page_settings, name='more-tickets-settings'),
    path('more-tickets/workspace/hub/', cms_more_tickets.hub_editor, name='more-tickets-hub'),
    path('more-tickets/workspace/hub/settings/', cms_more_tickets.hub_settings, name='more-tickets-hub-settings'),
    path('more-tickets/workspace/venues/', cms_more_tickets.venues_editor, name='more-tickets-venues'),
    path('more-tickets/workspace/venues/settings/', cms_more_tickets.venues_settings, name='more-tickets-venues-settings'),
    path('more-tickets/workspace/cities/', cms_more_tickets.cities_editor, name='more-tickets-cities'),
    path('more-tickets/workspace/cities/settings/', cms_more_tickets.cities_settings, name='more-tickets-cities-settings'),
    path('more-tickets/workspace/countries/', cms_more_tickets.countries_editor, name='more-tickets-countries'),
    path('more-tickets/workspace/countries/settings/', cms_more_tickets.countries_settings, name='more-tickets-countries-settings'),
    # Dedicated editorial workspace; older bookmarks remain supported below.
    path('blog/', cms_more_tickets.blog_post_list, name='blog-posts'),
    path('blog/new/', cms_more_tickets.blog_post_edit, name='blog-post-add'),
    path('blog/layout/', cms_more_tickets.company_page_editor, {'slug': 'blog'}, name='blog-layout'),
    path('blog/settings/', cms_more_tickets.company_page_settings, {'slug': 'blog'}, name='blog-settings'),
    path('blog/<uuid:pk>/', cms_more_tickets.blog_post_edit, name='blog-post-edit'),
    path('blog/<uuid:pk>/delete/', cms_more_tickets.blog_post_delete, name='blog-post-delete'),
    path(
        'more-tickets/workspace/pages/blog/posts/',
        cms_more_tickets.blog_post_list,
        name='more-tickets-blog-posts',
    ),
    path(
        'more-tickets/workspace/pages/blog/posts/add/',
        cms_more_tickets.blog_post_edit,
        name='more-tickets-blog-post-add',
    ),
    path(
        'more-tickets/workspace/pages/blog/posts/<uuid:pk>/',
        cms_more_tickets.blog_post_edit,
        name='more-tickets-blog-post-edit',
    ),
    path(
        'more-tickets/workspace/pages/blog/posts/<uuid:pk>/delete/',
        cms_more_tickets.blog_post_delete,
        name='more-tickets-blog-post-delete',
    ),
    path(
        'more-tickets/workspace/pages/<slug:slug>/',
        cms_more_tickets.company_page_editor,
        name='more-tickets-page-editor',
    ),
    path(
        'more-tickets/workspace/pages/<slug:slug>/settings/',
        cms_more_tickets.company_page_settings,
        name='more-tickets-page-settings',
    ),
    path('football-teams/', cms_views.football_teams_editor, name='football-teams'),
    path('football-teams/settings/', cms_views.football_teams_page_settings, name='football-teams-settings'),
    path('football-tournaments/', cms_views.football_tournaments_directory_editor, name='football-tournaments'),
    path(
        'football-tournaments/settings/',
        cms_views.football_tournaments_directory_settings,
        name='football-tournaments-settings',
    ),
    path('artists-directory/', cms_views.artists_directory_editor, name='artists-directory'),
    path('artists-directory/settings/', cms_views.artists_directory_settings, name='artists-directory-settings'),
    path('venue-pages/', venue_cms_pages, name='venue-pages'),
    path('city-pages/', city_cms_pages, name='city-pages'),
    path('country-pages/', country_cms_pages, name='country-pages'),
    path('venues-page/', cms_views.venues_directory_editor, name='venues-page'),
    path('venues-page/settings/', cms_views.venues_directory_settings, name='venues-page-settings'),
    path('cities-page/', cms_views.cities_directory_editor, name='cities-page'),
    path('cities-page/settings/', cms_views.cities_directory_settings, name='cities-page-settings'),
    path('countries-page/', cms_views.countries_directory_editor, name='countries-page'),
    path('countries-page/settings/', cms_views.countries_directory_settings, name='countries-page-settings'),
    path('cms/entity-pages/create-participant/', participant_directory.create_participant_page, name='create-participant-page'),
    path('cms/entity-pages/', cms_views.entity_pages, name='entity-pages'),
    path('cms/entity-pages/sync-artists/', cms_views.sync_artist_cms_pages, name='sync-artist-cms-pages'),
    path('event-pages/', cms_views.event_cms_pages, name='event-pages'),
    path('event-pages/sync/', cms_views.sync_event_cms_pages, name='sync-event-cms-pages'),
    path('tournament-pages/', cms_views.tournament_cms_pages, name='tournament-pages'),
    path('music-category-pages/', cms_views.music_category_pages, name='music-category-pages'),
    path('music-category-pages/sync/', cms_views.sync_music_category_pages, name='sync-music-category-pages'),
    path('music-tournament-pages/', cms_views.music_tournament_pages, name='music-tournament-pages'),
    path('sports-category-pages/', cms_views.sports_category_pages, name='sports-category-pages'),
    path('sports-category-pages/sync/', cms_views.sync_sports_category_pages, name='sync-sports-category-pages'),
    path('tournament-pages/sync/', cms_views.sync_tournament_cms_pages, name='sync-tournament-cms-pages'),
    path('tournaments/<str:pk>/cms/', cms_views.tournament_cms_page, name='tournament-cms-page'),
    path('team-pages/urls/', team_url_suffix_editor, name='team-url-suffixes'),
    path('team-pages/', cms_views.team_cms_pages, name='team-pages'),
    path('team-pages/sync/', cms_views.sync_team_cms_pages, name='sync-team-cms-pages'),
    path('teams/<str:pk>/cms/', cms_views.team_cms_page, name='team-cms-page'),
    path('cms/api-map/', cms_views.cms_api_index, name='cms-api-map'),
    path('cms/entity-pages/sync-events/', cms_views.sync_event_cms_pages, name='sync-event-cms-pages-legacy'),
    path('cms/entity-pages/<slug:slug>/', cms_views.entity_page_editor, name='entity-page-editor'),
    path(
        'cms/entity-pages/<slug:slug>/settings/',
        cms_views.entity_detail_page_settings,
        name='entity-detail-page-settings',
    ),
    path(
        'cms/entity-pages/<slug:slug>/reload-copy/',
        cms_views.entity_page_reload_copy,
        name='entity-page-reload-copy',
    ),
    path(
        'cms/entity-pages/<slug:slug>/reset-sections/',
        cms_views.entity_page_reset_sections,
        name='entity-page-reset-sections',
    ),
    path('request-ticket/', cms_views.request_ticket_editor, name='request-ticket'),
    path('request-ticket/settings/', cms_views.request_ticket_page_settings, name='request-ticket-settings'),
    path('cms/media/', cms_media_views.media_library, name='cms-media'),
    path('cms/media/upload/', cms_media_views.media_upload, name='cms-media-upload'),
    path('cms/media/<uuid:pk>/edit/', cms_media_views.media_edit, name='cms-media-edit'),
    path('site-locales/', cms_views.site_locales, name='site-locales'),
    path('site-locales/add/', cms_views.site_locale_edit, name='site-locale-add'),
    path('site-locales/<int:pk>/edit/', cms_views.site_locale_edit, name='site-locale-edit'),
    path('site-locales/<int:pk>/delete/', cms_views.site_locale_delete, name='site-locale-delete'),
    path('auth/', cms_views.auth_editor, name='auth'),
    path('cms/auth/sections/<int:pk>/edit/', cms_views.auth_section_edit, name='cms-auth-section-edit'),
    path('cms/pages/<str:page_type>/settings/', cms_views.page_settings, name='cms-page-settings'),
    path('cms/menus/add/', cms_views.menu_edit, name='cms-menu-add'),
    path('cms/menus/<int:pk>/edit/', cms_views.menu_edit, name='cms-menu-edit'),
    path('cms/menus/<int:pk>/delete/', cms_views.menu_delete, name='cms-menu-delete'),
    path('cms/menus/<int:pk>/move/', cms_views.menu_move, name='cms-menu-move'),
    path('cms/nav-items/add/', cms_views.nav_item_edit, name='cms-nav-item-add'),
    path('cms/nav-items/<int:pk>/edit/', cms_views.nav_item_edit, name='cms-nav-item-edit'),
    path('cms/nav-items/<int:pk>/delete/', cms_views.nav_item_delete, name='cms-nav-item-delete'),
    path('cms/nav-items/<int:pk>/move/', cms_views.nav_item_move, name='cms-nav-item-move'),
    path('cms/nav-items/<int:pk>/visibility/', cms_views.nav_item_visibility, name='cms-nav-item-visibility'),
    path('cms/nav-items/reorder/', cms_views.nav_item_reorder, name='cms-nav-item-reorder'),
    path(
        'cms/nav-items/<int:pk>/catalog-tournaments/',
        cms_views.nav_catalog_tournaments,
        name='cms-nav-catalog-tournaments',
    ),
    path(
        'cms/nav-items/<int:pk>/catalog-picker/search/',
        cms_views.nav_catalog_picker_search,
        name='cms-nav-catalog-picker-search',
    ),
    path(
        'cms/nav-items/<int:pk>/catalog-picker/add/',
        cms_views.nav_catalog_picker_add,
        name='cms-nav-catalog-picker-add',
    ),
    path(
        'cms/nav-items/<int:pk>/sync-music-categories/',
        cms_views.nav_sync_music_categories,
        name='cms-nav-sync-music-categories',
    ),
    path(
        'cms/nav-items/<int:pk>/sync-music-performers/',
        cms_views.nav_sync_music_performers,
        name='cms-nav-sync-music-performers',
    ),
    path('cms/footer/menus/add/', cms_views.footer_menu_edit, name='cms-footer-menu-add'),
    path('cms/footer/menus/<int:pk>/edit/', cms_views.footer_menu_edit, name='cms-footer-menu-edit'),
    path('cms/footer/menus/<int:pk>/delete/', cms_views.footer_menu_delete, name='cms-footer-menu-delete'),
    path('cms/footer/menus/<int:pk>/move/', cms_views.footer_menu_move, name='cms-footer-menu-move'),
    path('cms/footer/nav-items/add/', cms_views.footer_nav_item_edit, name='cms-footer-nav-item-add'),
    path('cms/footer/nav-items/<int:pk>/edit/', cms_views.footer_nav_item_edit, name='cms-footer-nav-item-edit'),
    path('cms/footer/nav-items/<int:pk>/delete/', cms_views.footer_nav_item_delete, name='cms-footer-nav-item-delete'),
    path('cms/footer/nav-items/<int:pk>/move/', cms_views.footer_nav_item_move, name='cms-footer-nav-item-move'),
    path('cms/footer/sections/<int:pk>/edit/', cms_views.footer_section_edit, name='cms-footer-section-edit'),
    path('cms/footer/section-items/add/', cms_views.footer_section_item_edit, name='cms-footer-section-item-add'),
    path('cms/footer/section-items/<int:pk>/edit/', cms_views.footer_section_item_edit, name='cms-footer-section-item-edit'),
    path('cms/footer/section-items/<int:pk>/delete/', cms_views.footer_section_item_delete, name='cms-footer-section-item-delete'),
    path('cms/footer/section-items/<int:pk>/move/', cms_views.footer_section_item_move, name='cms-footer-section-item-move'),
    path('cms/sections/add/', cms_views.section_edit, name='cms-section-add'),
    path('cms/sections/<int:pk>/edit/', cms_views.section_edit, name='cms-section-edit'),
    path('cms/live-table-prices/', cms_views.live_table_prices, name='cms-live-table-prices'),
    path('cms/sections/<int:pk>/delete/', cms_views.section_delete, name='cms-section-delete'),
    path('cms/sections/<int:pk>/venue-map-sync/', cms_views.venue_map_sync, name='cms-venue-map-sync'),
    path('cms/sections/<int:pk>/move/', cms_views.section_move, name='cms-section-move'),
    path(
        'cms/sections/<int:pk>/catalog-curation/',
        cms_views.section_catalog_curation,
        name='cms-section-catalog-curation',
    ),
    path('cms/catalog-picker/search/', cms_views.catalog_picker_search, name='cms-catalog-picker-search'),
    path(
        'cms/sections/<int:pk>/catalog-picker/add/',
        cms_views.section_catalog_picker_add,
        name='cms-section-catalog-picker-add',
    ),
    path('cms/section-items/add/', cms_views.section_item_edit, name='cms-section-item-add'),
    path('cms/section-items/<int:pk>/edit/', cms_views.section_item_edit, name='cms-section-item-edit'),
    path('cms/section-items/<int:pk>/delete/', cms_views.section_item_delete, name='cms-section-item-delete'),
    path('cms/section-items/<int:pk>/move/', cms_views.section_item_move, name='cms-section-item-move'),
    path(
        'cms/section-items/<int:pk>/toggle-visibility/',
        cms_item_actions.section_item_toggle_visibility,
        name='cms-section-item-toggle',
    ),
    path('settings/api-key/', settings_views.api_key_settings, name='settings-api-key'),
    path('settings/currencies/', settings_views.currency_settings, name='settings-currencies'),
]
