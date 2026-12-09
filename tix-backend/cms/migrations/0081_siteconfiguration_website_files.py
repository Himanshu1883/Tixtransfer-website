from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('cms', '0080_media_titles_and_not_found_urls')]
    operations = [migrations.AddField(model_name='siteconfiguration', name='website_files',
                                      field=models.JSONField(default=dict, blank=True))]
