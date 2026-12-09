from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0006_ticketrequest'),
    ]

    operations = [
        migrations.AddField(
            model_name='performer',
            name='image_locked',
            field=models.BooleanField(
                default=False,
                help_text='When set, SeatsBrokers sync will not replace image.',
            ),
        ),
        migrations.AddField(
            model_name='performer',
            name='name_locked',
            field=models.BooleanField(
                default=False,
                help_text='When set, SeatsBrokers sync will not replace name.',
            ),
        ),
    ]
