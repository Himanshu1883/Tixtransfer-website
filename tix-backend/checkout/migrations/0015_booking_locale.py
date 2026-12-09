from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def copy_from_cart(apps, schema_editor):
    Booking = apps.get_model('checkout', 'Booking')
    Cart = apps.get_model('checkout', 'Cart')
    Booking.objects.update(locale=Subquery(Cart.objects.filter(pk=OuterRef('cart_id')).values('locale')[:1]))


class Migration(migrations.Migration):

    dependencies = [
        ('checkout', '0014_listing_source'),
    ]

    operations = [
        migrations.AddField(
            model_name='booking',
            name='locale',
            field=models.CharField(blank=True, default='en', max_length=8),
        ),
        migrations.RunPython(copy_from_cart, migrations.RunPython.noop),
    ]
