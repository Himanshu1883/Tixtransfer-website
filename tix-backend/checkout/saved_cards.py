"""Stripe owns card details; our database holds only the customer reference."""
import stripe
from django.db import transaction
from rest_framework.exceptions import APIException, NotFound, ValidationError
from checkout.models import StripeCustomer
from checkout.payments import stripe_account_for


class PaymentUnavailable(APIException):
    status_code = 503
    default_detail = 'Payment methods are unavailable. Please try again later.'


def account_for(currency):
    account = stripe_account_for(currency)
    if not account or not account.publishable_key:
        raise PaymentUnavailable()
    return account


def customer_for(user, account, create=False):
    if not create:
        return StripeCustomer.objects.filter(user=user, account=account.name).exclude(customer_id='').first()
    # Serialize first-time creation; Stripe idempotency protects retry after a DB rollback.
    with transaction.atomic():
        row, _ = StripeCustomer.objects.get_or_create(user=user, account=account.name)
        row = StripeCustomer.objects.select_for_update().get(pk=row.pk)
        if not row.customer_id:
            customer = stripe.Customer.create(
                email=user.email, name=user.name,
                metadata={'storefront_user_id': str(user.pk)},
                api_key=account.secret_key, idempotency_key=f'account-customer-{account.name}-{user.pk}',
            )
            row.customer_id = customer.id
            row.save(update_fields=['customer_id'])
        return row


def owned_method(user, account, method_id):
    row = customer_for(user, account)
    if not row:
        raise NotFound('Payment method not found.')
    try:
        method = stripe.PaymentMethod.retrieve(method_id, api_key=account.secret_key)
    except stripe.error.InvalidRequestError:
        raise NotFound('Payment method not found.')
    if method.get('customer') != row.customer_id or method.get('type') != 'card':
        raise NotFound('Payment method not found.')
    return row, method


def card_summary(method, default_id=None):
    card = method.get('card') or {}
    return {'id': method['id'], 'brand': card.get('brand'), 'last4': card.get('last4'),
            'exp_month': card.get('exp_month'), 'exp_year': card.get('exp_year'),
            'is_default': method['id'] == default_id}
