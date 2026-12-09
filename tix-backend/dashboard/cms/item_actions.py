"""Small CMS item actions kept separate so URLconf always resolves."""

from __future__ import annotations

from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from cms.models import SectionItem

from dashboard.auth import admin_required


@admin_required
@require_POST
def section_item_toggle_visibility(request, pk):
    # Import here to avoid circular imports during URL loading.
    from dashboard.cms.views import (
        _catalog_section_blocks_item_crud,
        _section_admin_redirect,
    )

    item = get_object_or_404(SectionItem.objects.select_related('section__page'), pk=pk)
    page = item.section.page
    section = item.section
    if _catalog_section_blocks_item_crud(section, page, item):
        messages.error(request, 'This catalog row cannot be toggled from CMS.')
        return _section_admin_redirect(page, section, request=request)
    item.is_visible = not item.is_visible
    item.save(update_fields=['is_visible', 'updated_at'])
    messages.success(request, 'Component visibility updated.')
    return _section_admin_redirect(page, section, request=request)
