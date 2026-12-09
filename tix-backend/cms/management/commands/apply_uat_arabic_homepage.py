"""UAT review (Arabic homepage): the client's approved Arabic copy, written as CMS translations.

Source: "Feedback on the new 1BoxOffice Arabic homepage" (UAT_1BoxOffice_Review.docx).
Every change is an Arabic LocaleString, as the bilingual editor saves it: the English content is
never touched, the page's Arabic release is marked stale for review, the change is journalled in
SEOChange and the public cache is refreshed. Sections are found by their key on the homepage and
the "Why fans choose" block by its English text on every page, so ids never need to match between
environments. Dry run by default.

    python manage.py apply_uat_arabic_homepage            # report what would change
    python manage.py apply_uat_arabic_homepage --apply    # save it
"""
import json

from django.core.management.base import BaseCommand
from django.db import transaction

from cms.bilingual import EXTRA_TRANSLATION, decode_extra, path_key
from cms.i18n import CMS_PAGE_SECTION, CMS_SECTION_ITEM
from cms.models import LocaleString, PageLocaleRelease, PageSection, SectionItem, SEOChange, SitePage
from cms.public_cache import bump_public_cache

BRAND = 'وان بوكس اوفيس'

# Homepage section key -> Arabic text per field (UAT items 1-9).
HOMEPAGE_SECTIONS = {
    'trust-strip': {'heading': f'لماذا يثق المشجعون في {BRAND}'},
    'featured-events': {'heading': 'عِش حماس الفعاليات القادمة', 'subheading': 'أبرز الفعاليات المطلوبة الآن'},
    'popular-competitions': {'heading': 'اهم البطولات', 'subheading': 'أكبر المحافل الرياضية'},
    'teams': {'heading': 'تصفّح حسب فريق كرة القدم'},
    'brand-story': {
        'subheading': 'متعة الفعاليات المباشرة لا تُضاهى',
        'heading': 'من صافرة البداية إلى آخر نغمة موسيقية نوصلك إلى قلب الحدث.',
        'body': ('على مدار عقدين من الزمن، ساعدنا عشّاق الرياضة والترفيه على حضور فعالياتهم المفضّلة. '
                 'تذاكر موثوقة، وفريق دعم حقيقي جاهز لمساعدتك، ووعد نقدّمه مع كل طلب: مقعدك بانتظارك.'),
    },
    'stats': {'subheading': 'ثقة عالمية اكتسبناها عن جدارة',
              'heading': 'منصة بيع تذاكر مصمّمة لتمنحك أفضل تجارب الفعاليات المباشرة'},
    'hospitality': {
        # Exactly as the client wrote it, ".9" included.
        'body': ('اكتشف باقات الضيافة الحصرية لمباريات كرة القدم، وباقات الفورمولا 1، والمقاعد.9 المميزة للحفلات '
                 'الموسيقية. تختلف الباقات والخدمات المشمولة حسب كل عرض ومدى توفرها.'),
        'cta_label': 'استفسر عن باقات الضيافة',
    },
}
# Hospitality benefits, in display order.
HOSPITALITY_ITEMS = [
    'صالات ضيافة لمباريات كرة القدم تشمل خدمات الطعام ومقاعد مريحة ومبطنة.',
    'باقات الفورمولا 1 التي تشمل مقاعد المدرجات والدخول إلى منطقة البادوك.',
    'مقاعد مميزة ومقصورات خاصة للحفلات الموسيقية.',
]

