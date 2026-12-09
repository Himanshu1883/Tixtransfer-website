from __future__ import annotations

from django.http import HttpRequest


def bind_cms_form(request: HttpRequest, form_class, *args, **kwargs):
    """Instantiate a CMS form with POST data, FILES, and upload_request."""
    data = request.POST if request.method == 'POST' else None
    files = request.FILES if request.method == 'POST' else None
    kwargs.setdefault('upload_request', request)
    return form_class(data, files, *args, **kwargs)
