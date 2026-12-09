from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("api", "0037_tournament_accent_color")]
    operations = [migrations.AddField(model_name="user", name="google_subject", field=models.CharField(blank=True, max_length=255, null=True, unique=True))]
