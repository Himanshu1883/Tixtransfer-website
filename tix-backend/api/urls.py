from django.urls import include, path
from rest_framework.routers import DefaultRouter

from api.views import (
    CatalogSearchView,
    CategoryViewSet,
    EventViewSet,
    HealthView,
    PerformerViewSet,
    TournamentViewSet,
    VenueViewSet,
)
from api.views.request_ticket import TicketRequestSubmitView
from api.views.subscribe import NewsletterSubscribeView
from api.views.auth import (
    ForgotPasswordView,
    LoginView,
    GoogleLoginView,
    LogoutView,
    MeView,
    RefreshView,
    ResetPasswordView,
    SignupVerifyView,
    SignupView,
)

router = DefaultRouter()
router.register('events', EventViewSet, basename='event')
router.register('tournaments', TournamentViewSet, basename='tournament')
router.register('categories', CategoryViewSet, basename='category')
router.register('venues', VenueViewSet, basename='venue')
router.register('performers', PerformerViewSet, basename='performer')

from api.views.seller_application import SellerApplicationSubmitView

from api.views.contact import ContactSubmitView

urlpatterns = [
    path('contact-us/', ContactSubmitView.as_view(), name='contact-submit'),
    path('sell-tickets/', SellerApplicationSubmitView.as_view(), name='seller-application-submit'),
    path('health/', HealthView.as_view(), name='health'),
    path('auth/signup/', SignupView.as_view(), name='auth-signup'),
    path('auth/signup/verify/', SignupVerifyView.as_view(), name='auth-signup-verify'),
    path('auth/login/', LoginView.as_view(), name='auth-login'),
    path('auth/google/', GoogleLoginView.as_view(), name='auth-google'),
    path('auth/refresh/', RefreshView.as_view(), name='auth-refresh'),
    path('auth/logout/', LogoutView.as_view(), name='auth-logout'),
    path('auth/me/', MeView.as_view(), name='auth-me'),
    path('auth/forgot-password/', ForgotPasswordView.as_view(), name='auth-forgot-password'),
    path('auth/reset-password/', ResetPasswordView.as_view(), name='auth-reset-password'),
    path('subscribe/', NewsletterSubscribeView.as_view(), name='newsletter-subscribe'),
    path('request-ticket/', TicketRequestSubmitView.as_view(), name='request-ticket-submit'),
    path('search/', CatalogSearchView.as_view(), name='catalog-search'),
    path('', include(router.urls)),
]
