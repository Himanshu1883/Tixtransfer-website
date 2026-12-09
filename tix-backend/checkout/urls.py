from django.urls import path

from checkout.views import (
    CartAttendeeFieldsView,
    CartAttendeesView,
    CartBookingView,
    CartCreateView,
    CartDetailsView,
    CartDetailView,
    CartPaymentIntentView,
    CartRecoverView,
    seatsbrokers_webhook,
    stripe_webhook,
    ticket_file,
)

urlpatterns = [
    path('cart/', CartCreateView.as_view(), name='cart-create'),
    path('cart/recover/', CartRecoverView.as_view(), name='cart-recover'),
    path('cart/<uuid:cart_id>/', CartDetailView.as_view(), name='cart-detail'),
    path('cart/<uuid:cart_id>/details/', CartDetailsView.as_view(), name='cart-details'),
    path('cart/<uuid:cart_id>/attendee-fields/', CartAttendeeFieldsView.as_view(), name='cart-attendee-fields'),
    path('cart/<uuid:cart_id>/attendees/', CartAttendeesView.as_view(), name='cart-attendees'),
    path('cart/<uuid:cart_id>/payment-intent/', CartPaymentIntentView.as_view(), name='cart-payment-intent'),
    path('cart/<uuid:cart_id>/booking/', CartBookingView.as_view(), name='cart-booking'),
    path('webhooks/stripe/', stripe_webhook, name='stripe-webhook'),
    path('webhooks/seatsbrokers/<str:secret>/<slug:kind>/', seatsbrokers_webhook, name='seatsbrokers-webhook'),
    path('tickets/<str:token>/', ticket_file, name='ticket-file'),
]
