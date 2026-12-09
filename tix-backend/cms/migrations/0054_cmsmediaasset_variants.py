from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('cms', '0053_cmsworkerrun_lease')]
    operations = [migrations.AddField(model_name='cmsmediaasset', name='variants', field=models.JSONField(default=list))]
