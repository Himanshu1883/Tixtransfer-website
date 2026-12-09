from cms.api.base import APIView
from rest_framework.permissions import AllowAny
from api.models import Country
from cms.models import SitePage
from cms.api.views import _entity_detail_response


def published_country_page(slug):
    country = Country.objects.filter(slug=slug, is_published=True).first()
    if country is None:
        return None
    return SitePage.objects.filter(extra__entity_kind='country', extra__catalog_id=str(country.pk), is_published=True).first()


class CmsCountryDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, slug):
        return _entity_detail_response(request, slug, published_country_page, 'Country page not found.')
