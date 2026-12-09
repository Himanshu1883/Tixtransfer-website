from django.db import transaction
from api.services.seller_applications import queue_notifications, schedule_application_notifications
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from api.authentication import JWTAuthentication
from api.models import SellerApplication


class SellerApplicationSerializer(serializers.ModelSerializer):
    selling_history = serializers.CharField(max_length=10000)
    terms = serializers.BooleanField(required=True)

    class Meta:
        model = SellerApplication
        fields = ('seller_type', 'first_name', 'last_name', 'email', 'phone', 'address',
                  'country', 'postal_code', 'city', 'selling_history', 'terms')

    def validate_terms(self, value):
        if not value:
            raise serializers.ValidationError('Please accept the Terms & Conditions.')
        return value


class SellerApplicationSubmitView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'seller_application'

    def post(self, request):
        serializer = SellerApplicationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        locale = getattr(request, 'locale', 'en')
        with transaction.atomic():
            row = serializer.save(locale='ar' if locale == 'ar' else 'en')
            queue_notifications(row)
            transaction.on_commit(lambda: schedule_application_notifications(row.pk))
        response = Response({'data': {'id': row.pk, 'status': row.status,
            'detail': 'تم استلام طلبك وسيتم مراجعته.' if locale == 'ar' else 'Your application has been received for review.'}}, status=201)
        response['Cache-Control'] = 'no-store'
        return response
