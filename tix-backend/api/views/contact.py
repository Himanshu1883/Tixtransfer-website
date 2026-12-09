from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.authentication import JWTAuthentication
from api.models import ContactEnquiry
from cms.models import PageSection


class ContactSerializer(serializers.ModelSerializer):
    message = serializers.CharField(max_length=10000, allow_blank=False)
    terms = serializers.BooleanField(required=True)
    locale = serializers.ChoiceField(choices=('en', 'ar'), default='en')

    class Meta:
        model = ContactEnquiry
        fields = ('first_name', 'last_name', 'email', 'phone', 'country', 'message', 'terms', 'locale')

    def validate_terms(self, value):
        if not value:
            raise serializers.ValidationError('Please accept the terms and privacy policy.')
        return value


class ContactSubmitView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'contact_us'

    def post(self, request):
        section = PageSection.objects.filter(page__slug='contact-us', key='contact-form').first()
        if not section or (section.extra or {}).get('submission_enabled') is not True:
            return Response({'error': {'status_code': 403, 'message': 'Contact submissions are currently disabled.'}}, status=403)
        serializer = ContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = serializer.save()
        return Response({'data': {'id': row.pk, 'detail': 'Your message has been received.'}}, status=201)
