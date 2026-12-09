"""Operator-reviewed repair of orders created before checkout forwarded customer JWTs."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from api.models import User
from checkout.models import Booking, Cart


class Command(BaseCommand):
    help = 'Preview unowned orders matching a customer email; --apply links them after operator review.'

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True)
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        users = list(User.objects.filter(email__iexact=options['email'].strip(), is_active=True))
        if len(users) != 1:
            raise CommandError('Expected exactly one active customer for that email.')
        user = users[0]
        candidates = Booking.objects.filter(user__isnull=True, email__iexact=user.email).filter(
            Q(cart__user__isnull=True) | Q(cart__user=user)).order_by('pk')
        count = 0
        for booking in candidates:
            # Match the checkout contact too, and lock/recheck ownership before writing.
            cart = Cart.objects.select_for_update().get(pk=booking.cart_id)
            booking = Booking.objects.select_for_update().get(pk=booking.pk)
            if booking.user_id is not None or cart.user_id not in (None, user.pk):
                continue
            if cart.email.strip().lower() != user.email.strip().lower():
                continue
            self.stdout.write(booking.booking_no)
            count += 1
            if options['apply']:
                if cart.user_id is None:
                    cart.user = user
                    cart.save(update_fields=['user', 'updated_at'])
                booking.user = user
                booking.save(update_fields=['user', 'updated_at'])
        action = 'Linked' if options['apply'] else 'Would link'
        self.stdout.write(f'{action} {count} orders to customer {user.pk}.')
        if not options['apply']:
            self.stdout.write('Review the references before rerunning with --apply. No records changed.')
