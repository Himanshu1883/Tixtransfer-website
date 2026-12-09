from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0017_performer_bg_image'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='event',
            index=models.Index(fields=['parent_category_name'], name='events_parent_cat_idx'),
        ),
        migrations.AddIndex(
            model_name='event',
            index=models.Index(fields=['tournament_id_external'], name='events_tid_ext_idx'),
        ),
        migrations.AddIndex(
            model_name='event',
            index=models.Index(fields=['team_id_a'], name='events_team_id_a_idx'),
        ),
        migrations.AddIndex(
            model_name='event',
            index=models.Index(fields=['team_id_b'], name='events_team_id_b_idx'),
        ),
    ]
