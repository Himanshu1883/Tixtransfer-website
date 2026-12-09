from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('cms', '0005_sitelocale'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sitepage',
            name='page_type',
            field=models.CharField(
                choices=[
                    ('topbar', 'Topbar'),
                    ('homepage', 'Homepage'),
                    ('footer', 'Footer'),
                    ('auth', 'Auth modals'),
                    ('category_hub', 'Category hub'),
                ],
                max_length=32,
            ),
        ),
    ]
