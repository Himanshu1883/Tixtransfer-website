"""Reusable sections use the existing CMS page, section and item storage."""
from copy import deepcopy

from django.db import transaction
from cms.models import LocaleString, PageSection, SectionItem, SitePage
from cms.ordering import next_sort_order
from cms.preserve import mark_cms_preserved
from cms.slugs import unique_slug


def common_sections_page():
    page, _ = SitePage.objects.get_or_create(
        slug='cms-common-sections',
        defaults={'title': 'Common Sections', 'page_type': SitePage.TYPE_SECTION_LIBRARY, 'is_published': False},
    )
    if page.page_type != SitePage.TYPE_SECTION_LIBRARY or page.is_published:
        raise ValueError('The common-section library must be an unpublished internal page.')
    return page


@transaction.atomic
def copy_sections(sections, destination):
    """Append independent copies, preserving content, cards, images and source order."""
    SitePage.objects.select_for_update().get(pk=destination.pk)
    position = next_sort_order(destination.sections.all())
    copies = []
    translated_ids = {'cms.page_section': {}, 'cms.section_item': {}}
    for source in sections:
        extra = mark_cms_preserved(deepcopy(source.extra or {}))
        extra['copied_from_section_id'] = source.pk
        if source.key == 'faqs' or extra.get('template_key') == 'faqs':
            extra['layout'] = 'faq'
        copied = PageSection.objects.create(
            page=destination,
            key=unique_slug(destination.sections.all(), source.key[:48], field='key'),
            heading=source.heading, subheading=source.subheading, body=source.body,
            cta_label=source.cta_label, cta_href=source.cta_href,
            background_image_url=source.background_image_url,
            is_visible=source.is_visible, sort_order=position, extra=extra,
        )
        translated_ids['cms.page_section'][str(source.pk)] = str(copied.pk)
        for item in source.items.all():
            copied_item = SectionItem.objects.create(
                section=copied, title=item.title, subtitle=item.subtitle, body=item.body,
                slug=item.slug, href=item.href, image_url=item.image_url, bg_image=item.bg_image,
                badge=item.badge, is_visible=item.is_visible, sort_order=item.sort_order,
                extra=mark_cms_preserved(deepcopy(item.extra or {})),
            )
            translated_ids['cms.section_item'][str(item.pk)] = str(copied_item.pk)
        copies.append(copied)
        position += 10
    for object_type, mapping in translated_ids.items():
        for text in LocaleString.objects.filter(object_type=object_type, object_id__in=mapping):
            LocaleString.objects.create(object_type=object_type, object_id=mapping[text.object_id],
                                        field_name=text.field_name, locale=text.locale, value=text.value)
    destination.save(update_fields=['updated_at'])
    return copies
