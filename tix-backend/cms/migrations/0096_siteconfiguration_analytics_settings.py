from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('cms', '0095_official_x_and_youtube_links')]
    operations = [migrations.AddField(model_name='siteconfiguration', name='analytics_settings', field=models.JSONField(default=dict, blank=True))]
