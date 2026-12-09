from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.core.cache import cache
from hashlib import sha256

from rest_framework.views import APIView
from cms.cache_runtime import metadata_fail_soft
from cms.media_metadata import media_for_payload, page_media_references
from cms.seo_routes import page_for_path
from cms.public_cache import content_cache_version, metadata_request_identity, public_cache_ttl, with_cms_request_memo


class PageMediaView(APIView):
    permission_classes = [AllowAny]

    @with_cms_request_memo
    @metadata_fail_soft
    def get(self, request):
        locale = getattr(request, 'locale', 'en')
        identity = metadata_request_identity(request, locale)
        key = f'cms:page-media:v3:{content_cache_version()}:{sha256(identity.encode()).hexdigest()}'
        public = not (request.user and request.user.is_authenticated) and not any(
            name in request.query_params for name in ('preview', 'admin_preview', 'include_hidden'))
        if public:
            cached = cache.get(key)
            if cached is not None:
                return Response({'data': cached}, headers={'X-CMS-Cache': 'HIT', 'Cache-Control': 'no-store'})
        from cms.public_cache import cache_fill_lock
        with cache_fill_lock(key, enabled=public):
            if public:
                cached = cache.get(key)
                if cached is not None:
                    return Response({'data': cached}, headers={'X-CMS-Cache': 'HIT', 'Cache-Control': 'no-store'})
            page = page_for_path(request.query_params.get('path', '/'))
            if page is None or not page.is_published:
                if public:
                    cache.set(key, [], 60)
                return Response({'data': []}, headers={'X-CMS-Cache': 'BUILD', 'Cache-Control': 'no-store'})
            payload = page_media_references(page, locale)
            media = media_for_payload(payload, request)
            if public:
                # Asset/page edits rotate the content revision; stock changes do not.
                cache.set(key, media, public_cache_ttl())
            return Response({'data': media}, headers={'X-CMS-Cache': 'BUILD', 'Cache-Control': 'no-store'})
