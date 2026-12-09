import json
import uuid
from urllib.parse import urlsplit
from django import forms
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from dashboard.auth import admin_only_required
from dashboard.views import _base_context
from dashboard.cms.forms import _style
from dashboard.cms.image_upload import ImageUploadFormMixin
from dashboard.storefront_settings import safe_url
from cms.ordering import move_ordered, next_sort_order
from cms.models import SectionItem, PageSection
from api.views.events import EventViewSet
from api.services.search import event_search_q
from cms.event_lifecycle import upcoming_events
from storefront.models import GuideEntry
from storefront.homepage import SECTIONS, ensure_section, materialize, section_specs
from storefront.builders import build
from storefront.jobs import defer_rebuilds


class SectionSettings(forms.Form):
    heading = forms.CharField(max_length=255)
    body = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
    sort_order = forms.IntegerField(min_value=0, max_value=999, required=False, help_text='Lower numbers appear first on the homepage.')
    cta_label = forms.CharField(max_length=128, required=False, label='View-all link label')
    cta_href = forms.CharField(max_length=512, required=False, label='View-all destination')
    visible = forms.BooleanField(required=False)
    mode = forms.ChoiceField(choices=[('automatic', 'Automatic catalog selection'), ('manual', 'My selected cards')])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class CardForm(ImageUploadFormMixin, forms.Form):
    cms_image_upload_fields = ('image',)
    href = forms.CharField(max_length=512, required=False, label='Link destination')

    def clean_href(self):
        return safe_url(self.cleaned_data['href'])

    reference = forms.CharField(required=False)
    title = forms.CharField(max_length=255, required=False)
    subtitle = forms.CharField(max_length=255, required=False)
    body = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
    image = forms.CharField(max_length=1024, required=False)

    def clean_image(self):
        return safe_url(self.cleaned_data['image'])


def choices_for(key, query):
    SECTIONS = section_specs()
    title, kind, group, limit = SECTIONS[key]
    if kind == 'guides':
        rows = GuideEntry.objects.filter(kind=group)
        if query: rows = rows.filter(name__icontains=query)
        choices = [(row.path, row.name) for row in rows.order_by('name', 'pk')[:60]]
        if key == 'categories' and (not query or query.casefold() in 'concerts'):
            choices.append(('directory:artists', 'Concerts'))
        return choices
    if kind == 'events':
        rows = upcoming_events(EventViewSet.queryset.all())
        if query: rows = rows.filter(event_search_q(query))
        from storefront.taxonomy import football_events_q, music_events_q, other_sports_q
        if group: rows = rows.filter({'football': football_events_q, 'music': music_events_q, 'sport': other_sports_q}[group]())
        return [(str(row.pk), row.match_name) for row in rows.order_by('match_date', 'pk')[:60]]
    return []


