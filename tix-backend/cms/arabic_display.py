"""Arabic fallback for generated interface copy; never applied to identity or URL fields."""
import re
import hashlib
LABELS = {
'Stadio Brianteo':'ملعب بريانتيو',
'Price unavailable':'السعر غير متاح','From price':'السعر ابتداءً من','Event':'الفعالية',
'Venue':'المكان','Venue to be confirmed':'سيُعلن المكان لاحقاً',
'Search':'بحث','View all':'عرض الكل','Request Ticket':'طلب تذكرة','Request Tickets':'طلب تذاكر',
'Starting from':'ابتداءً من','Categories':'الفئات','Tournaments':'البطولات','Events':'الفعاليات',
'Trending':'الرائج','Sports':'الرياضة','Concerts':'الحفلات','All Events':'جميع الفعاليات','All Games':'جميع المباريات',
'Football Competitions':'بطولات كرة القدم','Top Football Clubs':'أبرز أندية كرة القدم',
'Stadiums & Seating':'الملاعب والمقاعد','Concerts & Comedy':'الحفلات والعروض الكوميدية','Other Events':'فعاليات أخرى',
'Browse by':'تصفح حسب','Tickets by City':'التذاكر حسب المدينة','Company & Help':'الشركة والمساعدة',
'Secure checkout':'دفع آمن','Encrypted payments':'مدفوعات مشفرة','Trusted since 2006':'موثوقون منذ 2006',
'20 years serving fans':'20 عاماً في خدمة الجماهير','Verified marketplace':'سوق موثوق','Every order checked':'كل طلب يخضع للتحقق',
'150% Money-back guarantee':'ضمان استرداد الأموال بنسبة 150٪','Money-back guarantee 150%':'ضمان استرداد الأموال بنسبة 150٪',
'Every order protected':'كل طلب محمي','WhatsApp Support':'الدعم عبر واتساب','Track Order':'تتبع الطلب',
'Sell Tickets':'بيع التذاكر','Blog':'المدونة','Careers':'الوظائف','Home':'الرئيسية','Cities':'المدن',
'Countries':'الدول','Seating plans':'مخططات المقاعد','All sports':'جميع الرياضات',
'Legal & Privacy Policy':'السياسة القانونية والخصوصية','Terms & Conditions':'الشروط والأحكام',
'Boxing':'الملاكمة','Tennis':'التنس','Rugby':'الرغبي','Motorsports':'رياضة المحركات',
'Manchester':'مانشستر','Paris':'باريس','Rome':'روما','Madrid':'مدريد','Munich':'ميونخ',
'London':'لندن','Emirates Stadium':'ملعب الإمارات',
'Arsenal vs Chelsea':'أرسنال ضد تشيلسي',
'EFL Cup':'كأس رابطة الأندية الإنجليزية','Ligue 1':'الدوري الفرنسي 1',
'Privacy Policy': 'سياسة الخصوصية',
'1BoxOffice is committed to protecting and respecting your privacy. View our': 'تلتزم وان بوكس أوفيس بحماية خصوصيتك واحترامها. اطّلع على',
'No events are listed in this city yet. Please check back soon or request tickets.': 'لا توجد فعاليات مدرجة في هذه المدينة حالياً. يرجى العودة قريباً أو طلب التذاكر.',
}
LABELS.update({'This field is required': 'هذا الحقل مطلوب', 'Enter a valid email address': 'أدخل عنوان بريد إلكتروني صالحاً', 'or': 'أو', 'No categories available.': 'لا توجد فئات متاحة.', 'Popular competition categories': 'فئات البطولات الشائعة', 'No upcoming events': 'لا توجد فعاليات قادمة', 'Searching…': 'جارٍ البحث…', 'Search events': 'البحث عن الفعاليات', 'Search team, artist, event or city…': 'ابحث عن فريق أو فنان أو فعالية أو مدينة…', 'No matches found for “{query}”.': 'لم يتم العثور على نتائج لـ «{query}».', 'Tickets': 'التذاكر', 'Buy tickets': 'شراء التذاكر', 'Breadcrumb': 'مسار التنقل', 'Based on {count} reviews': 'بناءً على {count} من التقييمات', 'Hide info panel': 'إخفاء لوحة المعلومات', 'Show info panel': 'إظهار لوحة المعلومات', 'Event listing view': 'طريقة عرض الفعاليات', 'Cards': 'بطاقات', 'List': 'قائمة', 'Filter by {label}': 'تصفية حسب {label}', 'No options': 'لا توجد خيارات', 'Clear {label}': 'مسح {label}', 'Date': 'التاريخ', 'Search months…': 'ابحث عن الأشهر…', 'Location': 'الموقع', 'Search cities or venues…': 'ابحث عن المدن أو الملاعب…', 'Team': 'الفريق', 'Search teams…': 'ابحث عن الفرق…', 'Show more': 'عرض المزيد', '({count} more)': '({count} إضافية)', 'Live events': 'الفعاليات المباشرة', '{title} background': 'خلفية {title}', 'No fixtures match your filters.': 'لا توجد مباريات تطابق عوامل التصفية.', 'Clear filters': 'مسح عوامل التصفية', 'No data found': 'لم يتم العثور على بيانات'})
from functools import lru_cache
from pathlib import Path
import json

