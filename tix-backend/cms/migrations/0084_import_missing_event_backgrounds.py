"""Deploy reviewed S3 image mappings without overwriting admin backgrounds."""
import json
from pathlib import Path

from django.db import migrations
from django.db.models import Q


def import_backgrounds(apps, schema_editor):
    snapshot = Path(__file__).resolve().parent.parent / 'content' / 'event_backgrounds_20261111.json'
    data = json.loads(snapshot.read_text(encoding='utf-8'))
    Event = apps.get_model('api', 'Event')
    Asset = apps.get_model('cms', 'CmsMediaAsset')
    alias = schema_editor.connection.alias
    for asset in data.get('assets', []):
        values = dict(asset)
        library_path = values.pop('library_path')
        Asset.objects.using(alias).get_or_create(library_path=library_path, defaults=values)
    for event_id, row in data['events'].items():
        Event.objects.using(alias).filter(pk=event_id).filter(
            Q(bg_image='') | Q(bg_image__isnull=True),
        ).update(bg_image=row['url'])
    from cms.public_cache import bump_public_cache
    bump_public_cache()


class Migration(migrations.Migration):
    dependencies = [('cms', '0083_hide_removed_homepage_sections')]
    operations = [migrations.RunPython(import_backgrounds, migrations.RunPython.noop)]
