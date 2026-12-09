from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0028_blogpost_article_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='blogpost',
            name='author_bio',
            field=models.TextField(blank=True, default=''),
        ),
    ]
