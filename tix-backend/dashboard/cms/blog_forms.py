from __future__ import annotations

from django import forms
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from cms.models import BlogPost
from cms.rich_text import rich_text_to_plain_text, sanitize_blog_html
from dashboard.cms.forms import _style
from dashboard.cms.image_upload import ImageUploadFormMixin

EXCERPT_AUTO_LENGTH = 180


def _auto_excerpt(html: str) -> str:
    text = ' '.join(rich_text_to_plain_text(html).split())
    if len(text) <= EXCERPT_AUTO_LENGTH:
        return text
    return text[:EXCERPT_AUTO_LENGTH].rsplit(' ', 1)[0].rstrip('.,;:') + '…'


class BlogPostForm(ImageUploadFormMixin, forms.ModelForm):
    cms_image_upload_fields = ('image_url',)

    class Meta:
        model = BlogPost
        fields = (
            'title',
            'slug',
            'content_html',
            'excerpt',
            'href',
            'image_url',
            'category_label',
            'category_slug',
            'topic_label',
            'author_name',
            'author_bio',
            'published_at',
            'is_featured',
            'is_published',
            'sort_order',
            'seo_title',
            'seo_description',
        )
        labels = {
            'category_label': 'Category badge',
            'category_slug': 'Category slug',
            'topic_label': 'Image overlay tag',
            'author_name': 'Author',
            'href': 'Custom link',
            'is_featured': 'Feature on /blog page 1',
            'is_published': 'Published',
            'seo_title': 'SEO title',
            'seo_description': 'Meta description',
        }
        widgets = {
            'content_html': forms.Textarea(attrs={'rows': 18, 'aria-describedby': 'be-body-help'}),
            'excerpt': forms.Textarea(attrs={'rows': 3}),
            'author_bio': forms.Textarea(attrs={'rows': 3}),
            'seo_description': forms.Textarea(attrs={'rows': 3}),
            'published_at': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from cms.blog_translations import FIELDS, blog_locale_values
        translated = blog_locale_values(self.instance) if self.instance.pk else {}
        self.arabic_pairs = []
        for field in FIELDS:
            name = 'ar_' + field
            value = translated.get(field, '')
            if value == getattr(self.instance, field, ''):
                value = ''
            self.fields[name] = forms.CharField(required=False, strip=False, label=self.fields[field].label or field.replace('_', ' ').capitalize(),
                initial=value, widget=forms.Textarea(attrs={'rows': 6 if field == 'content_html' else 3, 'lang': 'ar', 'dir': 'rtl'}))
            self.arabic_pairs.append({'label': self.fields[name].label, 'english': self[field].value() or '', 'arabic': self[name]})
        _style(self)
        self.fields['slug'].required = False
        self.fields['sort_order'].required = False
        self.fields['image_url'].label = 'Featured image URL'

    def clean_slug(self):
        slug = slugify(self.cleaned_data.get('slug') or '')
        if not slug:
            slug = slugify(self.cleaned_data.get('title') or '')[:120]
        if slug in ('page', 'topic'):
            raise forms.ValidationError(f'"{slug}" is reserved for blog navigation. Choose another slug.')
        if slug:
            clash = BlogPost.objects.filter(slug=slug)
            if self.instance.pk:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise forms.ValidationError('That slug is already used by another post.')
        return slug

    def clean_content_html(self):
        return sanitize_blog_html(self.cleaned_data.get('content_html'))

    def clean_href(self):
        href = (self.cleaned_data.get('href') or '').strip()
        if href and not (href.startswith('/') or href.startswith('http://') or href.startswith('https://')):
            raise forms.ValidationError('Use a site path such as /blog/my-post or a full http(s) URL.')
        return href

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('slug'):
            self.add_error('slug', 'Enter a slug or a title to generate one.')
        if not (cleaned.get('excerpt') or '').strip() and cleaned.get('content_html'):
            cleaned['excerpt'] = _auto_excerpt(cleaned['content_html'])
        if cleaned.get('is_published') and not cleaned.get('published_at'):
            cleaned['published_at'] = timezone.localdate()
        if cleaned.get('sort_order') is None:
            cleaned['sort_order'] = 0
        slug = cleaned.get('slug') or ''
        old_slug = self.instance.slug if self.instance.pk else ''
        href = cleaned.get('href') or ''
        if old_slug and href == f'/blog/{old_slug}' and slug != old_slug:
            cleaned['href'] = ''
        if 'ar_content_html' in cleaned:
            cleaned['ar_content_html'] = sanitize_blog_html(cleaned['ar_content_html'])
        return cleaned

    def save(self, commit=True):
        post = super().save(commit=False)
        if commit:
            with transaction.atomic():
                post.save()
                from cms.blog_translations import FIELDS, OBJECT_TYPE
                from cms.models import LocaleString
                for field in FIELDS:
                    name = 'ar_' + field
                    if name in self.data and (self.cleaned_data.get(name, '') or LocaleString.objects.filter(object_type=OBJECT_TYPE, object_id=str(post.pk), field_name=field, locale='ar').exists()):
                        LocaleString.objects.update_or_create(object_type=OBJECT_TYPE, object_id=str(post.pk),
                            field_name=field, locale='ar', defaults={'value': self.cleaned_data.get(name, '')})
                actor = getattr(self.upload_request, 'dashboard_user', None)
                if actor is not None:
                    from cms.bilingual import literal_arabic_pairs, save_arabic_seed_shared
                    literals = literal_arabic_pairs(self.cleaned_data.get('ar_' + field, '') for field in FIELDS)
                    if literals:
                        save_arabic_seed_shared(actor, literals)
                if post.is_featured and post.is_published:
                    BlogPost.objects.filter(is_featured=True, is_published=True).exclude(pk=post.pk).update(is_featured=False)
        return post
