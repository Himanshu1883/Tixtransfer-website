from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('checkout', '0016_cart_partner'),
    ]

    operations = [
        migrations.AddField(
            model_name='cart',
            name='source_event_ref',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.AddField(
            model_name='cart',
            name='source_ticket_ref',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
    ]
