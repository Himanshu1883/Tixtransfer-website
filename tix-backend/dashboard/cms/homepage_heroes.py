"""Manage occasion-specific homepage banners without replacing the default hero."""
import logging
from urllib.parse import urlsplit
from uuid import uuid4

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from cms.image_validation import ACCEPT_ATTR, validate_image
from cms.media_assets import save_cms_media
from cms.models import PageSection, SitePage
from dashboard.auth import admin_required
from dashboard.views import _base_context

LIBRARY_KEY = 'homepage_heroes'
ACTIVE_KEY = 'active_homepage_hero'
logger = logging.getLogger(__name__)


def _hero_upload_storage():
    if not settings.USE_S3_CMS_MEDIA:
        return None
    from cms.storage import S3CmsMediaStorage
    return S3CmsMediaStorage(client_config=Config(connect_timeout=4, read_timeout=15, retries={'max_attempts': 1, 'mode': 'standard'}))


class HeroForm(forms.Form):
    content_mode = forms.ChoiceField(required=False, initial="all", label="Default hero content", choices=[("all", "Remain all — change background only"), ("none", "Remove all content"), ("custom", "Remove selected elements below")])
    hidden_content = forms.MultipleChoiceField(required=False, label="Elements to remove (selected mode only)", widget=forms.CheckboxSelectMultiple, choices=[("heading", "Heading"), ("subheading", "Description"), ("badges", "Category badges"), ("search", "Search"), ("trust", "Why fans trust us strip"), ("trustpilot", "Trustpilot strip"), ("guarantee", "Guarantee")])
    name = forms.CharField(max_length=120, label='Hero name')
    image = forms.FileField(required=False, label='Banner image', widget=forms.FileInput(attrs={'accept': ACCEPT_ATTR}))
    alt = forms.CharField(max_length=255, label='Image description', help_text='Describe the banner and any text in it for screen readers.')
    href = forms.CharField(max_length=512, required=False, label='Banner destination link', help_text='Optional site path (e.g. /event/...) or full https:// URL.')
    heading = forms.CharField(max_length=255, required=False, label='Heading', help_text='Optional text shown over the image.')
    subheading = forms.CharField(max_length=512, required=False, label='Subheading')
    badges = forms.CharField(required=False, label='Badges', widget=forms.Textarea(attrs={'rows': 4}), help_text='Optional: one per line, using Label | /link. Leave the link blank for a text-only badge.')

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image:
            validate_image(image)
        return image

    @staticmethod
    def _safe_href(value):
        value = value.strip()
        if not value:
            return ''
        try:
            parsed = urlsplit(value)
            valid = (value.startswith('/') and not value.startswith('//')) or (parsed.scheme == 'https' and bool(parsed.netloc) and not parsed.username and not parsed.password)
        except ValueError:
            valid = False
        if not valid or '\\' in value or any(ord(c) < 32 for c in value):
            raise forms.ValidationError('Enter a site-relative path or a full HTTPS URL.')
        return value

    def clean_href(self):
        return self._safe_href(self.cleaned_data.get('href', ''))

    def clean_badges(self):
        lines = [line.strip() for line in self.cleaned_data.get('badges', '').splitlines() if line.strip()]
        if len(lines) > 12:
            raise forms.ValidationError('Use at most 12 badges.')
        result = []
        for line in lines:
            label, _, href = line.partition('|')
            label = label.strip()
            if not label or len(label) > 80 or len(href.strip()) > 512:
                raise forms.ValidationError('Each badge needs a label of up to 80 characters and a valid link.')
            result.append({'label': label, 'href': self._safe_href(href)})
        return result


def _hero_initial(hero):
    if not hero:
        return None
    badges = hero.get('badges', [])
    return {**hero, 'badges': '\n'.join(f"{item.get('label', '')} | {item.get('href', '')}" for item in badges if isinstance(item, dict)) if isinstance(badges, list) else ''}


def _heroes(extra):
    value = extra.get(LIBRARY_KEY, [])
    return [v for v in value if isinstance(v, dict) and isinstance(v.get('id'), str)] if isinstance(value, list) else []


