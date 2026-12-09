from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0009_user_role_marketing'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='seat_categories',
            field=models.JSONField(
                blank=True,
                default=list,
                help_text='Seat category id/name pairs from SeatsBrokers venues API (category=true).',
            ),
        ),
    ]
