"""Read-only chart data for the dashboard. Catalog totals have no historical snapshots."""
import calendar
from datetime import datetime
from math import ceil, floor, log10

from django.db.models import Count, Q
from django.db.models.functions import ExtractMonth, ExtractYear
from django.utils import timezone

from api.models import Event


def event_calendar(raw_year=None, *, now=None):
    now = now or timezone.now()
    current_year = timezone.localtime(now).year
    try:
        year = int(raw_year)
    except (TypeError, ValueError):
        year = current_year
    if not 1900 <= year <= 2200:
        year = current_year
    years = set(Event.objects.exclude(match_date=None).annotate(year=ExtractYear('match_date')).order_by('year').values_list('year', flat=True).distinct())
    years = sorted({value for value in years if value is not None} | {current_year, year})
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime(year, 1, 1), tz)
    end = timezone.make_aware(datetime(year + 1, 1, 1), tz)
    rows = Event.objects.filter(match_date__gte=start, match_date__lt=end).annotate(month=ExtractMonth('match_date')).values('month').annotate(
        upcoming=Count('pk', filter=Q(match_date__gte=now)), past=Count('pk', filter=Q(match_date__lt=now)),
    ).order_by('month')
    counts = {row['month']: row for row in rows}
    peak = max((row['upcoming'] + row['past'] for row in counts.values()), default=0)
    raw_step = max(1, peak / 4)
    magnitude = 10 ** floor(log10(raw_step))
    step = ceil(raw_step / magnitude) * magnitude
    axis_max = step * 4
    bars = []
    for month in range(1, 13):
        row = counts.get(month, {'upcoming': 0, 'past': 0})
        past_height = round(row['past'] / axis_max * 148, 2)
        upcoming_height = round(row['upcoming'] / axis_max * 148, 2)
        bars.append({'month': calendar.month_abbr[month], 'upcoming': row['upcoming'], 'past': row['past'],
                     'total': row['upcoming'] + row['past'], 'x': 52 + (month - 1) * 50, 'label_x': 66 + (month - 1) * 50,
                     'past_height': past_height, 'past_y': round(174 - past_height, 2),
                     'upcoming_height': upcoming_height, 'upcoming_y': round(174 - past_height - upcoming_height, 2)})
    return {'year': year, 'current_year': current_year, 'years': years, 'bars': bars,
            'ticks': [{'value': tick * step, 'y': 174 - tick * 37, 'label_y': 177 - tick * 37} for tick in range(5)],
            'total': sum(bar['total'] for bar in bars),
            'upcoming': sum(bar['upcoming'] for bar in bars), 'past': sum(bar['past'] for bar in bars)}


def overview_cards(stats):
    definitions = [
        ('events', 'Total Events', 'calendar', 'green', 'All catalog events', 'dashboard:events'),
        ('tournaments', 'Tournaments', 'trophy', 'blue', 'Competitions in catalog', 'dashboard:tournaments'),
        ('venues', 'Venues', 'pin', 'purple', 'Places to experience live', 'dashboard:venues'),
        ('performers', 'Performers', 'people', 'red', 'Teams, artists & performers', 'dashboard:performers'),
        ('categories', 'Categories', 'layers', 'orange', 'Across all event types', 'dashboard:categories'),
        ('users', 'Registered Users', 'user', 'green', 'Active customer accounts', 'dashboard:users'),
    ]
    return [{'key': key, 'label': label, 'icon': icon, 'color': color, 'value': f'{stats[key]:,}', 'note': note, 'url_name': url}
            for key, label, icon, color, note, url in definitions]
