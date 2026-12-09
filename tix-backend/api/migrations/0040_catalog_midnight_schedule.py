from datetime import timedelta
from zoneinfo import ZoneInfo
from django.db import migrations
from django.utils import timezone


def align_schedule(apps, schema_editor):
    local = timezone.now().astimezone(ZoneInfo('Asia/Kolkata'))
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    apps.get_model('api', 'ApiConnection').objects.filter(automated=True).update(next_run_at=midnight)


class Migration(migrations.Migration):
    dependencies = [('api', '0039_catalogresetbackup')]
    operations = [migrations.RunPython(align_schedule, migrations.RunPython.noop)]
