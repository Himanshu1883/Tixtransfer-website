"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()

# Load routes before accepting traffic, including deployments that do not use
# deploy/gunicorn.conf.py. Otherwise the first CMS request imports admin and
# payment modules, adding seconds despite a fast database/cache response.
from django.urls import get_resolver

_ = get_resolver().url_patterns
