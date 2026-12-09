from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from cms.media_assets import public_image_variants, asset_public_url, persist_cms_media
from cms.models import CmsMediaAsset,CMSWriteAudit
from dashboard.auth import admin_required
from dashboard.cms.image_upload import _validate_image_upload
from dashboard.cms.media_forms import CmsMediaAssetForm
from dashboard.query import paginate, querystring
from dashboard.views import _base_context


@admin_required
def media_library(request):
    queryset = CmsMediaAsset.objects.all()
    search = request.GET.get('q', '').strip()
    if search:
        queryset = queryset.filter(Q(original_name__icontains=search) | Q(title__icontains=search) | Q(title_ar__icontains=search) | Q(rights_owner__icontains=search) | Q(seo_filename__icontains=search) | Q(alt_text__icontains=search))
    file_types = [('image/jpeg', 'JPEG'), ('image/png', 'PNG'), ('image/webp', 'WebP'), ('image/svg+xml', 'SVG'), ('image/gif', 'GIF'), ('image/avif', 'AVIF')]
    kind = request.GET.get('type', '')
    if kind in dict(file_types):
        queryset = queryset.filter(content_type=kind)
    alt = request.GET.get('alt', '')
    if alt == 'missing':
        queryset = queryset.filter(alt_text='', decorative=False)
    elif alt == 'ready':
        queryset = queryset.filter(~Q(alt_text='') | Q(decorative=True))
    sort = request.GET.get('sort', 'recent')
    ordering = {'recent': '-created_at', 'oldest': 'created_at', 'name': 'seo_filename', 'size': '-byte_size'}
    page_obj = paginate(request, queryset.order_by(ordering.get(sort, '-created_at'), 'pk'), per_page=24)
    if request.GET.get('format') == 'json':
        return JsonResponse({'data': [{'id': str(asset.pk), 'title': str(asset),
            'url': asset_public_url(asset, request), 'alt': asset.alt_text,
            'width': asset.width, 'height': asset.height} for asset in page_obj.object_list],
            'page': page_obj.number, 'pages': page_obj.paginator.num_pages})
    stats = CmsMediaAsset.objects.aggregate(total=Count('pk'), size=Sum('byte_size'), missing_alt=Count('pk', filter=Q(alt_text='', decorative=False)), recent=Count('pk', filter=Q(created_at__gte=timezone.now() - timezone.timedelta(days=30))))
    for asset in page_obj.object_list:
        asset.display_url = asset_public_url(asset, request)
    return render(
        request,
        'dashboard/cms/media_list.html',
        _base_context(
            request,
            page_obj=page_obj,
            assets=page_obj.object_list,
            active='cms-media',
            workspace=True, title='Media library', dashboard_today=timezone.localdate(),
            stats=stats, search=search, kind=kind, alt_filter=alt, sort=sort,
            file_types=file_types, querystring=querystring(request),
            result_count=page_obj.paginator.count,
            page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        ),
    )


@admin_required
@require_POST
def media_upload(request):
    """AJAX: upload one image to S3/local storage and create a CmsMediaAsset row."""
    upload = request.FILES.get('file')
    if not upload:
        return JsonResponse({'error': 'No file provided.'}, status=400)
    # Set by upload fields that take an SVG (venue seating maps): stored as checked SVG.
    allow_svg = request.POST.get('allow_svg') == '1'
    try:
        _validate_image_upload(upload, allow_svg=allow_svg)
    except ValidationError as exc:
        return JsonResponse({'error': exc.messages[0] if exc.messages else str(exc)}, status=400)
    asset = persist_cms_media(upload, user=request.user, allow_svg=allow_svg)
    url = asset_public_url(asset, request)
    return JsonResponse(
        {
            'id': str(asset.pk),
            'url': url,
            'seo_filename': asset.seo_filename,
            'original_name': asset.original_name,
        }
    )


@admin_required
def media_edit(request, pk):
    import json
    import logging
    from botocore.exceptions import BotoCoreError, ClientError
    from cms.media_metadata import serialize_media
    asset = get_object_or_404(CmsMediaAsset, pk=pk)
    form = CmsMediaAssetForm(request.POST or None, request.FILES or None, instance=asset, upload_request=request)
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
        except (OSError, ValidationError, BotoCoreError, ClientError):
            logging.getLogger(__name__).exception('Unable to save media asset %s', asset.pk)
            form.add_error(None, 'The image could not be saved to storage. Your saved media is unchanged. Please try again.')
            asset.refresh_from_db()
        else:
            messages.success(request, 'Media updated.')
            return redirect('dashboard:cms-media-edit', pk=asset.pk)
    return render(
        request,
        'dashboard/cms/media_edit.html',
        _base_context(
            request,
            form=form,
            asset=asset,
            asset_url=asset_public_url(asset, request),
            variants=public_image_variants(asset, request),
            metadata_json=json.dumps(serialize_media(asset, request, locale='en')['structured_data'], indent=2, ensure_ascii=False),
            history=CMSWriteAudit.objects.filter(object_type='cms.cmsmediaasset',object_id=str(asset.pk))[:25],
            active='cms-media',
            workspace=True, title='Edit media', dashboard_today=timezone.localdate(),
            search_action='/admin/cms/media/',
        ),
    )
