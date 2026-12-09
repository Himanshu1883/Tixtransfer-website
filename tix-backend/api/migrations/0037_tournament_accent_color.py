from django.db import migrations, models
import django.core.validators


def set_brand_defaults(apps, schema_editor):
    Tournament = apps.get_model('api', 'Tournament')
    rows = Tournament.objects.using(schema_editor.connection.alias)
    # Editable web palette chosen from the competitions' published brand identities.
    # PL: premierleague.com/en/news/60917; Serie A: legaseriea.it blue logo.
    # LaLiga: laliga.com 2023 new-era identity (coral / Pantone Red 032C).
    # UEFA: uefa.com 2024 UCL identity; 2021 UEL / Conference identity launch.
    colors = {
        'Premier League': '#37003C', 'English Premier League': '#37003C',
        'Serie A': '#0055A4', 'Italian Serie A': '#0055A4', 'Italy Serie A': '#0055A4',
        'La Liga': '#FF4B44', 'LaLiga': '#FF4B44',
        'Champions League': '#00004B', 'UEFA Champions League': '#00004B',
        'Europa League': '#F26522', 'UEFA Europa League': '#F26522',
        'Conference League': '#00BE14', 'UEFA Conference League': '#00BE14',
        'Bundesliga': '#D20515', 'Ligue 1': '#0033FF',
    }
    for name, color in colors.items():
        rows.filter(tournament_name__iexact=name, accent_color='#08111f').update(accent_color=color)
    rows.filter(tournament_name__icontains='Formula 1', accent_color='#08111f').update(accent_color='#E10600')


class Migration(migrations.Migration):
    dependencies = [('api', '0036_event_ticket_availability')]
    operations = [
        migrations.AddField(model_name='tournament', name='accent_color', field=models.CharField(default='#08111f', max_length=7,
            help_text='Competition accent for storefront hero badges. Choose a color or enter #RRGGBB.',
            validators=[django.core.validators.RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Enter a six-digit hex color, such as #37003C.')])),
        migrations.RunPython(set_brand_defaults, migrations.RunPython.noop),
    ]
