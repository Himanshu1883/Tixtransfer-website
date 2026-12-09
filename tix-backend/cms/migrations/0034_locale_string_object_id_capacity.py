from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('cms', '0033_account_design_content')]
    operations = [migrations.AlterField(model_name='localestring', name='object_id', field=models.CharField(max_length=255))]
