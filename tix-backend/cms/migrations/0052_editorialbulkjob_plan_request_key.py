from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('cms', '0051_cmsmediaasset_alt_text_ar_cmsmediaasset_caption_and_more')]
    operations = [
        migrations.AddField(model_name='editorialbulkjob', name='plan', field=models.JSONField(default=dict)),
        migrations.AddField(model_name='editorialbulkjob', name='request_key', field=models.CharField(max_length=64, null=True, blank=True, unique=True)),
    ]
