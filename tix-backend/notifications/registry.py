"""Every email the platform sends. Code decides which emails exist and what data they get; the
wording can be edited in Admin → Emails → Templates (notifications.content), and these are the
built-in defaults: ``template`` names ``<template>.txt`` and (optionally) ``<template>.html``, and
``subject`` is a template string over the same data. ``layout`` means the default HTML is only the
body and is wrapped in the shared branded layout.

``resend`` says what the admin "Resend" does:
- ``snapshot``: send the stored copy again (the default).
- ``rerender``: build it again from its source record (``rerender`` names the function, which
  takes ``(message, to, requested_by)`` and returns the new EmailMessage or None).
- ``never``: no resend or retry (one-time codes: the customer just asks for a new one).
"""

from __future__ import annotations

from dataclasses import dataclass

SECURITY = 'security'
TRANSACTIONAL = 'transactional'
INTERNAL = 'internal'
MARKETING = 'marketing'

CUSTOMER = 'customer'
SELLER = 'seller'
TEAM = 'team'

SNAPSHOT = 'snapshot'
RERENDER = 'rerender'
NEVER = 'never'


@dataclass(frozen=True)
class EmailType:
    key: str
    name: str
    category: str
    audience: str
    template: str
    subject: str
    resend: str = SNAPSHOT
    rerender: str = ''  # dotted path, for resend == RERENDER
    layout: bool = False
    description: str = ''

    @property
    def can_resend(self) -> bool:
        return self.resend != NEVER

    @property
    def can_disable(self) -> bool:
        """Security emails (codes, password changed) can't be switched off."""
        return self.category != SECURITY

    @property
    def is_team(self) -> bool:
        return self.audience == TEAM


_N = 'notifications/emails/'
_C = 'checkout/emails/'
_ORDER_HISTORY = 'Logged in the order history.'

