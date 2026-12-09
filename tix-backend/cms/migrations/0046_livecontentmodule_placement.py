from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('cms', '0045_searchconsolesnapshot')]
    operations = [migrations.AddField(model_name='livecontentmodule', name='placement',
        field=models.CharField(max_length=20, default='footer', choices=[('top','Before page content'),('footer','After page content')]))]
