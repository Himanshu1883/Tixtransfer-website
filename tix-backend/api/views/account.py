"""Private storefront account endpoints. Never use the public CMS response cache."""
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle

from api.authentication import JWTAuthentication
from api.countries import COUNTRIES
from api.models import Subscribe, User
from api.services.jwt_auth import _validate_new_password, issue_tokens
from api.services.newsletter import default_store_id, subscribe_email
from checkout.models import Booking
from checkout.payments import booking_payload, configured_stripe_accounts
from cms.models import SitePage
from cms.services import serialize_page


class ProfileInput(serializers.Serializer):
    first_name = serializers.CharField(max_length=100, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=100, allow_blank=True, required=False)
    dialing_code = serializers.RegexField(r'^\+?[0-9]{1,6}$', allow_blank=True, required=False)
    mobile = serializers.RegexField(r'^[0-9 ()+\-]{4,20}$', allow_blank=True, required=False)
    newsletter = serializers.BooleanField(required=False)
    address_line1 = serializers.CharField(max_length=200, allow_blank=True, required=False)
    address_line2 = serializers.CharField(max_length=200, allow_blank=True, required=False)
    city = serializers.CharField(max_length=100, allow_blank=True, required=False)
    state = serializers.CharField(max_length=100, allow_blank=True, required=False)
    postal_code = serializers.RegexField(r'^[A-Za-z0-9 \-]{2,20}$', allow_blank=True, required=False,
                                         error_messages={'invalid': 'Enter a valid postal code.'})
    country = serializers.CharField(max_length=2, allow_blank=True, required=False)

    def validate_country(self, value):
        value = value.strip().upper()
        if value and value not in COUNTRIES:
            raise serializers.ValidationError('Choose a country from the list.')
        return value

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: 'This field cannot be changed here.' for key in unknown})
        if 'postal_code' in attrs:
            attrs['postal_code'] = attrs['postal_code'].strip().upper()
        return attrs


