from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0044_performer_source_url')]
    operations = [migrations.AddField(
        model_name='venue', name='address_region',
        field=models.CharField(max_length=255, blank=True, default=''),
    )]
