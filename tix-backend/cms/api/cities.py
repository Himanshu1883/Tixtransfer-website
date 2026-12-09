from cms.api.base import APIView
from rest_framework.permissions import AllowAny
from api.models import City
from cms.models import SitePage
from cms.api.views import _entity_detail_response


def published_city_page(slug):
    city = City.objects.filter(slug=slug, is_published=True).first()
    if city is None and slug == 'milano':
        city = City.objects.filter(slug='milan', is_published=True).first()
    if city is None:
        return None
    return SitePage.objects.filter(extra__entity_kind='city', extra__catalog_id=str(city.pk), is_published=True).first()


class CmsCityDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, slug):
        return _entity_detail_response(request, slug, published_city_page, 'City page not found.')
