"""Live-prices control for sections with a price table (both CMS section editors).

The section's heading, text and table are always edited here and shown as saved. The control only
decides whether the catalogue's live prices are used (cms/dynamic_pricing.py):
* a saved table: rows naming an upcoming event show its live "from" price;
* a dedicated price section without a table: the next 10 fixtures with prices.
"""
from copy import deepcopy
from django import forms
from dashboard.cms.event_controls import EventControlsField
from cms.dynamic_pricing import (
    CONFIG, MODE_LIVE, MODE_SAVED, has_saved_table, is_dedicated_pricing_section, is_ticket_pricing_section,
    live_row_count, section_mode,
)


class FixturePricingFormMixin(forms.Form):
    events_controls = EventControlsField(label="Event filters & views")
    events_initial_count = forms.IntegerField(label='Events shown initially', min_value=1, max_value=100, required=False,
        help_text='First response size. More catalogue events remain available through pagination.')
    events_load_more_count = forms.IntegerField(label='Events per show more', min_value=1, max_value=100, required=False,
        help_text='Events added on each Show more click. Default: 20. Applies to upcoming-event lists.')
    fixture_pricing_mode = forms.ChoiceField(
        label='Live prices', required=False, widget=forms.RadioSelect(attrs={'data-fixture-pricing-mode': ''}),
        choices=((MODE_LIVE, 'Use live prices'), (MODE_SAVED, 'Show exactly as saved')),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        original = self.instance
        raw = {'key': original.key, 'heading': original.heading, 'body': original.body, 'extra': deepcopy(original.extra or {})}
        from cms.event_pagination import is_event_section, settings_for
        self.event_display_enabled = bool(is_event_section(raw))
        if self.event_display_enabled:
            from cms.event_controls import controls_config
            control_config = controls_config(raw['extra'])
            page_extra = original.page.extra if original.page_id else {}
            labels = (page_extra or {}).get('labels', {})
            from cms.i18n import fetch_translation_maps, merge_localized_extra
            from cms.arabic_display import arabic_display
            import re
            translations = fetch_translation_maps({'cms.site_page': [str(original.page_id)]}, 'ar') if original.page_id else {}
            ar_labels = merge_localized_extra(page_extra or {}, 'ar', frozenset({'labels'}), translations=translations,
                object_type='cms.site_page', object_id=str(original.page_id)).get('labels', {})
            saved_controls = raw['extra'].get('event_controls') or {}
            for group in ('filters', 'views'):
                saved_rows = saved_controls.get(group, []) if isinstance(saved_controls, dict) else []
                for row in control_config[group]:
                    saved = next((r for r in saved_rows if isinstance(r, dict) and r.get('key') == row['key']), {}) if isinstance(saved_rows, list) else {}
                    prefix = 'events_filter_' if group == 'filters' else 'events_view_'
                    for field, source, suffix in (('label', labels, ''), ('label_ar', ar_labels, ''),
                        ('search_placeholder', labels, '_search'), ('search_placeholder_ar', ar_labels, '_search')):
                        inherited = source.get(prefix + row['key'] + suffix) if isinstance(source, dict) else None
                        if field not in saved and isinstance(inherited, str) and inherited.strip():
                            if field.endswith('_ar'):
                                inherited = arabic_display(inherited)
                                if not re.search(r'[\u0600-\u06ff]', inherited): continue
                            row[field] = inherited
            self.initial['events_controls'] = control_config
            counts = settings_for(raw)
            self.initial.update(events_initial_count=counts['initial_count'], events_load_more_count=counts['load_more_count'])
        else:
            self.fields.pop('events_controls', None)
            self.fields.pop('events_initial_count', None)
            self.fields.pop('events_load_more_count', None)
        self.fixture_pricing_enabled = bool(original.pk and is_ticket_pricing_section(raw))
        if not self.fixture_pricing_enabled:
            self.fields.pop('fixture_pricing_mode', None)
            return
        field = self.fields['fixture_pricing_mode']
        self.initial['fixture_pricing_mode'] = section_mode(raw)
        self.order_fields(['fixture_pricing_mode', *self.fields])
        if (original.page.extra or {}).get('entity_kind') == 'tournament':
            field.choices = ((MODE_LIVE, 'Catalogue fixtures and starting prices'), (MODE_SAVED, 'Show exactly as saved'))
            field.help_text = 'Ticket-price tables use upcoming fixtures from this tournament and their catalogue starting prices. Other tables and your text are kept. Manual mode uses the saved table.'
        elif has_saved_table(raw):
            live = live_row_count(raw)
            field.choices = ((MODE_LIVE, 'Live prices where a row names an event'), (MODE_SAVED, 'Show exactly as saved'))
            field.help_text = (
                'Your heading, text and table show as saved. With live prices, a table row whose event '
                'column names an upcoming event shows that event\'s current "from" price; every other row '
                f'stays as typed. Right now {live} row{"" if live == 1 else "s"} '
                f'{"uses" if live == 1 else "use"} a live price.'
            )
        elif is_dedicated_pricing_section(raw):
            field.choices = ((MODE_LIVE, 'Show the next 10 fixtures with prices'), (MODE_SAVED, 'Show only my text'))
            field.help_text = (
                'This section has no saved table. With live prices it lists the next 10 fixtures and their '
                'current prices under your heading and text. Add a table in Content to use your own instead.'
            )

    def apply_fixture_pricing_mode(self, section):
        controls = self.cleaned_data.get('events_controls')
        if self.event_display_enabled and controls is not None:
            section.extra = {**(section.extra or {}), 'event_controls': controls}
        if self.event_display_enabled and any(name in self.data for name in ('events_initial_count', 'events_load_more_count')):
            from cms.event_pagination import CONFIG as EVENTS_CONFIG
            count = self.cleaned_data.get('events_initial_count') or self.initial['events_initial_count']
            more = self.cleaned_data.get('events_load_more_count') or self.initial['events_load_more_count']
            section.extra = {**(section.extra or {}), EVENTS_CONFIG: {'initial_count': count, 'load_more_count': more},
                             'limit': count, 'limit_per_tab': count}
        if not self.fixture_pricing_enabled:
            return
        mode = self.cleaned_data.get('fixture_pricing_mode') or self.initial['fixture_pricing_mode']
        extra = deepcopy(section.extra or {})
        config = {key: value for key, value in (extra.get(CONFIG) or {}).items() if key in ('mode', 'limit')}
        extra[CONFIG] = {**config, 'mode': mode, 'limit': 10}
        section.extra = extra
