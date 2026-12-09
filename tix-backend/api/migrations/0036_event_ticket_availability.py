from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0035_delete_sellerapplicationnotification')]
    operations = [
        migrations.AddField(model_name='event', name='supplier_tickets_available',
                            field=models.BooleanField(default=None, editable=False, null=True)),
        migrations.AddField(model_name='event', name='inventory_checked_at',
                            field=models.DateTimeField(default=None, editable=False, null=True)),
        migrations.AddIndex(model_name='event', index=models.Index(fields=['supplier_tickets_available', 'inventory_checked_at'], name='events_ticket_stock_idx')),
    ]
