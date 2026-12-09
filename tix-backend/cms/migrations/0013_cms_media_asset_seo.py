from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0012_cms_admin_perf_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='cmsmediaasset',
            name='alt_text',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Accessibility / image alt text for the storefront.',
                max_length=255,
            ),
        ),
        migrations.AddField(
            model_name='cmsmediaasset',
            name='seo_filename',
            field=models.CharField(
                blank=True,
                default='',
                help_text='SEO-friendly name (used in the stored file name). Editable in Media library.',
                max_length=120,
            ),
        ),
    ]
