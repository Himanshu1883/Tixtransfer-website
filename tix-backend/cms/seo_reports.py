"""Bounded, auditable imports of external SEO evidence; never modifies page directives."""
import csv
import io
import math
from collections import defaultdict
from urllib.parse import urlsplit
from django.conf import settings
from cms.editorial import EditorialError, authorise
from cms.models import SEOEvidenceReport

SCHEMAS = {
    'keywords': ('query', 'url', 'clicks', 'impressions', 'position'),
    'backlinks': ('source_url', 'target_url', 'anchor'),
    'vitals': ('url', 'device', 'lcp_ms', 'inp_ms', 'cls'),
    'crawl': ('url', 'bot', 'status', 'requests'),
}
LABELS = {'keywords': 'Keyword opportunities', 'backlinks': 'Backlinks',
          'vitals': 'Core Web Vitals', 'crawl': 'Crawl statistics'}


def web_url(value, own=False):
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme in ('https', 'http') and bool(parsed.hostname) and not parsed.username and not parsed.password
        if own:
            origin = urlsplit(settings.FRONTEND_URL)
            valid = valid and parsed.scheme == origin.scheme and parsed.netloc == origin.netloc
        if not valid or len(value) > 2048 or any(ord(c) < 32 for c in value):
            raise ValueError
    except ValueError:
        raise EditorialError('Use a valid HTTP(S) URL; report targets must belong to the configured storefront.') from None
    return value


def import_report(kind, upload, source, start, end, actor):
    authorise(actor)
    if kind not in SCHEMAS:
        raise EditorialError('Choose a supported report type.')
    if not source.strip() or len(source) > 200 or start > end:
        raise EditorialError('Provide a source and a valid reporting period.')
    if upload.size > 2 * 1024 * 1024:
        raise EditorialError('CSV files must be 2 MB or smaller.')
    try:
        raw = upload.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise EditorialError('CSV files must be 2 MB or smaller.')
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        if reader.fieldnames != list(SCHEMAS[kind]):
            raise EditorialError('CSV columns must match the downloadable template in order.')
        rows = []
        seen = set()
        for number, raw_row in enumerate(reader, 2):
            if number > 2001:
                raise EditorialError('Import at most 2,000 rows per report.')
            if None in raw_row or any(v is None for v in raw_row.values()):
                raise EditorialError(f'Row {number}: wrong column count.')
            row = {k: v.strip() for k, v in raw_row.items()}
            if any(len(v) > 2048 or '\x00' in v for v in row.values()):
                raise EditorialError(f'Row {number}: field is too long or invalid.')
            for key in ('url', 'target_url', 'source_url'):
                if key in row:
                    web_url(row[key], own=key != 'source_url')
            for key in ('clicks', 'impressions', 'position', 'lcp_ms', 'inp_ms', 'cls', 'requests', 'status'):
                if key not in row:
                    continue
                try:
                    value = float(row[key])
                except (ValueError, OverflowError):
                    raise EditorialError(f'Row {number}: {key} must be a number.') from None
                if not math.isfinite(value) or value < 0 or value > 10**12:
                    raise EditorialError(f'Row {number}: {key} is out of range.')
                if key in ('clicks', 'impressions', 'requests', 'status') and not value.is_integer():
                    raise EditorialError(f'Row {number}: {key} must be a whole number.')
                row[key] = value
            if kind == 'keywords' and (not row['query'] or row['clicks'] > row['impressions'] or row['position'] < 1):
                raise EditorialError(f'Row {number}: query, clicks/impressions or position is invalid.')
            if kind == 'vitals' and row['device'] not in ('mobile', 'desktop', 'tablet'):
                raise EditorialError(f'Row {number}: device must be mobile, desktop or tablet.')
            if kind == 'crawl' and (not row['bot'] or not 100 <= row['status'] <= 599):
                raise EditorialError(f'Row {number}: provide a bot and valid HTTP status.')
            identity = tuple(row.values())
            if identity in seen:
                raise EditorialError(f'Row {number}: duplicate row.')
            seen.add(identity)
            rows.append(row)
    except (UnicodeError, csv.Error):
        raise EditorialError('Upload a valid UTF-8 CSV file.') from None
    if not rows:
        raise EditorialError('The report contains no data.')
    return SEOEvidenceReport.objects.create(kind=kind, source=source.strip(), start_date=start,
        end_date=end, rows=rows, actor_id=str(actor.pk))


def insights(report):
    rows = report.rows
    if report.kind == 'keywords':
        groups = defaultdict(set)
        for row in rows:
            groups[row['query'].casefold()].add(row['url'])
        return [{'label': 'Page-two opportunities', 'value': sum(10 < r['position'] <= 20 for r in rows)},
                {'label': 'Queries with multiple ranking URLs (review required)', 'value': sum(len(v) > 1 for v in groups.values())}]
    if report.kind == 'backlinks':
        return [{'label': 'Referring hosts', 'value': len({urlsplit(r['source_url']).hostname for r in rows})},
                {'label': 'Linked pages', 'value': len({r['target_url'] for r in rows})}]
    if report.kind == 'vitals':
        return [{'label': 'Rows meeting all good thresholds', 'value': sum(r['lcp_ms'] <= 2500 and r['inp_ms'] <= 200 and r['cls'] <= .1 for r in rows)},
                {'label': 'Rows requiring improvement', 'value': sum(r['lcp_ms'] > 2500 or r['inp_ms'] > 200 or r['cls'] > .1 for r in rows)}]
    return [{'label': 'Recorded requests', 'value': int(sum(r['requests'] for r in rows))},
            {'label': '4xx / 5xx requests', 'value': int(sum(r['requests'] for r in rows if r['status'] >= 400))}]
