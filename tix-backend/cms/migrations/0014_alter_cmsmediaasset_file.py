# Upload path for CMS media (storage backend is chosen at runtime: S3 or local MEDIA_ROOT).

import cms.upload_paths
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0013_cms_media_asset_seo'),
    ]

    operations = [
        migrations.AlterField(
            model_name='cmsmediaasset',
            name='file',
            field=models.FileField(upload_to=cms.upload_paths.cms_media_upload_to),
        ),
    ]
