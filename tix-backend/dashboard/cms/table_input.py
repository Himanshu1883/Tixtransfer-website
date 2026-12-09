from django import forms
from cms.table_content import parse_table_html


class TableHTMLMixin(forms.Form):
    table_html = forms.CharField(
        required=False, max_length=200000, label='Table HTML',
        help_text='Paste a complete <table>…</table>. Headings, links and symbols are preserved. Clear this field to remove the pasted table. Save to publish your changes.',
        widget=forms.Textarea(attrs={'rows': 8, 'data-table-html': '', 'spellcheck': 'false',
                                     'placeholder': '<table>\n  <tr><th>Club</th><th>Stadium</th></tr>\n  <tr><td>AC Milan</td><td>San Siro</td></tr>\n</table>'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['table_html'] = (self.instance.extra or {}).get('table_html', '')

    def clean_table_html(self):
        value = self.cleaned_data.get('table_html', '')
        self.table_blocks = parse_table_html(value)
        return '\n'.join(block['html'] for block in self.table_blocks)

    def apply_table_html(self, instance):
        # Older clients may submit forms without this newly added control.
        if self.add_prefix('table_html') not in self.data:
            return
        extra = dict(instance.extra or {})
        blocks = [block for block in extra.get('blocks', []) if block.get('source') != 'admin_table_html']
        blocks.extend(self.table_blocks)
        if blocks:
            extra['blocks'] = blocks
        else:
            extra.pop('blocks', None)
        value = self.cleaned_data.get('table_html', '')
        if value:
            extra['table_html'] = value
        else:
            extra.pop('table_html', None)
        instance.extra = extra