@admin_only_required
def homepage_sections(request):
    if request.method == 'POST' and request.POST.get('action') == 'create_section':
        title = request.POST.get('title','').strip()
        if not title or len(title) > 255:
            messages.error(request,'Enter a section title of up to 255 characters.')
        elif len(section_specs()) >= 28:
            messages.error(request,'You have reached the section limit. Hide or reuse an existing section.')
        else:
            with transaction.atomic(), defer_rebuilds():
                page = ensure_section('hero').page
                type(page).objects.select_for_update().get(pk=page.pk)
                key = 'custom-' + uuid.uuid4().hex[:12]
                PageSection.objects.create(page=page,key='tt-'+key,heading=title,sort_order=160,extra={'mode':'manual'})
            messages.success(request,'Section created. Add your cards below.')
            return redirect(reverse('dashboard:storefront-homepage')+'?section='+key)
        return redirect('dashboard:storefront-homepage')
    SECTIONS = section_specs()
    key = request.POST.get('section') or request.GET.get('section', 'competitions')
    if key not in SECTIONS: raise Http404()
    data = build('en/home')
    current = data['sections'][key]
    query = request.GET.get('q', '')[:120]
    if request.method == 'POST':
        try:
            with transaction.atomic(), defer_rebuilds():
                section = ensure_section(key)
                # Lock this editor's parent row so concurrent reorder/add operations serialize.
                section = type(section).objects.select_for_update().get(pk=section.pk)
                current = build('en/home')['sections'][key]
                action = request.POST.get('action')
                if action == 'delete_section':
                    if not key.startswith('custom-'): raise ValueError('Built-in sections can be hidden, not deleted.')
                    section.delete()
                    messages.success(request,'Custom section removed.')
                    return redirect('dashboard:storefront-homepage')
                if action == 'settings':
                    form = SectionSettings(request.POST)
                    if not form.is_valid(): raise ValueError('Check the section heading and display settings: ' + '; '.join(str(error) for errors in form.errors.values() for error in errors))
                    values = form.cleaned_data
                    if values['mode'] == 'manual': materialize(section, key, current['items'])
                    section.heading = values['heading']; section.body = values['body']; section.is_visible = values['visible']
                    section.sort_order = values['sort_order'] if values['sort_order'] is not None else section.sort_order
                    section.cta_label = values['cta_label']; section.cta_href = safe_url(values['cta_href'])
                    section.extra = {**section.extra, 'mode': values['mode']}
                    section.save()
                else:
                    materialize(section, key, current['items'])
                    ref = request.POST.get('reference', '')
                    if action == 'add':
                        form = CardForm(request.POST, request.FILES, upload_request=request)
                        if not form.is_valid(): raise ValueError('; '.join(str(error) for errors in form.errors.values() for error in errors))
                        values = form.cleaned_data
                        if SECTIONS[key][1] == 'links' and not values['href']: raise ValueError('Enter a destination for this link.')
                        kind, group = SECTIONS[key][1:3]
                        if section.items.count() >= SECTIONS[key][3]: raise ValueError('This section is full. Remove a card before adding another.')
                        if kind in ('guides', 'events'):
                            # Validate against the full matching catalog, independent of search-page limits.
                            if kind == 'guides':
                                source = GuideEntry.objects.filter(pk=ref, kind=group).first()
                                if key == 'categories' and ref == 'directory:artists':
                                    title, subtitle, image = 'Concerts', 'Music', ''
                                elif source is None:
                                    raise ValueError('Choose a valid catalog card for this section.')
                                else:
                                    title, subtitle, image = source.name, source.detail, source.image
                            else:
                                source = upcoming_events(EventViewSet.queryset.all()).filter(pk=ref).first()
                                if source is None: raise ValueError('Choose an upcoming event.')
                                if group:
                                    from storefront.homepage import event_kind
                                    from api.serializers import EventListSerializer
                                    if event_kind(EventListSerializer(source).data) != group: raise ValueError('Choose an event from this section category.')
                                title, subtitle, image = source.match_name, '', source.bg_image
                            if section.items.filter(extra__ref=ref).exists(): raise ValueError('That card is already in this section.')
                        else:
                            ref = 'text:' + uuid.uuid4().hex
                            title, subtitle, image = '', '', ''
                            if not values['title']: raise ValueError('Enter a title for this card.')
                        SectionItem.objects.create(section=section, title=values['title'] or title,
                            subtitle=values['subtitle'] or subtitle, body=values['body'], image_url=values['image'] or image,
                            href=values['href'], sort_order=next_sort_order(section.items.all()), extra={'ref': ref, 'image_override': bool(values['image'])})
                    else:
                        item = section.items.filter(extra__ref=ref).first()
                        if not item: raise ValueError('Card no longer exists. Reload this section.')
                        if action == 'remove': item.delete()
                        elif action in ('up', 'down'): move_ordered(item, action)
                        elif action == 'update':
                            form = CardForm(request.POST, request.FILES, upload_request=request)
                            if not form.is_valid(): raise ValueError('; '.join(str(error) for errors in form.errors.values() for error in errors))
                            values = form.cleaned_data
                            if not values['title']: raise ValueError('Enter a card title.')
                            if SECTIONS[key][1] == 'links' and not values['href']: raise ValueError('Enter a destination for this link.')
                            item.href=values['href']
                            item.extra={**item.extra,'image_override':bool(values['image']) and (values['image'] != item.image_url or item.extra.get('image_override',False))}
                            item.title=values['title'];item.subtitle=values['subtitle'];item.body=values['body'];item.image_url=values['image'];item.save()
                        else: raise ValueError('Choose a valid action.')
                if key == 'why':
                    for item in section.items.all():
                        if item.body and not item.body.startswith('/en/'):
                            raise ValueError('Destination links must start with /en/.')
                if len(json.dumps({'data': build('en/home')}, cls=DjangoJSONEncoder, separators=(',', ':')).encode()) > 50_000:
                    raise ValueError('There is too much content for one homepage. Remove a few cards or shorten the text.')
            messages.success(request, 'Homepage saved. Changes will appear after the background refresh.')
            return redirect(reverse('dashboard:storefront-homepage') + '?section=' + key)
        except (ValueError, forms.ValidationError) as exc:
            messages.error(request, str(exc))
            data = build('en/home');current = data['sections'][key]
    settings_form = SectionSettings(initial={'heading':current['heading'], 'body':current['body'], 'visible':current['visible'], 'mode':current['mode'], 'sort_order':current['sort_order'], 'cta_label':current['cta_label'], 'cta_href':current['cta_href']})
    hidden_fields = set()
    if key != 'why' and not key.startswith('custom-'): hidden_fields.add('body')
    if current['kind'] == 'links' or key == 'hero': hidden_fields.add('sort_order')
    if current['kind'] not in ('guides','events') and not key.startswith('custom-'): hidden_fields.update(('cta_label','cta_href'))
    if current['kind'] == 'personal': hidden_fields.add('mode')
    from django.conf import settings
    preview_url = urlsplit(settings.STOREFRONT_REVALIDATE_URL)._replace(path='/en',query='',fragment='').geturl() if settings.STOREFRONT_REVALIDATE_URL else ''
    from storefront.models import PageSnapshot
    publication = PageSnapshot.objects.filter(pk='en/home').first()
    return render(request, 'dashboard/storefront_homepage.html', _base_context(request,
        active='storefront-homepage', preview_url=preview_url, is_custom=key.startswith('custom-'), publication=publication, section_key=key, current=current, settings_form=settings_form, settings_fields=[field for field in settings_form if field.name not in hidden_fields], settings_hidden=[field for field in settings_form if field.name in hidden_fields], show_image=current['kind'] in ('guides','events') or key == 'hero' or key.startswith('custom-'),
        section_links=[{'key':k,'title':v[0], 'visible':data['sections'][k]['visible'], 'count':len(data['sections'][k]['items'])} for k,v in SECTIONS.items()],
        choices=choices_for(key,query), query=query, limit=SECTIONS[key][3], is_catalog=current['kind'] in ('guides','events')))
