from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from zoneinfo import ZoneInfo
from api.models import Event
from cms.models import SitePage, LiveContentModule, EventLifecycle, BlogPost
from cms.live_modules import save_module, set_lifecycle, render_modules
from cms.editorial import EditorialError
from cms.seo_routes import PUBLIC_TYPES
from dashboard.auth import admin_required
from dashboard.views import _base_context


@admin_required
def live_content(request):
    page_id = request.GET.get('page_id','')
    page = SitePage.objects.filter(pk=page_id).first() if page_id.isdigit() else None
    if request.method == 'POST':
        try:
            if request.POST.get('action') == 'connect_article':
                from cms.live_modules import connect_article
                connected=connect_article(request.POST.get('post_id'),request.dashboard_user)
                return redirect(reverse('dashboard:live-content')+'?page_id='+str(connected.pk))
            if request.POST.get('action') == 'lifecycle':
                def date(key):
                    value=request.POST.get(key,''); parsed=parse_datetime(value) if value else None
                    if value and not parsed: raise EditorialError('Enter a valid date and time.')
                    return parsed.replace(tzinfo=ZoneInfo('Asia/Dubai')) if parsed and parsed.tzinfo is None else parsed
                set_lifecycle(request.POST.get('event_id'),request.dashboard_user,request.POST.get('status'),
                              request.POST.get('reason',''),date('start'),date('end'))
                messages.success(request,'Event module state updated. Catalogue bookings were not changed.')
            elif page:
                data=request.POST.dict(); data['event_ids']=request.POST.getlist('event_ids')
                data['is_visible']=request.POST.get('is_visible') == 'on'
                save_module(page.pk,request.dashboard_user,data,request.POST.get('module_id') or None)
                messages.success(request,'Module saved. Published pages display it after cache refresh.')
            else: raise EditorialError('Choose a page first.')
        except (EditorialError,ValidationError,ValueError,Event.DoesNotExist,BlogPost.DoesNotExist,LiveContentModule.DoesNotExist) as exc:
            messages.error(request,str(exc))
        return redirect(request.get_full_path())
    preview_state=request.GET.get('preview_state','')
    if preview_state not in ('sold_out','stale','ended'):preview_state=None
    search=request.GET.get('q','').strip()
    pages=SitePage.objects.filter(page_type__in=PUBLIC_TYPES)
    if search: pages=pages.filter(Q(title__icontains=search)|Q(slug__icontains=search))
    articles=BlogPost.objects.filter(is_published=True)
    if search:articles=articles.filter(Q(title__icontains=search)|Q(slug__icontains=search))
    modules=list(page.live_modules.all()) if page else []
    selected={identifier for m in modules for identifier in m.event_ids}
    event_search=request.GET.get('event_q','').strip()
    events=Event.objects.all()
    if event_search: events=events.filter(Q(match_name__icontains=event_search)|Q(event_id=event_search))
    else:
        from django.utils import timezone
        events=events.filter(Q(match_date__gte=timezone.now())|Q(pk__in=selected))
    event_choices=list(events.order_by('match_date')[:100])
    missing=selected-{str(e.pk) for e in event_choices}
    event_choices+=list(Event.objects.filter(pk__in=missing))
    return render(request,'dashboard/cms/live_content.html',_base_context(request,
        title='Live content',active='live-content',workspace=True,cms_page=page,pages=pages.order_by('title')[:100],
        articles=articles.order_by('-published_at')[:100],
        search=search,event_search=event_search,modules=modules,module_kinds=LiveContentModule.KINDS,
        event_choices=event_choices,lifecycle_states=EventLifecycle._meta.get_field('status').choices,
        lifecycle_rows=EventLifecycle.objects.select_related('event').order_by('-updated_at')[:20],
        preview_state=preview_state or '',preview_en=render_modules(page,'en',preview_state=preview_state) if page else None,preview_ar=render_modules(page,'ar',preview_state=preview_state) if page else None))