# "Why fans choose" block (UAT table), matched by its English text on every page that has it.
WHY_US_SECTION = {
    'Why Fans Choose 1BoxOffice for Football Tickets': {
        'heading': f'لماذا يثق المشجعون بوان بوكس اوفيس لشراء تذاكر مباريات كرة القدم؟',
        'subheading': f'لماذا يختار المشجعون {BRAND}؟',
    },
}
WHY_US_ITEMS = {
    '150% Ticket Guarantee': ('ضمان التذاكر بنسبة 150%', 'كل طلب شراء مشمول بضماننا الرائد في قطاع بيع التذاكر.'),
    'Fast, Verified Delivery': ('تسليم سريع وتذاكر موثوقة', 'تذاكر تم التحقق من صحتها، تصلك في الموعد المحدد، في كل مرة.'),
    'Rated Great on Trustpilot': ('تقييم ممتاز على تراست بايلوت (Trustpilot)', 'آلاف التقييمات من فئة خمس نجوم قدّمها مشجعون حقيقيون.'),
    '24/7 Fan Support': ('دعم متواصل للمشجعين على مدار الساعة', 'فريق دعم حقيقي جاهز لمساعدتك عبر الدردشة المباشرة والبريد الإلكتروني وواتساب، في أي وقت.'),
    'SSL Secure Checkout': ('دفع آمن بتقنية SSL', 'تشفير بمستوى الأمان المصرفي لحماية جميع معاملاتك المالية.'),
    'Trusted Since 2006': ('ثقة تمتد منذ عام 2006', 'أكثر من 20 عاماً من مساعدة المشجعين على الحصول على المقاعد التي يرغبون بها.'),
}

# Football club panels (homepage "trending teams"): every league's button, in Arabic (UAT item 6).
EMPTY_LABEL = 'ستظهر روابط الأندية عند إضافة المباريات.'
# Buttons the client wrote out word for word (used as given).
PANEL_CTAS = {
    'Champions League Tickets': 'عرض جميع تذاتكر دوري أبطال أوروبا',
}
# The Arabic panel headings the storefront shows today, for panels whose heading is translated
# outside this section (the shared catalog names) rather than in its own Arabic text.
PANEL_HEADINGS = {
    'English Premier League Tickets': 'تذاكر الدوري الإنجليزي الممتاز',
    'La Liga Tickets': 'تذاكر الدوري الإسباني',
    'Serie A Tickets': 'تذاكر الدوري الإيطالي',
    'Bundesliga Tickets': 'تذاكر الدوري الألماني',
    'Champions League Tickets': 'تذاكر دوري أبطال أوروبا',
    'Ligue 1 Tickets': 'تذاكر الدوري الفرنسي',
    'Europa League Tickets': 'تذاكر الدوري الأوروبي',
}


def norm(text):
    return ' '.join(str(text or '').split()).casefold()


