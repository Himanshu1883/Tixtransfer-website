from django.urls import path
from .views import snapshot

urlpatterns = [
    path('layout/', snapshot, {'page': 'layout'}, name='storefront-layout'),
    path('pages/home/', snapshot, {'page': 'home'}, name='storefront-home'),
]
