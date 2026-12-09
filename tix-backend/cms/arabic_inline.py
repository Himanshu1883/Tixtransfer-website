"""Edit the Arabic copy of one thing from the screen that edits its English.

Two kinds of target:

* CMS rows (page, section, item, menu, nav item). Saved through ``save_bilingual``,
  so every existing rule still applies: placeholders, URLs and HTML must match
  English, unsafe markup is refused, stale edits are refused, Arabic review is
  marked for publication and the storefront cache is cleared.
* Catalogue names (event, team, tournament, venue, city, country, performer,
  category). Saved in the shared Arabic name list the storefront already reads.

English is never changed here. English keeps using its own edit form.
"""
import re

from django.db import transaction
from django.utils.text import slugify

from cms.bilingual import BilingualForm, fields_for, save_bilingual, translation_state, version
from cms.editorial import EditorialError, authorise, page_rows
from cms.i18n import OBJECT_TYPE_CATALOG_NAME, fetch_catalog_name_map
from cms.models import LocaleString, NavItem, NavMenu, PageSection, SectionItem, SitePage

KINDS = ('page', 'section', 'item', 'menu', 'nav_item')
MAX_NAME = 255
CATALOG_KEY = re.compile(r'[-a-zA-Z0-9_]{1,255}')
UNSAFE_NAME = re.compile(r'<|>|\{\{|\{%')
AUTO_REASON = 'Arabic edit from the admin edit screen'


class ArabicEditError(EditorialError):
    """Nothing was saved. ``fields`` maps entry index to messages."""

    def __init__(self, message, fields=None):
        super().__init__(message)
        self.fields = fields or {}


def _clean(value):
    # Browsers send CRLF; stored copy uses LF. Treating them as different would
    # flag every multi-line field as changed.
    return (value or '').replace('\r\n', '\n').replace('\r', '\n')


# ---------------------------------------------------------------- CMS rows

def locate(kind, pk):
    """Return ``(page, row)`` for a CMS row, or ``None``."""
    if kind not in KINDS or not str(pk).isdigit():
        return None
    pk = int(pk)
    if kind == 'page':
        row = SitePage.objects.filter(pk=pk).first()
        return (row, row) if row else None
    model, related = {
        'section': (PageSection, 'page'),
        'item': (SectionItem, 'section__page'),
        'menu': (NavMenu, 'page'),
        'nav_item': (NavItem, 'menu__page'),
    }[kind]
    row = model.objects.select_related(related).filter(pk=pk).first()
    if row is None:
        return None
    page = row
    for part in related.split('__'):
        page = getattr(page, part, None)
    return (page, row) if isinstance(page, SitePage) else None


def storefront_arabic(values):
    """The Arabic the live Arabic site shows for each English text with no Arabic saved on its field.

    Uses the site's own final translation step (reviewed shared translations, catalogue names and
    the bundled dictionary), so this screen agrees with the site. Texts it cannot translate are
    left out. Any failure means "no help", never an error on the edit screen."""
    values = sorted({v for v in values if v and v.strip()})
    if not values:
        return {}
    try:
        from cms.arabic_display import (fetch_payload_exact_translations, fetch_payload_names,
                                        localize_public_display)
        payload = [{'heading': value} for value in values]
        shown = localize_public_display(payload, fetch_payload_names(payload),
                                        fetch_payload_exact_translations(payload))
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Could not read the storefront Arabic for the edit screen')
        return {}
    return {english: row['heading'] for english, row in zip(values, shown)
            if isinstance(row.get('heading'), str) and row['heading'] != english
            and re.search('[\u0600-\u06ff]', row['heading'])}


def _entries(page, kind, pk):
    rows = page_rows(page)
    key = (kind, str(pk))
    if key not in rows:
        return None
    translations = translation_state(rows)
    entries = []
    for entry in fields_for(kind, rows[key], translations, fetch_catalog_name_map('ar')):
        if not entry['english'].strip() and not entry['arabic'].strip():
            continue
        entry['index'] = len(entries)
        entry['key'] = f"{entry['field']}|{entry['path'] if entry['path'] is not None else ''}"
        entry['rows'] = 6 if len(entry['english']) > 150 or '\n' in entry['english'] else 2
        entries.append(entry)
    # Show the Arabic the site already uses. It becomes the starting value, so saving a screen
    # leaves it alone unless the editor changes it, and a change is saved on the field itself.
    shared = storefront_arabic(e['english'] for e in entries if not e['arabic'].strip())
    for entry in entries:
        if not entry['arabic'].strip() and entry['english'] in shared:
            entry.update(arabic=shared[entry['english']], missing_arabic=False, origin='Site translation')
    return entries, version(rows, translations)


def cms_panel(kind, pk):
    """Everything the screen needs to show the Arabic fields, or ``None``."""
    found = locate(kind, pk)
    if found is None:
        return None
    page, _ = found
    built = _entries(page, kind, pk)
    if built is None:
        return None
    entries, revision = built
    return {
        'scope': 'cms', 'kind': kind, 'pk': str(pk), 'page': page, 'revision': revision,
        'entries': entries, 'missing': sum(1 for e in entries if e['missing_arabic']),
    }


