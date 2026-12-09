from django.db import migrations


class Migration(migrations.Migration):
    """Seller-application emails now live in the email log (notifications.EmailMessage); the
    old rows were copied there by notifications.0002."""

    dependencies = [
        ('api', '0034_user_address'),
        ('notifications', '0002_import_seller_notifications'),
    ]

    operations = [
        migrations.DeleteModel(name='SellerApplicationNotification'),
    ]