@lru_cache(maxsize=1)
def display_seed():
    # Shared labels work for generated catalogue content too, without a DB seed/query.
    root = Path(__file__).parent / 'locale_data/ar'
    import gzip
    labels = dict(json.loads(gzip.decompress((root / 'content_seed.json.gz').read_bytes()))['pairs'])
    for name in ('navigation_display', 'footer_display', 'catalog_labels', 'champions_league', 'premier_league', 'release_labels', 'recovered_content', 'common_sections'):
        labels.update(json.loads((root / f'{name}.json').read_text(encoding='utf-8')).get('labels', {}))
    labels.update(json.loads((root / 'editor_labels.json').read_text(encoding='utf-8')))
    labels.update(json.loads((root / 'sell-venues-cities-seed.json').read_text(encoding='utf-8')))
    labels.update(json.loads((root / 'sitewide-followup-seed.json').read_text(encoding='utf-8')))
    labels.update(json.loads((root / 'sandbox-ui-seed.json').read_text(encoding='utf-8')))
    from cms.management.commands.import_legacy_arabic import normalized_pairs
    return {**normalized_pairs(labels), **labels}

_LOOKUP = {k.casefold():v for k,v in LABELS.items()}

def arabic_display(text):
    value = text.strip()
    if value in display_seed():
        return display_seed()[value]
    if value.casefold() in _LOOKUP:
        return _LOOKUP[value.casefold()]
    date_label = localize_date_label(value)
    if date_label != value:
        return date_label
    time_label = re.fullmatch(r'(\d{1,2}:\d{2})\s+(AM|PM)', value, re.I)
    if time_label:
        return time_label[1] + (' ص' if time_label[2].upper() == 'AM' else ' م')
    price = re.fullmatch(r'From (.+)', value)
    if price and re.search(r'\d', price[1]):
        return 'ابتداءً من ' + price[1]
    home_away = re.fullmatch(r'(\d+) home\s*·\s*(\d+) away', value, re.I)
    if home_away:
        return f'{home_away[1]} على الأرض · {home_away[2]} خارج الأرض'
    match = re.fullmatch(r'(\d+)\s+(upcoming\s+)?(matches|match|fixtures|fixture|events|event)', value, re.I)
    if match:
        return f'{match[1]} '+('مباراة' if match[3].lower().startswith(('match', 'fixture')) else 'فعالية')+(' قادمة' if match[2] else '')
    return text

_MONTHS = dict(zip('January February March April May June July August September October November December'.split(),
                   'يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر'.split()))
_DAYS = dict(zip('Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split(),
                 'الاثنين الثلاثاء الأربعاء الخميس الجمعة السبت الأحد'.split()))
_DATE_TOKENS = {**_MONTHS, **_DAYS, **{k[:3]: v for k, v in {**_MONTHS, **_DAYS}.items()}}
_MONTH_PATTERN = '|'.join([*_MONTHS, *(k[:3] for k in _MONTHS)])
_DAY_PATTERN = '|'.join([*_DAYS, *(k[:3] for k in _DAYS)])
_DATE_PATTERN = re.compile(rf'(?:(?:{_DAY_PATTERN})[, ]+)?(?:\d{{1,2}} (?:{_MONTH_PATTERN})(?: \d{{4}})?|(?:{_MONTH_PATTERN}) \d{{1,2}}(?:,? \d{{4}})?)(?: [·•] \d{{1,2}}:\d{{2}})?')


def localize_date_label(value):
    # Construct the grammar once, not for every title/card/metadata field.
    # Display dates only; ISO timestamps, offsets and identifiers remain untouched.
    if _DATE_PATTERN.fullmatch(value):
        return re.sub(r'[A-Za-z]+', lambda m: _DATE_TOKENS.get(m[0], m[0]), value)
    return value


