from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0018_event_cms_catalog_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='performer',
            name='storefront_href',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Canonical storefront path, e.g. /football-tickets/arsenal-tickets. Used in all CMS APIs.',
                max_length=512,
            ),
        ),
        migrations.AddField(
            model_name='tournament',
            name='storefront_href',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Canonical storefront path, e.g. /football-tickets/premier-league-tickets. Used in all CMS APIs.',
                max_length=512,
            ),
        ),
    ]
