"""Company page directory presentation and draft creation."""
from urllib.parse import urljoin

from django import forms
from django.conf import settings
from django.db.models import Count, Prefetch, Q
from django.urls import reverse

from cms.models import PageSection, SitePage
from cms.content.company_pages import COMPANY_PAGE_SLUGS

PAGE_DETAILS = {
    'about-us': ('Company information, our mission and what we do.', 'building', 'blue'),
    'faqs': ('Frequently asked questions for customers.', 'help', 'purple'),
    'contact-us': ('Contact information, support details and office addresses.', 'mail', 'green'),
    'whatsapp-support': ('WhatsApp support information and quick help.', 'chat', 'green'),
    'track-order': ('Track ticket orders with a reference number.', 'truck', 'orange'),
    'sell-tickets': ('Information for ticket sellers and partnerships.', 'ticket', 'blue'),
    'blog': ('Latest news, updates and articles.', 'document', 'purple'),
    'careers': ('Career opportunities and job openings.', 'people', 'red'),
}


def storefront_page_url(slug):
    base = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/'
    return urljoin(base, 'en/' + slug)


def company_directory_rows():
    pages = {page.slug: page for page in SitePage.objects.filter(page_type=SitePage.TYPE_CONTENT).exclude(slug='blog').filter(Q(extra__seo_only__isnull=True) | Q(extra__seo_only=False)).annotate(
        section_count=Count('sections'),
    ).prefetch_related(Prefetch('sections', queryset=PageSection.objects.exclude(background_image_url='').only(
        'id', 'page_id', 'background_image_url', 'sort_order',
    ).order_by('sort_order', 'id'), to_attr='thumbnail_sections'))}
    slugs = [slug for slug in [*COMPANY_PAGE_SLUGS, *sorted(set(pages) - set(COMPANY_PAGE_SLUGS))] if slug != 'blog']
    rows = []
    for slug in slugs:
        page = pages.get(slug)
        description, icon, tone = PAGE_DETAILS.get(slug, ('Custom company page and supporting content.', 'document', 'blue'))
        image = ''
        if page:
            image = page.seo_image_url or (page.thumbnail_sections[0].background_image_url if page.thumbnail_sections else '')
        rows.append({'slug': slug, 'page': page, 'title': page.title if page else {'faqs': 'FAQs', 'whatsapp-support': 'WhatsApp Support'}.get(slug, slug.replace('-', ' ').title()),
                     'description': description, 'icon': icon, 'tone': tone, 'image': image,
                     'status': 'published' if page and page.is_published else 'draft',
                     'preview_url': storefront_page_url(slug) if page and page.is_published else reverse('dashboard:company-page-editor', args=[slug]),
                     'section_count': page.section_count if page else 0})
    return rows


class CompanyPageCreateForm(forms.ModelForm):
    class Meta:
        model = SitePage
        fields = ('title', 'slug', 'seo_description')
        labels = {'slug': 'URL slug', 'seo_description': 'Search description (optional)'}
        widgets = {'seo_description': forms.Textarea(attrs={'rows': 3})}
        help_texts = {'slug': 'Use a unique path, such as our-partners. New pages start as drafts.'}

    def clean_slug(self):
        value = self.cleaned_data['slug'].lower()
        if value in {'new', 'admin', 'api', 'en', 'ar', 'login', 'logout', '1boxoffice'}:
            raise forms.ValidationError('Choose a different URL slug.')
        return value

    def save(self, commit=True):
        page = super().save(commit=False)
        page.page_type = SitePage.TYPE_CONTENT
        page.is_published = False
        page.extra = {'ui_only': True, 'cms_preserved': True}
        if commit:
            page.save()
        return page
