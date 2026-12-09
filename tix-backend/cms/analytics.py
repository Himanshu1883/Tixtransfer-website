"""Public analytics configuration: explicit fields, never expose singleton secrets."""
import re
from cms.models import SiteConfiguration

DEFAULTS = {'enabled': False, 'measurement_id': 'G-1WQSK0D87B',
            'page_views': True, 'ecommerce': False, 'approved_by': '', 'approved_at': ''}


def public_configuration():
    raw = SiteConfiguration.objects.filter(pk=1).values_list('analytics_settings', flat=True).first() or {}
    data = {**DEFAULTS, **raw}
    approved = bool(data.get('approved_by') and data.get('approved_at'))
    valid = bool(re.fullmatch(r'G-[A-Z0-9]{6,20}', str(data['measurement_id'])))
    return {'enabled': bool(data['enabled'] and valid),
            'measurement_id': data['measurement_id'] if valid else '',
            'page_views': bool(data['page_views']), 'ecommerce': bool(data['ecommerce'] and approved)}
