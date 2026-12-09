from urllib.parse import urlencode
from datetime import date

from django.core.paginator import Paginator
from django.db.models import Q


def query_value(request, key, default=''):
    return (request.GET.get(key) or default).strip()


def apply_search(queryset, request, fields):
    term = query_value(request, 'q')
    if not term:
        return queryset
    lookup = Q()
    for field in fields:
        lookup |= Q(**{f'{field}__icontains': term})
    return queryset.filter(lookup)


def apply_exact(queryset, request, mapping):
    for param, field in mapping.items():
        value = query_value(request, param)
        if value:
            queryset = queryset.filter(**{field: value})
    return queryset


def filter_error(request, message):
    errors = getattr(request, 'admin_filter_errors', [])
    if message not in errors:
        errors.append(message)
    request.admin_filter_errors = errors


def integer_filter_value(request, key):
    value = query_value(request, key)
    if not value:
        return None
    if not value.isascii() or not value.isdigit() or len(value) > 18 or int(value) < 1:
        filter_error(request, f'Choose a valid {key.replace("_", " ")}.')
        return None
    return int(value)


def apply_date_range(queryset, request, field, start_param, end_param):
    parsed = []
    for param in (start_param, end_param):
        value = query_value(request, param)
        try:
            parsed.append(date.fromisoformat(value) if value else None)
        except ValueError:
            filter_error(request, f'Enter a valid date for {param.replace("_", " ")}.')
            return queryset.none()
    start, end = parsed
    if start and end and start > end:
        filter_error(request, 'The start date must be on or before the end date.')
        return queryset.none()
    if start:
        queryset = queryset.filter(**{f'{field}__date__gte': start})
    if end:
        queryset = queryset.filter(**{f'{field}__date__lte': end})
    return queryset


def apply_ordering(queryset, request, allowed, default):
    ordering = query_value(request, 'ordering', default)
    if ordering not in allowed and not (ordering.startswith('-') and ordering[1:] in allowed):
        ordering = default
    return queryset.order_by(ordering)


def paginate(request, queryset, per_page=50, *, page_param='page'):
    paginator = Paginator(queryset, per_page)
    page = paginator.get_page(request.GET.get(page_param) or 1)
    return page


def querystring(request, exclude=('page',)):
    pairs = [(key, value) for key, values in request.GET.lists() for value in values if key not in exclude and value]
    return urlencode(pairs)


def list_context(request, clear_url, filters, page_obj, result_count):
    return {
        'filters': filters,
        'clear_url': clear_url,
        'page_obj': page_obj,
        'result_count': result_count,
        'querystring': querystring(request),
    }


def field_value(request, name):
    return query_value(request, name)


def build_filters(request, specs):
    """Build template filter field dicts from spec list."""
    fields = []
    for spec in specs:
        entry = {
            'name': spec['name'],
            'label': spec['label'],
            'type': spec.get('type', 'search'),
            'value': field_value(request, spec['name']),
            'placeholder': spec.get('placeholder', spec['label']),
        }
        if spec.get('type') == 'select':
            entry['options'] = spec.get('options', [])
        fields.append(entry)
    return fields
