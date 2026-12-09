from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0004_email_otp'),
    ]

    operations = [
        migrations.CreateModel(
            name='Subscribe',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('email', models.EmailField(max_length=255)),
                ('store_id', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'subscribes',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='subscribe',
            constraint=models.UniqueConstraint(fields=('email', 'store_id'), name='uniq_subscribe_email_store'),
        ),
    ]
