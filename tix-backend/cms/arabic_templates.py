"""Prepared Arabic equivalents of CMS-generated English copy, with exact matching.

This is a finite translation memory, not word substitution or machine translation.
Only emit a result when every captured display value is translated or a preserved
machine/numeric value. Unknown editorial prose remains a visible coverage gap.
"""
from functools import lru_cache
import json
from pathlib import Path
import re
from string import Formatter


@lru_cache(maxsize=1)
def prepared_templates():
    data = json.loads((Path(__file__).parent / 'locale_data/ar/generated_templates.json').read_text(encoding='utf-8'))
    result = []
    for english, arabic in data['templates'].items():
        pattern, fields = [], []
        for literal, field, spec, conversion in Formatter().parse(english):
            pattern.append(re.escape(literal))
            if field is not None:
                if spec or conversion or not field.isidentifier():
                    raise ValueError('Only simple named placeholders are supported.')
                capture = '.+' if field == 'event' else '.+?'
                pattern.append(f'(?P={field})' if field in fields else f'(?P<{field}>{capture})')
                fields.append(field)
        target_fields = [field for _, field, _, _ in Formatter().parse(arabic) if field]
        if sorted(fields) != sorted(target_fields):
            raise ValueError('Arabic template placeholders differ from English.')
        result.append((re.compile(''.join(pattern)), arabic))
    return tuple(result)


def translate_prepared_template(source, translate):
    from cms.public_arabic_audit import needs_arabic
    # These templates are for plain display copy. HTML uses the text-node translator.
    if '<' in source or '\n' in source:
        return None
    for pattern, target in prepared_templates():
        match = pattern.fullmatch(source)
        if match is None:
            continue
        values = {}
        for field, value in match.groupdict().items():
            # Every recursive value must be strictly smaller, bounding recursion.
            if len(value) >= len(source):
                break
            translated = translate(value) if needs_arabic(value) else value
            if not translated or needs_arabic(translated):
                break
            values[field] = translated
        else:
            return target.format(**values)
    return None
