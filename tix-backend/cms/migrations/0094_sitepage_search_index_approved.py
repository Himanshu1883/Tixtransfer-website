from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('cms', '0093_inventorysnapshot_cms_inventory_latest_and_more')]
    operations = [
        # Preserve existing page decisions; approval does not override seo.index=False.
        migrations.AddField(model_name='sitepage', name='search_index_approved',
                            field=models.BooleanField(default=True)),
        migrations.AlterField(model_name='sitepage', name='search_index_approved',
                              field=models.BooleanField(default=False)),
    ]
