import re

from django.utils.text import slugify as django_slugify

# Terms that must not appear in storefront URLs (legal), and what replaces them:
# "Abu Dhabi Formula 1" → abu-dhabi-f1-tickets, as on www.1boxoffice.com.
RESTRICTED_SLUG_TERMS = (('formula-1', 'f1'),)

# Letters / signs Django slugify drops (they do not NFKD-decompose to ASCII).
# Live URLs keep the spoken letter: ø → o, $ → s, so Bodø/Glimt is bodo-glimt
# and A$AP Rocky is asap-rocky.
_ASCII_REPLACEMENTS = (
    ('ß', 'ss'),
    ('æ', 'ae'),
    ('œ', 'oe'),
    ('ø', 'o'),
    ('ð', 'd'),
    ('þ', 'th'),
    ('ł', 'l'),
    ('đ', 'd'),
    ('$', 's'),
)


def replace_restricted_slug_terms(slug: str) -> str:
    """Swap restricted whole words in a slug (``-formula-1-`` → ``-f1-``)."""
    for term, replacement in RESTRICTED_SLUG_TERMS:
        slug = re.sub(rf'(^|-){re.escape(term)}(?=-|$)', rf'\g<1>{replacement}', slug)
    return slug


def _transliterate(value: str) -> str:
    """ø→o, $→s, … only. Apostrophes and slashes are left for the caller."""
    text = str(value or '')
    for src, dst in _ASCII_REPLACEMENTS:
        text = text.replace(src, dst)
        upper = src.upper()
        if upper != src:
            text = text.replace(upper, dst)
    return text


def storefront_slugify(value: str) -> str:
    """Live-site slug: transliterate special letters, then hyphenate the rest."""
    text = _transliterate(value)
    # Match Django on apostrophes (men's → mens), not men-s.
    text = re.sub(r"['’`]", '', text)
    # Punctuation that Django would strip without a hyphen (Bodø/Glimt → bodo-glimt).
    text = re.sub(r'[^\w\s-]+', ' ', text, flags=re.UNICODE)
    return django_slugify(text)


def dropped_character_slugs(name: str) -> list[str]:
    """Slugs produced by stripping ø/$ instead of converting them, as UAT did.

    Apostrophes and plain slashes are not in this set: Django and live already
    agree on those, and treating them as aliases rewrote rugby URLs onto other events.
    """
    dropped = django_slugify(name)
    if not dropped or dropped == django_slugify(_transliterate(name)):
        return []
    live = storefront_slugify(name)
    out = [dropped]
    if not dropped.endswith('-tickets'):
        out.append(f'{dropped}-tickets')
    live_tickets = live if live.endswith('-tickets') else f'{live}-tickets'
    return [slug for slug in dict.fromkeys(out) if slug not in {live, live_tickets}]


def unique_slug(queryset, value: str, instance=None, field: str = 'slug') -> str:
    base = storefront_slugify(value) or 'item'
    candidate = base[:80]
    index = 2
    while True:
        qs = queryset.filter(**{field: candidate})
        if instance is not None and instance.pk:
            qs = qs.exclude(pk=instance.pk)
        if not qs.exists():
            return candidate
        suffix = f'-{index}'
        candidate = f'{base[: 80 - len(suffix)]}{suffix}'
        index += 1
