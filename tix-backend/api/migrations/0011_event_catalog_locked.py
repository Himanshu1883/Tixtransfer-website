from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0010_venue_seat_categories'),
    ]

    operations = [
        migrations.AddField(
            model_name='event',
            name='catalog_locked',
            field=models.BooleanField(
                default=False,
                help_text='When set, SeatsBrokers sync will not overwrite this event row.',
            ),
        ),
    ]
