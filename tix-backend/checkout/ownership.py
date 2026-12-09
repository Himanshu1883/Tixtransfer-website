"""Account ownership shared by checkout and customer order APIs."""
from django.db import transaction
from django.db.models import Q
from checkout.models import Booking, Cart


def email_is_verified(user):
    return user.email_verified_at is not None


@transaction.atomic
def attach_cart_to_customer(cart_id, user, *, verify_contact=False):
    """Call only after cart-token/owner authorization, or verified-email reconciliation."""
    cart = Cart.objects.select_for_update().get(pk=cart_id)
    booking = Booking.objects.select_for_update().filter(cart_id=cart.pk).first()
    if cart.user_id not in (None, user.pk) or (booking and booking.user_id not in (None, user.pk)):
        return cart
    if verify_contact and cart.user_id != user.pk:
        if not booking or cart.email.strip().lower() != user.email.strip().lower() or booking.email.strip().lower() != user.email.strip().lower():
            return cart
    if cart.user_id is None:
        cart.user = user
        cart.save(update_fields=['user', 'updated_at'])
    if booking and booking.user_id is None:
        booking.user = user
        booking.save(update_fields=['user', 'updated_at'])
    return cart


def reconcile_customer_orders(user):
    """Automatically repair legacy unlinked bookings for any verified customer.

    No email supplied by the request is accepted. Never override an existing
    owner. A previously-owned cart is sufficient proof without an email match.
    """
    if getattr(user, '_orders_reconciled', False):
        return
    scope = Q(cart__user=user)
    if email_is_verified(user):
        scope |= Q(cart__user__isnull=True, email__iexact=user.email, cart__email__iexact=user.email)
    candidates = Booking.objects.filter(user__isnull=True).filter(scope).values_list('cart_id', flat=True)
    for cart_id in candidates.iterator(chunk_size=200):
        attach_cart_to_customer(cart_id, user, verify_contact=True)
    user._orders_reconciled = True
