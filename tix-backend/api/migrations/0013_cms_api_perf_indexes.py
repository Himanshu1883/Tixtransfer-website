from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0012_city_country_venue_image_locked'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='event',
            index=models.Index(fields=['match_date'], name='events_match_date_idx'),
        ),
        migrations.AddIndex(
            model_name='venue',
            index=models.Index(fields=['name'], name='venues_name_idx'),
        ),
        migrations.AddIndex(
            model_name='city',
            index=models.Index(fields=['is_published', 'sort_order'], name='cities_pub_sort_idx'),
        ),
        migrations.AddIndex(
            model_name='country',
            index=models.Index(fields=['is_published', 'sort_order'], name='countries_pub_sort_idx'),
        ),
    ]