@admin_required
@require_http_methods(['GET', 'POST'])
def homepage_heroes(request, pk):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk, key='hero', page__page_type=SitePage.TYPE_HOMEPAGE)
    extra = section.extra if isinstance(section.extra, dict) else {}
    heroes = _heroes(extra)
    action = request.POST.get('action', '')
    selected_id = request.POST.get('hero_id', '')
    selected = next((h for h in heroes if h['id'] == selected_id), None)
    edit_id = request.GET.get('edit', '')
    editing = next((h for h in heroes if h['id'] == edit_id), None)
    form = HeroForm(initial=_hero_initial(editing))
    if request.method == 'POST':
        if action in ('create', 'update'):
            if action == 'update' and not selected:
                messages.error(request, 'Hero not found.')
                return redirect(request.path)
            form = HeroForm(request.POST, request.FILES)
            if action == 'create' and not request.FILES.get('image'):
                form.add_error('image', 'Choose an image for this hero.')
            if form.is_valid():
                data = form.cleaned_data
                image_url = selected.get('image_url', '') if selected else ''
                if data['image']:
                    try:
                        image_url = save_cms_media(data['image'], user=getattr(request, 'user', None), request=request, alt_text=data['alt'], generate_variants=False, storage=_hero_upload_storage())
                    except (BotoCoreError, ClientError, OSError):
                        logger.exception('Homepage hero upload failed')
                        form.add_error('image', 'The image could not be uploaded. Please check media storage and try again.')
                        editing = selected if action == 'update' else None
                        return render(request, 'dashboard/cms/homepage_heroes.html', _base_context(request, title='Homepage heroes', active='homepage', section=section, heroes=heroes, active_hero=extra.get(ACTIVE_KEY, 'default'), form=form, editing=editing), status=503)
                with transaction.atomic():
                    locked = PageSection.objects.select_for_update().get(pk=section.pk)
                    current = dict(locked.extra or {})
                    entries = _heroes(current)
                    if action == 'update':
                        existing = next((h for h in entries if h['id'] == selected_id), None)
                        if not existing:
                            messages.error(request, 'This hero was removed. Please reload.')
                            return redirect(request.path)
                        existing.update(name=data['name'], alt=data['alt'], href=data['href'], image_url=image_url, heading=data['heading'], subheading=data['subheading'], badges=data['badges'], content_mode=data['content_mode'] or 'all', hidden_content=data['hidden_content'])
                    else:
                        entries.append({'id': uuid4().hex, 'name': data['name'], 'alt': data['alt'], 'href': data['href'], 'image_url': image_url, 'heading': data['heading'], 'subheading': data['subheading'], 'badges': data['badges'], 'content_mode': data['content_mode'] or 'all', 'hidden_content': data['hidden_content']})
                    current[LIBRARY_KEY] = entries
                    locked.extra = current
                    locked.save(update_fields=['extra', 'updated_at'])
                messages.success(request, 'Hero saved. Select Use hero to display it on the homepage.')
                return redirect(request.path)
            editing = selected if action == 'update' else None
        elif action in ('activate', 'delete'):
            with transaction.atomic():
                locked = PageSection.objects.select_for_update().get(pk=section.pk)
                current = dict(locked.extra or {})
                entries = _heroes(current)
                entry = next((h for h in entries if h['id'] == selected_id), None)
                if action == 'activate' and selected_id == 'default':
                    current.pop(ACTIVE_KEY, None)
                elif not entry:
                    messages.error(request, 'Hero not found. The default hero cannot be deleted.')
                    return redirect(request.path)
                elif action == 'activate':
                    current[ACTIVE_KEY] = selected_id
                else:
                    current[LIBRARY_KEY] = [h for h in entries if h['id'] != selected_id]
                    if current.get(ACTIVE_KEY) == selected_id:
                        current.pop(ACTIVE_KEY, None)
                locked.extra = current
                locked.save(update_fields=['extra', 'updated_at'])
            messages.success(request, 'Homepage hero updated.')
            return redirect(request.path)
        else:
            messages.error(request, 'Invalid action.')
    active = extra.get(ACTIVE_KEY, 'default')
    return render(request, 'dashboard/cms/homepage_heroes.html', _base_context(request, title='Homepage heroes', active='homepage', section=section, heroes=heroes, active_hero=active, form=form, editing=editing))