# Applied only to public CMS payload display fields, never account/private payloads.
DISPLAY_FIELDS = frozenset({'title','heading','subheading','body','description','subtitle','label',
    'cta_label','badge','match_name','team_name_a','team_name_b','tournament_name','city_name',
    'country_name','stadium_name','venue_name','name','search_placeholder','image_alt','seo_title','seo_description',
    'text','question','answer','alt','alt_text','placeholder','helper_text','caption','tooltip','city','country','venue','category_name',
    'og_title','og_description','twitter_title','twitter_description','og_image_alt','image:alt',
    'excerpt','content_html','body_html','html','date','date_label','intro','footer','business_heading','individual_heading',
    'body_secondary','image_badge','privacy_notice','empty_heading','empty_body','offices_line'})
TEXT_CONTAINERS = frozenset({'facts','bullets','highlights','labels','fields','mega_column_labels','columns','headers','cells','tabs','ui','ui_labels','messages','placeholders'})
PROTECTED_CONTAINERS = frozenset({'profile','customer','author','authors','attendees','billing','shipping','i18n','image_credit','image_import'})

PROTECTED_KEYS = frozenset({'id', 'key', 'slug', 'href', 'url', 'email', 'booking_no',
    'reference', 'booking_reference', 'order_reference', 'customer_name', 'first_name',
    'last_name', 'full_name', 'username', 'currency', 'locale', 'status', 'code', 'type',
    'value', 'method', 'action', 'role', 'permission', '@id', '@type', '@context'})

def is_protected(key):
    return key in PROTECTED_CONTAINERS or key in PROTECTED_KEYS or key.endswith(('_id', '_url', '_href', '_slug', '_reference'))

def is_form_field_name(node, key):
    # Legacy forms declare an ordered list of API parameter names alongside
    # separate *_label values. Translating that list breaks form submission.
    if key == 'fields' and isinstance(node.get(key), list) and all(isinstance(v, str) for v in node[key]):
        if node.get('submit_endpoint') or any(name.endswith('_label') for name in node):
            return True
    return key == 'name' and node.get('type') in {
        'hidden', 'text', 'email', 'tel', 'select', 'textarea', 'checkbox',
        'password', 'number', 'date', 'radio', 'file', 'url', 'search', 'country',
    }


def is_table_text(node, key):
    return key == 'rows' and isinstance(node.get('columns'), list)


def localize_public_display(payload, names, exact=None):
    from cms.i18n import localize_display_label
    def translate_value(value):
        from cms.public_arabic_audit import is_bracket_slot, needs_arabic
        if is_bracket_slot(value):
            return value
        key = hashlib.sha256(value.encode()).hexdigest()
        exact_value = (exact or {}).get(key)
        if (exact or {}).get('literal:' + key) and not needs_arabic(value):
            return value
        if exact_value and (exact or {}).get('literal:' + hashlib.sha256(exact_value.encode()).hexdigest()) and not needs_arabic(exact_value):
            return exact_value
        result = exact_value or localize_display_label(value, 'ar', names)
        # Previously stored partial Arabic must not bypass a reviewed repair.
        if needs_arabic(result):
            result = arabic_display(result)
        result = localize_mixed_names(result, names)
        if result == value and re.search(r'<[A-Za-z][^>]*>', value):
            return translate_html_text(value, translate)
        return result
    # A page repeats copy in cards, sections, metadata and schema. Names/exact
    # translations are fixed for this call; never retain them across requests.
    @lru_cache(maxsize=512)
    def translate(value):
        from cms.arabic_brand import fixed
        result = translate_value(value)
        return translate_html_text(result, fixed) if re.search(r'<[A-Za-z][^>]*>', result) else fixed(result)
    def visit(node, text_values=False):
        if isinstance(node,list):
            return [visit(v,text_values) for v in node]
        if isinstance(node,dict):
            # Meta attribute names and robots directives are protocol values, not copy.
            if 'content' in node and ('property' in node or 'name' in node):
                tag = node.get('property') or node.get('name')
                return {**node, 'content': translate(node['content'])} if tag in {
                    'description', 'og:title', 'og:description', 'og:image:alt',
                    'twitter:title', 'twitter:description', 'twitter:image:alt'
                } and isinstance(node['content'], str) else dict(node)
            result={}
            for key,value in node.items():
                if is_protected(key) or is_form_field_name(node, key):
                    result[key]=value
                elif isinstance(value,str) and (key in DISPLAY_FIELDS or text_values or key.endswith(('_label','_placeholder','_message'))):
                    result[key]=translate(value) if value else value
                else:
                    result[key]=visit(value,text_values or key in TEXT_CONTAINERS or is_table_text(node, key) or (node.get('type') in {'table', 'list'} and key in {'rows', 'items'}))
            if isinstance(node.get('items'), list) and isinstance(node.get('extra'), dict) and node['extra'].get('tabs'):
                from cms.section_tabs import align_localized_section_tabs
                result = align_localized_section_tabs(node, result, translate)
            return result
        if isinstance(node,str) and text_values:
            return translate(node)
        return node
    result = visit(payload)
    if isinstance(result, dict):
        # Derived section schema must match the translated section shown to the reader.
        data = result.get('data', result)
        if isinstance(data, dict) and isinstance(data.get('seo'), dict):
            from cms.seo import plain
            schema = data['seo'].get('structured_data') or {}
            sections = {str((section.get('seo') or {}).get('anchor') or section.get('key')): section
                        for section in data.get('sections', []) if isinstance(section, dict)}
            for node in schema.get('@graph', []) if isinstance(schema, dict) else []:
                if not isinstance(node, dict) or node.get('@type') != 'WebPageElement':
                    continue
                section = sections.get(str(node.get('@id', '')).rsplit('#', 1)[-1])
                if section:
                    node['name'] = plain(section.get('heading'))
                    if 'description' in node:
                        node['description'] = plain(section.get('subheading') or section.get('body'))
    return result


