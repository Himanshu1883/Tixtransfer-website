from django.db import migrations, models
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0026_sports_category_event_limit'),
    ]

    operations = [
        migrations.CreateModel(
            name='BlogPost',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('slug', models.SlugField(max_length=120, unique=True)),
                ('title', models.CharField(max_length=255)),
                ('excerpt', models.TextField(blank=True, default='')),
                ('href', models.CharField(blank=True, default='', max_length=512)),
                ('image_url', models.URLField(blank=True, default='', max_length=1024)),
                ('category_slug', models.SlugField(blank=True, default='', max_length=64)),
                ('category_label', models.CharField(blank=True, default='', max_length=128)),
                (
                    'topic_label',
                    models.CharField(
                        blank=True,
                        default='',
                        help_text='Optional overlay tag on the card image (e.g. Fan Experience & Culture).',
                        max_length=128,
                    ),
                ),
                ('published_at', models.DateField(blank=True, null=True)),
                ('is_featured', models.BooleanField(default=False)),
                ('is_published', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=0)),
            ],
            options={
                'db_table': 'cms_blog_posts',
                'ordering': ['-published_at', 'sort_order', 'id'],
                'indexes': [
                    models.Index(fields=['is_published', '-published_at'], name='cms_blog_pub_date_idx'),
                    models.Index(fields=['is_published', 'category_slug'], name='cms_blog_pub_cat_idx'),
                ],
            },
        ),
    ]
