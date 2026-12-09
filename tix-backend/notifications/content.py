"""What an email says: the latest version saved in Admin → Emails → Templates, else the built-in
default (the files named in the registry). Emails are in English. Subjects and plain text are
rendered without HTML escaping; HTML is escaped, and with ``use_layout`` it is put into the shared
branded layout (``{{ content }}``)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.template import TemplateDoesNotExist, engines
from django.template.loader import get_template
from django.templatetags.static import static
from django.utils.safestring import mark_safe

from notifications import registry
from notifications.models import EmailTemplateVersion

logger = logging.getLogger(__name__)

LAYOUT = EmailTemplateVersion.LAYOUT
LAYOUT_TEMPLATE = 'notifications/emails/layout.html'


@dataclass
class Content:
    subject: str
    text: str
    html: str
    use_layout: bool
    version: EmailTemplateVersion | None = None  # None = built-in default


def _source(name: str) -> str:
    try:
        return get_template(name).template.source
    except TemplateDoesNotExist:
        return ''


def default_content(key: str) -> Content:
    if key == LAYOUT:
        return Content('', '', _source(LAYOUT_TEMPLATE), False)
    email_type = registry.get(key)
    return Content(email_type.subject, _source(f'{email_type.template}.txt'), _source(f'{email_type.template}.html'),
                   email_type.layout)


def latest_version(key: str) -> EmailTemplateVersion | None:
    return EmailTemplateVersion.objects.filter(key=key).order_by('-version').first()


def current_content(key: str) -> Content:
    """The latest saved version, else the built-in default."""
    version = latest_version(key)
    if version and not version.is_reset:
        return version_content(version)
    return default_content(key)


def compile_template(source: str):
    """Raises TemplateSyntaxError (shown in the editor) when the source isn't valid."""
    return engines['django'].from_string(source)


def render_string(source: str, context: dict, *, autoescape: bool = True) -> str:
    if not source:
        return ''
    if not autoescape:
        source = '{% autoescape off %}' + source + '{% endautoescape %}'
    return compile_template(source).render(context)


def _asset_url(name: str) -> str:
    """Absolute URL of an image under notifications/static/notifications/email/, so mail apps can load
    it. Uses EMAIL_ASSET_BASE_URL, else PUBLIC_API_BASE_URL; with neither set (local dev) it stays
    relative, which still works in the admin previews."""
    base = (getattr(settings, 'EMAIL_ASSET_BASE_URL', '') or getattr(settings, 'PUBLIC_API_BASE_URL', '') or '')
    return base.strip().rstrip('/') + static(f'notifications/email/{name}')


def base_context() -> dict:
    return {
        'site_url': settings.FRONTEND_URL,
        'logo_url': _asset_url('logo.png'),
        'facebook_icon_url': _asset_url('facebook.png'),
        'instagram_icon_url': _asset_url('instagram.png'),
        'facebook_url': 'https://www.facebook.com/1boxofficeservices/',
        'instagram_url': 'https://www.instagram.com/1boxoffice_tickets/',
    }


def render(content: Content, context: dict) -> tuple[str, str, str]:
    """(subject, text, html)."""
    data = {**base_context(), **(context or {})}
    subject = ' '.join(render_string(content.subject, data, autoescape=False).split())
    text = render_string(content.text, data, autoescape=False)
    html = render_string(content.html, data)
    if html and content.use_layout:
        html = _in_layout(html, {**data, 'subject': subject})
    return subject, text, html


def _in_layout(body: str, data: dict) -> str:
    layout = current_content(LAYOUT)
    try:
        return render_string(layout.html, {**data, 'content': mark_safe(body)})  # noqa: S308 — rendered, escaped HTML
    except Exception:  # noqa: BLE001 — a broken saved layout must not stop emails
        if layout.version is None:
            raise
        logger.exception('email layout v%s failed; using the built-in layout', layout.version.version)
        return render_string(default_content(LAYOUT).html, {**data, 'content': mark_safe(body)})  # noqa: S308


def save_version(key: str, content: Content | None, actor, note: str = '') -> EmailTemplateVersion:
    """Add a version (the new current wording); ``content=None`` resets to the built-in default.
    Saving, restoring and resetting all add one, so the history is complete."""
    content = content or Content('', '', '', False)
    for _ in range(3):
        latest = EmailTemplateVersion.objects.filter(key=key).aggregate(Max('version'))['version__max']
        try:
            with transaction.atomic():
                return EmailTemplateVersion.objects.create(
                    key=key, version=(latest or 0) + 1, subject=content.subject[:500],
                    text_body=content.text, html_body=content.html, use_layout=content.use_layout,
                    is_reset=not (content.subject or content.text or content.html), note=note[:255],
                    actor_id=str(getattr(actor, 'pk', '')), created_by=getattr(actor, 'email', ''))
        except IntegrityError:  # another admin saved at the same moment
            continue
    raise RuntimeError('Could not save the template version.')


def version_content(version: EmailTemplateVersion) -> Content:
    return Content(version.subject, version.text_body, version.html_body, version.use_layout, version)


def build(key: str, context: dict) -> tuple[str, str, str, EmailTemplateVersion | None]:
    """(subject, text, html, version used). A saved version that fails to render falls back to
    the built-in default, so a template mistake never stops an email."""
    content = current_content(key)
    try:
        return (*render(content, context), content.version)
    except Exception:  # noqa: BLE001
        if content.version is None:
            raise
        logger.exception('email template %s v%s failed; using the built-in default', key, content.version.version)
        return (*render(default_content(key), context), None)