TYPES = {t.key: t for t in (
    EmailType('auth.signup_code', 'Signup verification code', SECURITY, CUSTOMER, _N + 'auth_signup_code',
              'Your 1BoxOffice verification code', NEVER, layout=True,
              description='Sent when someone signs up; the code completes the registration.'),
    EmailType('auth.password_reset_code', 'Password reset code', SECURITY, CUSTOMER, _N + 'auth_password_reset_code',
              'Your 1BoxOffice password reset code', NEVER, layout=True,
              description='Sent from “Forgot password”.'),
    EmailType('auth.verify_email_code', 'Account email verification code', SECURITY, CUSTOMER,
              _N + 'auth_verify_email_code', 'Verify your 1BoxOffice account email', NEVER, layout=True,
              description='Sent from My Account so the customer can see guest orders made with their email.'),
    EmailType('auth.welcome', 'Welcome', TRANSACTIONAL, CUSTOMER, _N + 'auth_welcome',
              'Welcome to 1BoxOffice — thank you for registering', layout=True,
              description='Sent after the signup code is confirmed.'),
    EmailType('auth.password_changed', 'Password changed', SECURITY, CUSTOMER, _N + 'auth_password_changed',
              'Your 1BoxOffice password was updated', layout=True,
              description='Sent after a password reset or a password change in My Account.'),
    EmailType('seller_application.receipt', 'Seller application received', TRANSACTIONAL, SELLER,
              'api/emails/seller_application',
              '{% if arabic %}شكراً لتقديم طلب البيع لدى 1BoxOffice{% else %}Thank you for applying to sell with 1BoxOffice{% endif %}',
              RERENDER, 'api.services.seller_applications.rerender',
              layout=True, description='Sent to the applicant after the “Sell tickets” form.'),
    EmailType('seller_application.admin_alert', 'New seller application (team)', INTERNAL, TEAM,
              'api/emails/seller_application', 'New seller application #{{ application.pk }} — review required',
              RERENDER, 'api.services.seller_applications.rerender',
              layout=True, description='Sent to the team for each new seller application.'),
    EmailType('cart.abandoned_alert', 'Abandoned cart (team)', INTERNAL, TEAM, _C + 'abandoned_cart_internal',
              'Abandoned Cart Notification: {{ event_name }}',
              layout=True, description='10 minutes after a customer entered their details and didn’t pay.'),
    EmailType('cart.abandoned_reminder', 'Abandoned cart reminder', MARKETING, CUSTOMER, _C + 'abandoned_cart_customer',
              'Your {{ event_name }} tickets are waiting',
              layout=True, description='21 minutes after checkout was abandoned, with a link back to the basket.'),
    EmailType('order.team_alert', 'New booking (team)', INTERNAL, TEAM, _C + 'booking_team',
              'Order Details Pending Order #{{ booking.booking_no }}',
              layout=True, description='When SeatsBrokers creates the order. ' + _ORDER_HISTORY),
    EmailType('order.confirmed', 'Booking confirmed', TRANSACTIONAL, CUSTOMER, _C + 'booking_confirmed',
              'Booking confirmed: {{ event_name }} ({{ booking.booking_no }})',
              layout=True, description='When the seller confirms the order. ' + _ORDER_HISTORY),
    EmailType('order.failed', 'Booking failed', TRANSACTIONAL, CUSTOMER, _C + 'booking_failed_customer',
              "We couldn't confirm your {{ event_name }} tickets",
              layout=True, description='When the order can’t be booked and is refunded. ' + _ORDER_HISTORY),
    EmailType('order.failed_team', 'Booking failed (team)', INTERNAL, TEAM, _C + 'booking_failed_team',
              'Booking FAILED {{ booking.booking_no }}{% if refunded %} (refunded){% else %} — REFUND NEEDED{% endif %}',
              layout=True, description='When an order fails; says whether the refund went through. ' + _ORDER_HISTORY),
    EmailType('order.tickets', 'Your tickets', TRANSACTIONAL, CUSTOMER, _C + 'tickets_delivered',
              '{% if updated %}Updated tickets{% else %}Your tickets{% endif %} for {{ event_name }} ({{ booking.booking_no }})',
              RERENDER, 'checkout.supplier_webhooks.rerender_tickets_email',
              layout=True, description='When tickets are delivered (SeatsBrokers or an admin). Files attached when small enough. '
                          + _ORDER_HISTORY),
    EmailType('listing.sold', 'Listing sold (seller)', TRANSACTIONAL, SELLER, _N + 'listing_sold',
              'Your tickets for {{ event }} have sold', layout=True,
              description='When a customer listing sells; mentions the hold on the seller’s card.'),
    EmailType('listing.seller_charged', 'Seller card charged', TRANSACTIONAL, SELLER, _N + 'listing_seller_charged',
              'Your card was charged for listing {{ listing.public_ref }}', layout=True,
              description='When an admin charges the seller’s guarantee card.'),
    # Orders: payment, refunds, late tickets
    EmailType('order.received', 'Payment received', TRANSACTIONAL, CUSTOMER, _N + 'order_received',
              '1Boxoffice Pending Confirmation Order #{{ booking.booking_no }}', layout=True,
              description='Right after payment, before the seller confirms the seats. ' + _ORDER_HISTORY),
    EmailType('order.refunded', 'Refund issued', TRANSACTIONAL, CUSTOMER, _N + 'order_refunded',
              'Your refund for {{ event_name }} ({{ booking.booking_no }})', layout=True,
              description='When an admin refunds the order or it is refunded in Stripe (a failed booking has its own '
                          'email). ' + _ORDER_HISTORY),
    EmailType('order.refund_failed_team', 'Refund failed (team)', INTERNAL, TEAM, _N + 'order_refund_failed_team',
              'REFUND FAILED {{ booking.booking_no }} — action needed', layout=True,
              description='When a refund from admin can’t be made in Stripe. ' + _ORDER_HISTORY),
    EmailType('order.late_tickets_team', 'Tickets not delivered yet (team)', INTERNAL, TEAM,
              _N + 'order_late_tickets_team',
              'Tickets not delivered: {{ booking.booking_no }} — {{ event_name }} on {{ event_date }}', layout=True,
              description='Once per order, 48 hours before the event, when its tickets still haven’t been delivered. '
                          + _ORDER_HISTORY),
    # Seller applications: decision
    EmailType('seller_application.approved', 'Seller application approved', TRANSACTIONAL, SELLER,
              _N + 'seller_application_approved', 'Your 1BoxOffice seller application is approved', layout=True,
              description='When an admin sets the application to Approved.'),
    EmailType('seller_application.rejected', 'Seller application not approved', TRANSACTIONAL, SELLER,
              _N + 'seller_application_rejected', 'Your 1BoxOffice seller application', layout=True,
              description='When an admin sets the application to Rejected. The internal note is never included.'),
    # Customer listings
    EmailType('listing.submitted', 'Listing received (seller)', TRANSACTIONAL, SELLER, _N + 'listing_submitted',
              'We received your listing {{ listing.public_ref }} for {{ event }}', layout=True,
              description='When a seller lists tickets; the listing is in review.'),
    EmailType('listing.review_team', 'New listing to review (team)', INTERNAL, TEAM, _N + 'listing_review_team',
              'New listing to review: {{ listing.public_ref }} — {{ event }}', layout=True,
              description='When a seller lists tickets.'),
    EmailType('listing.approved', 'Listing live (seller)', TRANSACTIONAL, SELLER, _N + 'listing_approved',
              'Your listing {{ listing.public_ref }} is live', layout=True,
              description='When an admin approves the listing (Live).'),
    EmailType('listing.rejected', 'Listing not approved (seller)', TRANSACTIONAL, SELLER, _N + 'listing_rejected',
              'Your listing {{ listing.public_ref }} was not approved', layout=True,
              description='When an admin rejects the listing; includes the rejection reason (not the internal note).'),
    EmailType('listing.upload_reminder', 'Upload your tickets (seller)', TRANSACTIONAL, SELLER,
              _N + 'listing_upload_reminder', 'Reminder: upload your tickets for {{ event }}', layout=True,
              description='Once per sale, 2 days before the in-hand date, when the ticket files are still missing.'),
    EmailType('listing.delivered', 'Buyer has the tickets (seller)', TRANSACTIONAL, SELLER, _N + 'listing_delivered',
              'Your tickets for {{ event }} were delivered to the buyer', layout=True,
              description='When an admin delivers the seller’s tickets; says whether the card hold was released.'),
    EmailType('listing.hold_failed', 'Card hold failed (seller)', TRANSACTIONAL, SELLER, _N + 'listing_hold_failed',
              'Action needed: we couldn’t place the guarantee hold on your card', layout=True,
              description='When the hold on the seller’s card fails after a sale (or a renewal).'),
    EmailType('listing.hold_failed_team', 'Card hold failed (team)', INTERNAL, TEAM, _N + 'listing_hold_failed_team',
              'Seller card hold FAILED: {{ booking.booking_no }} ({{ listing.public_ref }})', layout=True,
              description='When the hold on the seller’s card fails after a sale (or a renewal).'),
    # Ticket requests (events not on sale)
    EmailType('ticket_request.received', 'Ticket request received', TRANSACTIONAL, CUSTOMER,
              _N + 'ticket_request_received', 'We received your ticket request for {{ ticket_request.event_name }}',
              layout=True, description='Sent to the customer after the “Request tickets” form.'),
    EmailType('ticket_request.team_alert', 'New ticket request (team)', INTERNAL, TEAM, _N + 'ticket_request_team',
              'New ticket request: {{ ticket_request.event_name }} × {{ ticket_request.quantity }}', layout=True,
              description='Sent to the team with the full request (there is no admin list of requests).'),
    EmailType('system.test', 'Test email', INTERNAL, TEAM, _N + 'system_test',
              '1BoxOffice test email', layout=True,
              description='Sent from Admin → Emails → Overview to check the mail setup.'),
)}

CATEGORY_LABELS = {SECURITY: 'Security', TRANSACTIONAL: 'Transactional', INTERNAL: 'Internal', MARKETING: 'Marketing'}
AUDIENCE_LABELS = {CUSTOMER: 'Customer', SELLER: 'Seller', TEAM: 'Team'}


def get(key: str) -> EmailType:
    return TYPES[key]


def label(key: str) -> str:
    email_type = TYPES.get(key)
    return email_type.name if email_type else key