def save_cms(actor, kind, pk, revision, posted, reason=''):
    """Save changed Arabic values from ``posted`` (``ar_<i>`` / ``k_<i>``). Returns the changed flag."""
    authorise(actor)
    found = locate(kind, pk)
    if found is None:
        raise ArabicEditError('This content no longer exists.')
    page, _ = found
    built = _entries(page, kind, pk)
    if built is None:
        raise ArabicEditError('This content no longer belongs to its page.')
    entries, current = built
    if revision != current:
        raise ArabicEditError('Content changed while you were editing. Reload this page, then save again.')
    data = {'revision': revision, 'reason': (reason or '').strip()[:500] or AUTO_REASON, 'accept_warnings': 'on'}
    for entry in entries:
        i = entry['index']
        if posted.get(f'k_{i}', entry['key']) != entry['key']:
            raise ArabicEditError('Content changed while you were editing. Reload this page, then save again.')
        data[f'en_{i}'] = entry['english']
        data[f'ar_{i}'] = _clean(posted[f'ar_{i}']) if f'ar_{i}' in posted else entry['arabic']
    form = BilingualForm(data, entries=entries, revision=revision)
    if not form.is_valid():
        fields = {}
        for name, errors in form.errors.items():
            match = re.fullmatch(r'ar_(\d+)', name)
            if match:
                fields[int(match.group(1))] = list(errors)
        general = '; '.join(e for e in form.non_field_errors()) or 'Fix the highlighted Arabic fields.'
        raise ArabicEditError(general, fields)
    return save_bilingual(page.pk, (kind, str(pk)), actor, form)


# --------------------------------------------------------- catalogue names

def catalog_panel(items):
    """``items`` is ``[(label, english_name), ...]``. Duplicate or unusable names are dropped."""
    seen, wanted = set(), []
    for label, english in items:
        english = (english or '').strip()
        key = slugify(english)
        if not key or key in seen or not CATALOG_KEY.fullmatch(key):
            continue
        seen.add(key)
        wanted.append((label, english, key))
    if not wanted:
        return None
    saved = dict(LocaleString.objects.filter(
        object_type=OBJECT_TYPE_CATALOG_NAME, locale='ar', field_name='label',
        object_id__in=[key for _, _, key in wanted]).values_list('object_id', 'value'))
    shared = storefront_arabic(english for _, english, key in wanted if not saved.get(key, '').strip())
    entries = []
    for index, (label, english, key) in enumerate(wanted):
        stored = saved.get(key, '').strip()
        arabic = stored or shared.get(english, '')
        entries.append({'index': index, 'label': label, 'english': english, 'arabic': arabic, 'stored': stored,
                        'key': key, 'rows': 1, 'missing_arabic': not arabic,
                        'origin': 'Saved Arabic' if stored else 'Site translation' if arabic else 'Missing Arabic'})
    return {'scope': 'catalog', 'entries': entries, 'revision': '',
            'missing': sum(1 for e in entries if e['missing_arabic'])}


def save_catalog(actor, posted):
    """Save changed names. ``o_<i>`` carries the Arabic the editor started from."""
    authorise(actor)
    changes, errors = [], {}
    index = 0
    while f'k_{index}' in posted:
        key = posted[f'k_{index}']
        if not CATALOG_KEY.fullmatch(key):
            raise ArabicEditError('This name cannot be edited here.')
        original = _clean(posted.get(f'o_{index}', '')).strip()   # what is stored
        shown = _clean(posted.get(f'd_{index}', original)).strip()  # what the editor started from
        value = _clean(posted.get(f'ar_{index}', shown)).strip()
        if value != shown:
            if len(value) > MAX_NAME:
                errors[index] = [f'Use {MAX_NAME} characters or fewer.']
            elif UNSAFE_NAME.search(value):
                errors[index] = ['Names cannot contain HTML or template tokens.']
            else:
                changes.append((index, key, original, value))
        index += 1
    if errors:
        raise ArabicEditError('Fix the highlighted Arabic names.', errors)
    if not changes:
        return False
    with transaction.atomic():
        rows = {r.object_id: r for r in LocaleString.objects.select_for_update().filter(
            object_type=OBJECT_TYPE_CATALOG_NAME, locale='ar', field_name='label',
            object_id__in=[key for _, key, _, _ in changes])}
        for i, key, original, value in changes:
            row = rows.get(key)
            if (row.value.strip() if row else '') != original:
                raise ArabicEditError('This name was changed by someone else. Reload this page, then save again.')
        for i, key, original, value in changes:
            row = rows.get(key)
            if not value:
                if row:
                    row.delete()
            elif row:
                row.value = value
                row.save(update_fields=['value', 'updated_at'])
            else:
                LocaleString.objects.create(object_type=OBJECT_TYPE_CATALOG_NAME, object_id=key,
                                            field_name='label', locale='ar', value=value)
    from cms.public_cache import bump_public_cache
    bump_public_cache()
    return True
