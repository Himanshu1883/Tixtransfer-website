"""One bilingual toolbar editor reused by both existing section forms."""
from django import forms
from cms.event_controls import CONTROLS, controls_config


class EventControlsWidget(forms.MultiWidget):
    template_name = 'dashboard/cms/widgets/event_controls.html'

    def __init__(self, attrs=None):
        widgets = [forms.HiddenInput(), forms.Select(choices=[('list', 'List'), ('cards', 'Cards')])]
        for key, group, en, ar, icon, params, search, search_ar in CONTROLS:
            widgets += [forms.CheckboxInput(), forms.NumberInput(attrs={'min': 0, 'max': 100}),
                        forms.TextInput(attrs={'placeholder': en, 'maxlength': 120}),
                        forms.TextInput(attrs={'placeholder': ar, 'dir': 'rtl', 'lang': 'ar', 'maxlength': 120})]
            if group == 'filters':
                widgets += [forms.TextInput(attrs={'placeholder': search, 'maxlength': 160}),
                            forms.TextInput(attrs={'placeholder': search_ar, 'dir': 'rtl', 'lang': 'ar', 'maxlength': 160})]
        super().__init__(widgets, attrs)

    def decompress(self, value):
        config = controls_config({'event_controls': value or {}})
        values = ['1', config['default_view']]
        for key, group, *_ in CONTROLS:
            row = next(r for r in config[group] if r['key'] == key)
            values.extend([row['enabled'], row['order'], row['label'], row['label_ar']])
            if group == 'filters': values.extend([row['search_placeholder'], row['search_placeholder_ar']])
        return values

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widgets = context['widget']['subwidgets']
        index, rows = 2, []
        for key, group, en, *_ in CONTROLS:
            count = 6 if group == 'filters' else 4
            rows.append({'name': en, 'key': key, 'group': group, 'widgets': widgets[index:index + count]})
            index += count
        context.update(marker=widgets[0], default_view=widgets[1], rows=rows)
        return context


class EventControlsField(forms.MultiValueField):
    widget = EventControlsWidget

    def __init__(self, *args, **kwargs):
        fields = [forms.CharField(required=False), forms.ChoiceField(choices=[('list', 'List'), ('cards', 'Cards')], required=False)]
        for key, group, *_ in CONTROLS:
            fields += [forms.BooleanField(required=False), forms.IntegerField(min_value=0, max_value=100, required=False),
                       forms.CharField(max_length=120, required=False), forms.CharField(max_length=120, required=False)]
            if group == 'filters': fields += [forms.CharField(max_length=160, required=False), forms.CharField(max_length=160, required=False)]
        super().__init__(fields, require_all_fields=False, required=False, *args, **kwargs)

    def compress(self, values):
        if not values or not values[0]: return None  # Older form POSTs preserve saved configuration.
        result = {'default_view': values[1] or 'list', 'filters': [], 'views': []}
        index = 2
        for rank, (key, group, *_ ) in enumerate(CONTROLS):
            enabled, order, en, ar = values[index:index + 4]
            row = {'key': key, 'enabled': bool(enabled), 'order': order if order is not None else rank,
                   'label': en, 'label_ar': ar}
            index += 4
            if group == 'filters':
                row.update(search_placeholder=values[index], search_placeholder_ar=values[index + 1]); index += 2
            result[group].append(row)
        enabled = [row['key'] for row in result['views'] if row['enabled']]
        if not enabled: raise forms.ValidationError('Keep at least one event view enabled.')
        if result['default_view'] not in enabled: raise forms.ValidationError('Choose an enabled view as the default.')
        return controls_config({'event_controls': result})
