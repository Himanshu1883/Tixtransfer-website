from django.db import migrations,models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[('cms','0047_editorialcontentstate')]
    operations=[migrations.CreateModel(name='EditorialLink',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('href',models.CharField(max_length=2048)),('href_hash',models.CharField(max_length=64)),('state',models.CharField(max_length=24)),('checked_at',models.DateTimeField()),
        ('source',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='outgoing_editorial_links',to='cms.sitepage')),
        ('target',models.ForeignKey(null=True,on_delete=django.db.models.deletion.SET_NULL,related_name='incoming_editorial_links',to='cms.sitepage'))],
        options={'db_table':'cms_editorial_links','constraints':[models.UniqueConstraint(fields=('source','href_hash'),name='cms_editorial_link_unique')]}),
        migrations.CreateModel(name='EditorialLinkScan',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('checked_at',models.DateTimeField()),('page',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name='editorial_link_scan',to='cms.sitepage'))],options={'db_table':'cms_editorial_link_scans'})]
