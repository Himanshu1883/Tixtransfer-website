from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('checkout', '0015_booking_locale'),
    ]

    operations = [
        migrations.AddField(
            model_name='cart',
            name='partner_id',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='cart',
            name='partner_name',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='cart',
            name='partner_api_key_encrypted',
            field=models.TextField(blank=True, default='', editable=False),
        ),
    ]
