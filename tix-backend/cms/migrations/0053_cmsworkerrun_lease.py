from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('cms', '0052_editorialbulkjob_plan_request_key')]
    operations = [
        migrations.AddField(model_name='cmsworkerrun', name='lease_token', field=models.CharField(max_length=32, blank=True)),
        migrations.AddField(model_name='cmsworkerrun', name='lease_until', field=models.DateTimeField(null=True, blank=True)),
    ]
