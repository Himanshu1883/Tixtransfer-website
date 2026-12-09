"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from storefront.discovery import discovery
from storefront.routing import resolve_public_route
from api.views import CatalogSearchView
from api.views.health import CacheHealthView
from cms.media_serve import serve_cms_media
from cms.site_images import serve_site_image

urlpatterns = [
    path('health/cache', CacheHealthView.as_view(), name='cache-health'),
    path('images/<path:name>', serve_site_image, name='site-image'),
    path('media/<path:path>', serve_cms_media, name='cms-media'),
    path('', RedirectView.as_view(url='/admin/', permanent=False)),
    path('django-admin/', admin.site.urls),
    path('admin/', include('dashboard.urls')),
    path('search/', CatalogSearchView.as_view(), name='site-search'),
    path('api/public/resolve/', resolve_public_route, name='storefront-resolve'),
    path('api/app/discovery/', discovery, name='storefront-discovery'),
    path('api/public/', include('storefront.urls')),
    path('api/cms/', include('cms.urls')),
    path('api/', include('checkout.urls')),
    path('api/', include('api.urls')),
]
