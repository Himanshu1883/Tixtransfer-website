from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[('cms','0046_livecontentmodule_placement')]
    operations=[migrations.CreateModel(name='EditorialContentState',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('object_type',models.CharField(max_length=80)),('object_id',models.CharField(max_length=80)),
        ('modified_at',models.DateTimeField(null=True)),('discovery_modified_at',models.DateTimeField(null=True))],
        options={'db_table':'cms_editorial_content_state','constraints':[models.UniqueConstraint(fields=('object_type','object_id'),name='cms_content_state_unique')]})]