def display_strings(payload):
    """Yield public display text paths, sharing the response translator's field rules."""
    def visit(node, path, text_values=False):
        if isinstance(node, list):
            for index, value in enumerate(node):
                yield from visit(value, f'{path}[{index}]', text_values)
        elif isinstance(node, dict):
            if 'content' in node and ('property' in node or 'name' in node):
                if (node.get('property') or node.get('name')) in {
                    'description', 'og:title', 'og:description', 'og:image:alt',
                    'twitter:title', 'twitter:description', 'twitter:image:alt'
                } and isinstance(node['content'], str):
                    yield path + '.content', node['content']
                return
            for key, value in node.items():
                if is_protected(key) or is_form_field_name(node, key):
                    continue
                child = f'{path}.{key}'
                if isinstance(value, str) and (key in DISPLAY_FIELDS or text_values or key.endswith(('_label', '_placeholder', '_message'))):
                    yield child, value
                else:
                    yield from visit(value, child, text_values or key in TEXT_CONTAINERS or is_table_text(node, key) or (node.get('type') in {'table', 'list'} and key in {'rows', 'items'}))
        elif isinstance(node, str) and text_values:
            yield path, node
    yield from visit(payload, '$')


LATIN_NAME_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-Za-zÀ-ž]+(?:[ ’'&.-]+[A-Za-zÀ-ž]+)*(?![A-Za-z0-9])")


def latin_name_spans(text):
    """Whole Latin spans in mixed Arabic labels, excluding URLs and identifiers."""
    if not re.search(r'[\u0600-\u06ff]', text) or re.search(r'https?://|www\.|<[^>]+>', text):
        return []
    return [match.group().strip() for match in LATIN_NAME_PATTERN.finditer(text)]


def localize_mixed_names(text, names):
    from cms.i18n import resolve_catalog_name
    from cms.public_arabic_audit import BRACKET_SLOT, DISPLAY_LINK, needs_arabic
    # Postal district letters are identifiers, not catalogue names (L3 must
    # never become the Arabic letter ل followed by 3).
    protected = DISPLAY_LINK.pattern + r'|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b|' + BRACKET_SLOT.pattern
    parts = re.split('(' + protected + ')', text, flags=DISPLAY_LINK.flags)
    for index in range(0, len(parts), 2):
        original = parts[index]
        if not latin_name_spans(original):
            continue
        # Replace each original span once, right-to-left. A translated "E"
        # must never rewrite the E inside Euro (or B inside 1BoxOffice).
        for match in reversed(list(LATIN_NAME_PATTERN.finditer(original))):
            span = match.group()
            translated = resolve_catalog_name(span, names)
            if not translated or translated == span or needs_arabic(translated) or not re.search(r'[\u0600-\u06ff]', translated):
                translated = arabic_display(span)
            if translated != span:
                parts[index] = parts[index][:match.start()] + translated + parts[index][match.end():]
    return ''.join(parts)


def fetch_payload_names(payload):
    """Query only the catalogue labels this payload can use, in bounded batches."""
    from cms.i18n import catalog_name_slugs
    from cms.models import LocaleString
    slugs = set()
    for _, text in display_strings(payload):
        if not re.search('[A-Za-z]', text):
            continue
        core = text.removesuffix(' Tickets')
        for part in [text, *re.split(r'\s+vs\s+|,\s*', core, flags=re.I), *latin_name_spans(text)]:
            slugs.update(catalog_name_slugs(part))
    keys = sorted(slugs)
    names = {}
    for start in range(0, len(keys), 500):
        names.update(LocaleString.objects.filter(object_type='catalog.name', locale='ar',
            field_name='label', object_id__in=keys[start:start + 500]).values_list('object_id', 'value'))
    return names


def fetch_payload_exact_translations(payload):
    from cms.models import LocaleString
    values = {value for _, value in display_strings(payload)}
    for value in list(values):
        if re.search(r'<[A-Za-z][^>]*>', value):
            translate_html_text(value, lambda text: (values.add(text), text)[1])
    keys = sorted({hashlib.sha256(value.encode()).hexdigest() for value in values
                   if re.search('[A-Za-z]', value)})
    result = {}
    for start in range(0, len(keys), 500):
        rows = LocaleString.objects.filter(object_type__in=['cms.display_text', 'cms.arabic_literal'], locale='ar',
            field_name='label', object_id__in=keys[start:start + 500]).values_list('object_type', 'object_id', 'value')
        for kind, key, value in rows:
            if kind == 'cms.display_text':
                result[key] = value
            elif value == '1':
                result['literal:' + key] = '1'
    # A fallback source translation can introduce a mixed-script value absent
    # from the original payload; fetch only those additional literal markers.
    literal_keys = sorted({hashlib.sha256(value.encode()).hexdigest() for value in result.values()
                          if re.search('[A-Za-z]', value) and re.search('[\u0600-\u06ff]', value)} - set(keys))
    for start in range(0, len(literal_keys), 500):
        for key in LocaleString.objects.filter(object_type='cms.arabic_literal', locale='ar', field_name='label',
                object_id__in=literal_keys[start:start + 500], value='1').values_list('object_id', flat=True):
            result['literal:' + key] = '1'
    return result


def translate_html_text(source, translate):
    """Translate text nodes, keeping markup/attributes byte-for-byte.

    Entity references belong to the same text node: ``Brighton &amp; Hove Albion``
    must be looked up as one label, not three unrelated fragments.
    """
    from html import escape, unescape
    from html.parser import HTMLParser
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))

    class TextSpans(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.protected = 0
            self.replacements = []
            self.start = None
            self.end = None

        def position(self):
            line, column = self.getpos()
            return offsets[line - 1] + column

        def flush(self):
            if self.start is None:
                return
            raw = source[self.start:self.end]
            text = unescape(raw.strip())
            translated = translate(text) if text else text
            if translated != text:
                leading = len(raw) - len(raw.lstrip())
                trailing = len(raw) - len(raw.rstrip())
                self.replacements.append((self.start + leading, self.end - trailing,
                                          escape(translated, quote=False)))
            self.start = self.end = None

        def append(self, length):
            if self.protected:
                return
            position = self.position()
            if self.start is None:
                self.start = position
            self.end = position + length

        def handle_starttag(self, tag, attrs):
            self.flush()
            if tag in {'script', 'style', 'code', 'pre'}:
                self.protected += 1

        def handle_startendtag(self, tag, attrs):
            self.flush()

        def handle_endtag(self, tag):
            self.flush()
            if tag in {'script', 'style', 'code', 'pre'}:
                self.protected = max(0, self.protected - 1)

        def handle_data(self, text):
            self.append(len(text))

        def handle_entityref(self, name):
            position = self.position()
            length = len(name) + 1
            self.append(length + (source[position + length:position + length + 1] == ';'))

        def handle_charref(self, name):
            position = self.position()
            length = len(name) + 2
            self.append(length + (source[position + length:position + length + 1] == ';'))

        def handle_comment(self, data):
            self.flush()

        def handle_decl(self, decl):
            self.flush()

        def handle_pi(self, data):
            self.flush()

    parser = TextSpans()
    parser.feed(source)
    parser.close()
    parser.flush()
    for start, end, value in reversed(parser.replacements):
        source = source[:start] + value + source[end:]
    return source
