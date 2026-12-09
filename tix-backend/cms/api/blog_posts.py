from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from cms.api.base import APIView

from cms.blog_posts import blog_author_payload, paginated_blog_posts_payload, serialize_blog_post_detail
from cms.http import cms_json_response
from cms.models import BlogPost


class CmsBlogPostsView(APIView):
    """Paginated blog articles for the /blog storefront grid."""

    permission_classes = [AllowAny]

    def get(self, request):
        payload = paginated_blog_posts_payload(request)
        return cms_json_response(payload, request)


class CmsBlogPostDetailView(APIView):
    """One published article for /blog/<slug> (body, author, SEO, related posts)."""

    permission_classes = [AllowAny]

    def get(self, request, slug):
        post = BlogPost.objects.filter(slug=slug, is_published=True).first()
        if post is None:
            return Response({'error': 'Blog post not found.'}, status=404)
        return cms_json_response(serialize_blog_post_detail(post, request), request)


class CmsBlogAuthorView(APIView):
    """An author's page for /blog/author/<slug>: name, bio and their published posts (SEO task 21)."""

    permission_classes = [AllowAny]

    def get(self, request, slug):
        payload = blog_author_payload(slug, request)
        if payload is None:
            return Response({'error': 'Author not found.'}, status=404)
        return cms_json_response(payload, request)