class OrderFilters(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    per_page = serializers.IntegerField(min_value=1, max_value=50, default=12)
    q = serializers.CharField(max_length=64, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=['all', 'pending', 'delivered'] + [x[0] for x in Booking.STATUS_CHOICES], default='all')
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs.get('date_from') and attrs.get('date_to') and attrs['date_from'] > attrs['date_to']:
            raise serializers.ValidationError({'date_to': 'Must be on or after date_from.'})
        return attrs


class PasswordInput(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False, max_length=1024)
    password = serializers.CharField(trim_whitespace=False, max_length=128)
    confirm_password = serializers.CharField(trim_whitespace=False, max_length=128)


def profile(user):
    first, _, last = user.name.partition(' ')
    if user.first_name or user.last_name:
        first, last = user.first_name, user.last_name
    return {
        'id': user.pk, 'email': user.email, 'name': user.name,
        'first_name': first, 'last_name': last,
        'dialing_code': user.dialing_code, 'mobile': user.mobile,
        'address': {
            'line1': user.address_line1, 'line2': user.address_line2, 'city': user.city, 'state': user.state,
            'postal_code': user.postal_code, 'country': user.country, 'country_name': COUNTRIES.get(user.country, ''),
        },
        'newsletter': Subscribe.objects.filter(email=user.email, store_id=default_store_id()).exists(),
        'email_editable': False,
        'email_verified': user.email_verified_at is not None,
        'guest_order_linking_requires_email_verification': user.email_verified_at is None,
    }


def owned_orders(user):
    from checkout.ownership import reconcile_customer_orders
    reconcile_customer_orders(user)
    return Booking.objects.filter(user=user)


def counts(user):
    values = dict(owned_orders(user).order_by().values_list('status').annotate(total=Count('pk')))
    result = {status: values.get(status, 0) for status, _ in Booking.STATUS_CHOICES}
    result['all'] = sum(values.values())
    result['pending'] = sum(values.get(s, 0) for s in ('pending_payment', 'paid', 'booking', 'awaiting_confirmation'))
    result['delivered'] = values.get('fulfilled', 0)
    return result


class PrivateAccountView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'private, no-store, max-age=0'
        patch_vary_headers(response, ['Authorization', 'Cookie'])
        return response


class MyAccountView(PrivateAccountView):
    def get(self, request):
        from listings.services import status_counts as listing_counts
        page = SitePage.objects.prefetch_related('sections__items').filter(slug='my-account', is_published=True).first()
        return Response({'data': {
            'page': serialize_page(page, locale=getattr(request, 'locale', 'en')) if page else None,
            'profile': profile(request.user), 'order_counts': counts(request.user),
            'listing_counts': listing_counts(request.user),
            'endpoints': {'profile': '/api/cms/my-account/profile/', 'orders': '/api/cms/my-account/orders/',
                          'password': '/api/cms/my-account/password/', 'payment_methods': '/api/cms/my-account/payment-methods/',
                          'listings': '/api/cms/my-account/listings/', 'payout_account': '/api/cms/my-account/payout-account/',
                          'verify_email': '/api/cms/my-account/verify-email/', 'logout': '/api/auth/logout/'},
            'capabilities': {'profile_edit': True, 'password_change': True, 'saved_payment_methods': any(a.publishable_key for a in configured_stripe_accounts()),
                             'list_tickets': True},
        }})


class ProfileView(PrivateAccountView):
    def get(self, request):
        return Response({'data': profile(request.user)})

    def patch(self, request):
        form = ProfileInput(data=request.data)
        form.is_valid(raise_exception=True)
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            values = dict(form.validated_data)
            newsletter = values.pop('newsletter', None)
            if 'first_name' in values or 'last_name' in values:
                current = profile(user)
                user.first_name = values.pop('first_name', current['first_name'])
                user.last_name = values.pop('last_name', current['last_name'])
                user.name = f'{user.first_name} {user.last_name}'.strip()
            for key, value in values.items():
                setattr(user, key, value)
            user.save(update_fields=['first_name', 'last_name', 'name', 'mobile', 'dialing_code', 'address_line1',
                                     'address_line2', 'city', 'state', 'postal_code', 'country', 'updated_at'])
            if newsletter is True:
                subscribe_email(user.email)
            elif newsletter is False:
                Subscribe.objects.filter(email=user.email, store_id=default_store_id()).delete()
        return Response({'data': profile(user)})


class OrdersView(PrivateAccountView):
    def get(self, request):
        form = OrderFilters(data=request.query_params)
        form.is_valid(raise_exception=True)
        params = form.validated_data
        qs = owned_orders(request.user)
        status = params['status']
        if status == 'pending':
            qs = qs.filter(status__in=['pending_payment', 'paid', 'booking', 'awaiting_confirmation'])
        elif status != 'all':
            qs = qs.filter(status='fulfilled' if status == 'delivered' else status)
        if params.get('q'):
            qs = qs.filter(booking_no__icontains=params['q'].lstrip('#'))
        for key, lookup in [('date_from', 'created_at__gte'), ('date_to', 'created_at__lt')]:
            if params.get(key):
                day = params[key] + (timedelta(days=1) if key == 'date_to' else timedelta())
                qs = qs.filter(**{lookup: timezone.make_aware(datetime.combine(day, time.min))})
        total = qs.count()
        start = (params['page'] - 1) * params['per_page']
        rows = qs.only('booking_no', 'status', 'event_snapshot', 'event_id', 'ticket_snapshot',
                       'quantity', 'total', 'currency', 'created_at').order_by('-created_at', '-pk')[start:start + params['per_page']]
        data = [{
            'booking_no': b.booking_no, 'status': b.status, 'status_label': b.get_status_display(),
            'event': {key: b.event_snapshot.get(key) for key in ('match_name', 'match_date', 'stadium_name', 'city_name')},
            'event_id': b.event_id,
            'section': b.ticket_snapshot.get('seat_category') or b.ticket_snapshot.get('category') or '',
            'quantity': b.quantity, 'total': str(b.total), 'currency': b.currency,
            'created_at': b.created_at.isoformat(),
            'detail_url': f'/api/cms/my-account/orders/{b.booking_no}/',
        } for b in rows]
        return Response({'data': data, 'meta': {
            'total': total, 'page': params['page'], 'per_page': params['per_page'],
            'has_next': start + params['per_page'] < total, 'status_counts': counts(request.user),
            'email_verified': request.user.email_verified_at is not None,
            'verification_required': request.user.email_verified_at is None,
            'verification_message': (
                ('بريدك الإلكتروني غير مؤكد. يرجى تأكيد بريدك الإلكتروني أولاً لعرض جميع طلباتك.'
                 if getattr(request, 'locale', 'en') == 'ar' else
                 'Your email is not verified. Verify your email first to view all your orders.')
                if request.user.email_verified_at is None else ''
            ),
            'verification_url': '/api/cms/my-account/verify-email/',
        }})


class OrderDetailView(PrivateAccountView):
    def get(self, request, booking_no):
        booking = get_object_or_404(owned_orders(request.user), booking_no=booking_no)
        return Response({'data': booking_payload(booking)})


class PasswordView(PrivateAccountView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_login"

    def post(self, request):
        form = PasswordInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if not user.check_password(values['current_password']):
                raise serializers.ValidationError({'current_password': 'Incorrect password.'})
            if values['password'] != values['confirm_password']:
                raise serializers.ValidationError({'confirm_password': 'Passwords do not match.'})
            _validate_new_password(values['password'], user)
            user.set_password(values['password'])
            user.save(update_fields=['password', 'updated_at'])
            user.refresh_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
            tokens = issue_tokens(user)
        from api.services.auth_emails import send_password_changed_email
        send_password_changed_email(user.email, user.name)  # a failure is retried by the outbox, never raised
        return Response({'data': {'detail': 'Password changed.', 'tokens': tokens}})



class CardInput(serializers.Serializer):
    currency = serializers.RegexField(r'^[A-Za-z]{3}$', default='GBP')
    starting_after = serializers.RegexField(r'^pm_[A-Za-z0-9]+$', required=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: 'Unsupported field. Card details must be sent directly to Stripe.' for key in unknown})
        attrs['currency'] = attrs['currency'].upper()
        return attrs


class CardView(PrivateAccountView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'cart_payment'

    def handle_exception(self, exc):
        import stripe
        from checkout.saved_cards import PaymentUnavailable
        if isinstance(exc, stripe.error.StripeError):
            exc = PaymentUnavailable()
        return super().handle_exception(exc)

    def account(self, data):
        from checkout.saved_cards import account_for
        form = CardInput(data=data)
        form.is_valid(raise_exception=True)
        self.card_params = form.validated_data
        return account_for(self.card_params['currency'])


class PaymentMethodsView(CardView):
    def get(self, request):
        import stripe
        from checkout.saved_cards import customer_for, card_summary
        account = self.account(request.query_params)
        row = customer_for(request.user, account)
        items, has_more = [], False
        if row:
            customer = stripe.Customer.retrieve(row.customer_id, api_key=account.secret_key)
            params = {'customer': row.customer_id, 'type': 'card', 'limit': 100, 'api_key': account.secret_key}
            if self.card_params.get('starting_after'):
                # Only permit pagination cursors owned by this customer.
                from checkout.saved_cards import owned_method
                owned_method(request.user, account, self.card_params['starting_after'])
                params['starting_after'] = self.card_params['starting_after']
            result = stripe.PaymentMethod.list(**params)
            default_id = (customer.get('invoice_settings') or {}).get('default_payment_method')
            items = [card_summary(method, default_id) for method in result.data]
            has_more = result.has_more
        return Response({'data': {'items': items, 'supported': True, 'can_add': True,
                                  'currency': self.card_params['currency'], 'has_more': has_more,
                                  'next_cursor': items[-1]['id'] if has_more and items else None}})


class PaymentMethodSetupView(CardView):
    def post(self, request):
        import stripe
        from checkout.saved_cards import customer_for
        account = self.account(request.data)
        row = customer_for(request.user, account, create=True)
        intent = stripe.SetupIntent.create(customer=row.customer_id, payment_method_types=['card'],
                                           usage='on_session', api_key=account.secret_key)
        return Response({'data': {'setup_intent_id': intent.id, 'client_secret': intent.client_secret,
                                  'publishable_key': account.publishable_key,
                                  'currency': self.card_params['currency']}}, status=201)


class PaymentMethodDetailView(CardView):
    def delete(self, request, method_id):
        import stripe
        from checkout.saved_cards import owned_method
        account = self.account(request.query_params)
        row, method = owned_method(request.user, account, method_id)
        stripe.PaymentMethod.detach(method.id, api_key=account.secret_key)
        return Response({'data': {'id': method.id, 'deleted': True}})

    def patch(self, request, method_id):
        import stripe
        from checkout.saved_cards import owned_method, card_summary
        account = self.account(request.data)
        row, method = owned_method(request.user, account, method_id)
        stripe.Customer.modify(row.customer_id, invoice_settings={'default_payment_method': method.id},
                               api_key=account.secret_key)
        return Response({'data': card_summary(method, method.id)})


class VerifyAccountEmailView(PrivateAccountView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth_forgot'

    def post(self, request):
        from api.models import EmailOtp
        from api.services.email_otp import _create_otp, _invalidate_active, _verify_otp
        from api.services.auth_emails import send_account_verify_otp_email
        from checkout.ownership import reconcile_customer_orders
        user = request.user
        if not user.email_verified_at:
            otp = request.data.get('otp')
            if otp is None:
                _invalidate_active(user.email, EmailOtp.PURPOSE_ACCOUNT_VERIFY)
                code = _create_otp(user.email, EmailOtp.PURPOSE_ACCOUNT_VERIFY, {'user_id': user.pk})
                send_account_verify_otp_email(user.email, code)
                return Response({'data': {'verification_required': True, 'detail': 'Verification code sent to your account email.'}})
            if not isinstance(otp, str):
                raise serializers.ValidationError({'otp': 'Enter the emailed code.'})
            record = _verify_otp(user.email, EmailOtp.PURPOSE_ACCOUNT_VERIFY, otp)
            if record.payload.get('user_id') != user.pk:
                raise serializers.ValidationError({'otp': 'Invalid verification code.'})
            user.email_verified_at = timezone.now()
            user.save(update_fields=['email_verified_at'])
        reconcile_customer_orders(user)
        return Response({'data': {'email_verified': True, 'order_counts': counts(user)}})
