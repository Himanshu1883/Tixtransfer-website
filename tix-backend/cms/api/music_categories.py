from cms.api.base import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from cms.api.views import envelope, _envelope_published_page
from cms.pages.music_category_pages import resolve, KIND
from cms.models import SitePage

class MusicShowCategoriesView(APIView):
    permission_classes=[AllowAny]
    def get(self,request,slug=None):
        if slug is None:
            return envelope({'categories':[{'slug':p.extra['category_slug'],'title':p.title,'api_href':'/api/cms/music-show-categories/'+p.extra['category_slug']+'/'} for p in SitePage.objects.filter(extra__entity_kind=KIND,is_published=True)]},request)
        page=resolve(slug)
        if not page: return Response({'error':'Music/show category not found.'},status=404)
        return _envelope_published_page(request, page)