class Command(BaseCommand):
    help = 'Apply the UAT-approved Arabic homepage copy as CMS translations (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the changes (default: report only).')

    def handle(self, *args, **options):
        self.changes = {}  # (object_type, object_id) -> {field: value}
        self.pages = {}    # page_id -> [(label, before, after)]
        homepage = SitePage.homepage()
        if homepage is None:
            self.stderr.write('No homepage found.')
            return
        sections = {s.key: s for s in PageSection.objects.filter(page=homepage)}
        for key, fields in HOMEPAGE_SECTIONS.items():
            section = sections.get(key)
            if section is None:
                self.stdout.write(self.style.WARNING(f'homepage has no "{key}" section; skipped'))
                continue
            for field, value in fields.items():
                self.set(CMS_PAGE_SECTION, section, field, value, f'{key}.{field}')
        hospitality = sections.get('hospitality')
        if hospitality:
            for item, value in zip(SectionItem.objects.filter(section=hospitality).order_by('sort_order', 'id'), HOSPITALITY_ITEMS):
                self.set(CMS_SECTION_ITEM, item, 'title', value, f'hospitality item {item.pk}')
        # Matched ignoring case and spacing: some pages store "Why Fans Choose 1boxoffice For Football
        # Tickets", and MySQL's text comparison is case-insensitive anyway.
        why_sections = {norm(k): v for k, v in WHY_US_SECTION.items()}
        why_items = {norm(k): v for k, v in WHY_US_ITEMS.items()}
        for section in PageSection.objects.filter(heading__icontains='Why Fans Choose'):
            fields = why_sections.get(norm(section.heading))
            if not fields:
                continue
            for field, value in fields.items():
                self.set(CMS_PAGE_SECTION, section, field, value, f'why-us.{field}')
            for item in SectionItem.objects.filter(section=section):
                pair = why_items.get(norm(item.title))
                if not pair:
                    continue
                title, body = pair
                self.set(CMS_SECTION_ITEM, item, 'title', title, f'why-us item "{item.title}"')
                self.set(CMS_SECTION_ITEM, item, 'body', body, f'why-us item "{item.title}" body')
        teams = sections.get('trending-teams')
        if teams:
            self.league_panels(teams)

        total = sum(len(fields) for fields in self.changes.values())
        if not options['apply']:
            self.stdout.write(self.style.WARNING(f'{total} Arabic field(s) would change. Re-run with --apply.'))
            return
        with transaction.atomic():
            for (object_type, object_id), fields in self.changes.items():
                for field, value in fields.items():
                    LocaleString.objects.update_or_create(object_type=object_type, object_id=object_id,
                        field_name=field, locale='ar', defaults={'value': value})
            for page_id, rows in self.pages.items():
                PageLocaleRelease.objects.filter(page_id=page_id, locale='ar').update(status='stale')
                SEOChange.objects.create(page_id=page_id, actor_id='uat-arabic-review', source='uat-arabic-review',
                    before_revision='', after_revision='',
                    changes=[{'field': label, 'before': before, 'after': after} for label, before, after in rows])
        if total:
            transaction.on_commit(bump_public_cache)
        self.stdout.write(self.style.SUCCESS(f'Updated {total} Arabic field(s) on {len(self.pages)} page(s).'))

    def current(self, object_type, object_id, field):
        row = LocaleString.objects.filter(object_type=object_type, object_id=object_id, field_name=field, locale='ar').first()
        return row.value if row else ''

    def set(self, object_type, obj, field, value, label):
        object_id = str(obj.pk)
        before = self.current(object_type, object_id, field)
        if before == value:
            return
        self.changes.setdefault((object_type, object_id), {})[field] = value
        page_id = obj.page_id if object_type == CMS_PAGE_SECTION else obj.section.page_id
        self.pages.setdefault(page_id, []).append((label, before, value))
        self.stdout.write(f'{label}: {before or "(none)"} -> {value}')

    def league_panels(self, section):
        """Each panel's button reads "عرض جميع <its Arabic heading>"; panels with no Arabic heading
        yet are reported, never guessed."""
        object_id = str(section.pk)
        nested = decode_extra(self.current(CMS_PAGE_SECTION, object_id, EXTRA_TRANSLATION))
        before = dict(nested)
        legacy = ((section.extra or {}).get('i18n') or {}).get('ar') or {}
        for panel_key, panel in ((section.extra or {}).get('league_panels') or {}).items():
            if not isinstance(panel, dict):
                continue
            heading = (nested.get(path_key(['league_panels', panel_key, 'heading']))
                       or (((legacy.get('league_panels') or {}).get(panel_key) or {}).get('heading'))
                       or PANEL_HEADINGS.get(str(panel.get('heading') or '').strip()) or '')
            if not heading.strip():
                self.stdout.write(self.style.WARNING(f'league panel "{panel.get("heading")}" has no Arabic heading; button left as is'))
                continue
            nested[path_key(['league_panels', panel_key, 'cta_label'])] = (
                PANEL_CTAS.get(str(panel.get('heading') or '').strip()) or f'عرض جميع {heading.strip()}')
            if panel.get('empty_label'):
                nested[path_key(['league_panels', panel_key, 'empty_label'])] = EMPTY_LABEL
        if nested != before:
            changed = {k: v for k, v in nested.items() if before.get(k) != v}
            for key, value in changed.items():
                self.stdout.write(f'trending-teams {key}: {before.get(key) or "(none)"} -> {value}')
            self.changes.setdefault((CMS_PAGE_SECTION, object_id), {})[EXTRA_TRANSLATION] = json.dumps(nested, ensure_ascii=False)
            self.pages.setdefault(section.page_id, []).extend(
                (f'trending-teams {key}', before.get(key, ''), value) for key, value in changed.items())
