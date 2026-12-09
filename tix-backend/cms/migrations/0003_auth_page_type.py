from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0002_footer_page_type'),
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
                ],
                max_length=32,
                unique=True,
            ),
        ),
    ]
