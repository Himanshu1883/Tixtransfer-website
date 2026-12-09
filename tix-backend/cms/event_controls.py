"""Editable event toolbar contract shared by every CMS event section."""
from copy import deepcopy
import re

CONFIG = 'event_controls'
# Stable keys and request parameters are never translated or editor-defined.
CONTROLS = (
    ('date', 'filters', 'Date', 'التاريخ', 'calendar', ('date_from', 'date_to'), 'Search months…', 'ابحث عن الأشهر…'),
    ('location', 'filters', 'Location', 'الموقع', 'map-pin', ('location',), 'Search cities or venues…', 'ابحث عن المدن أو الملاعب…'),
    ('team', 'filters', 'Team', 'الفريق', 'star', ('team', 'team_id'), 'Search teams…', 'ابحث عن الفرق…'),
    ('cards', 'views', 'Cards', 'بطاقات', 'layout-grid', (), '', ''),
    ('list', 'views', 'List', 'قائمة', 'list', (), '', ''),
    ('tickets_available', 'filters', 'Tickets available', 'تذاكر متاحة', 'ticket', ('tickets_available',), '', ''),
)


def controls_config(extra):
    """Normalize saved settings without changing the stored JSON."""
    raw = (extra or {}).get(CONFIG)
    raw = raw if isinstance(raw, dict) else {}
    result = {'filters': [], 'views': [], 'default_view': raw.get('default_view', 'list')}
    for index, (key, group, en, ar, icon, params, search, search_ar) in enumerate(CONTROLS):
        rows = raw.get(group, [])
        saved = next((row for row in rows if isinstance(row, dict) and row.get('key') == key), {}) if isinstance(rows, list) else {}
        try: order = max(0, min(int(saved.get('order', index)), 100))
        except (ValueError, TypeError): order = index
        row = {'key': key, 'enabled': saved.get('enabled', True) is not False, 'order': order}
        for field, default in (('label', en), ('label_ar', ar), ('search_placeholder', search), ('search_placeholder_ar', search_ar)):
            value = saved.get(field)
            row[field] = value.strip() if isinstance(value, str) and value.strip() else default
        result[group].append(row)
    for group in ('filters', 'views'):
        result[group].sort(key=lambda row: row['order'])
    enabled = [row['key'] for row in result['views'] if row['enabled']]
    # Invalid legacy/raw JSON must still produce a usable view.
    if not enabled:
        next(row for row in result['views'] if row['key'] == 'list')['enabled'] = True
        enabled = ['list']
    if result['default_view'] not in enabled:
        result['default_view'] = enabled[0]
    return result


def toolbar_payload(extra, locale='en', page_labels=None):
    config = controls_config(extra)
    labels = page_labels or {}
    raw = (extra or {}).get(CONFIG)
    raw = raw if isinstance(raw, dict) else {}
    definitions = {row[0]: row for row in CONTROLS}
    output = {'filters': [], 'views': [], 'default_view': config['default_view']}
    output['tickets_available_enabled'] = next(
        row['enabled'] for row in config['filters'] if row['key'] == 'tickets_available'
    )
    for group in ('filters', 'views'):
        for row in config[group]:
            if not row['enabled']:
                continue
            key = row['key']
            saved_rows = raw.get(group, [])
            saved = next((r for r in saved_rows if isinstance(r, dict) and r.get('key') == key), {}) if isinstance(saved_rows, list) else {}
            label_key = f'events_filter_{key}' if group == 'filters' else f'events_view_{key}'
            field = 'label_ar' if locale == 'ar' else 'label'
            label = row[field]
            # Existing page-level UI text remains compatible until section copy is edited.
            if field not in saved and isinstance(labels.get(label_key), str) and labels[label_key]:
                label = labels[label_key]
                if locale == 'ar':
                    from cms.arabic_display import arabic_display
                    label = arabic_display(label)
                    if not re.search(r'[\u0600-\u06ff]', label): label = row['label_ar']
            item = {'key': key, 'label': label, 'icon': definitions[key][4]}
            if group == 'filters':
                search_field = 'search_placeholder_ar' if locale == 'ar' else 'search_placeholder'
                search_label = row[search_field]
                inherited = labels.get(label_key + '_search')
                if search_field not in saved and isinstance(inherited, str) and inherited:
                    if locale == 'ar':
                        from cms.arabic_display import arabic_display
                        inherited = arabic_display(inherited)
                    if locale != 'ar' or re.search(r'[\u0600-\u06ff]', inherited): search_label = inherited
                item['search_placeholder'] = search_label
                item['query_params'] = list(definitions[key][5])
                if key == 'tickets_available':
                    item.update(type='toggle', active_value='1', inactive_value='0')
            output[group].append(item)
    return output


def attach_event_controls(payload, locale='en'):
    from cms.event_pagination import is_event_section
    if not isinstance(payload, dict): return payload
    if not any(isinstance(s, dict) and is_event_section(s) for s in payload.get('sections', [])):
        return payload
    result = deepcopy(payload)
    page_labels = (result.get('extra') or {}).get('labels', {})
    for section in result.get('sections', []):
        if isinstance(section, dict) and is_event_section(section):
            extra = section.setdefault('extra', {})
            extra[CONFIG] = toolbar_payload(extra, locale, page_labels)
    return result
