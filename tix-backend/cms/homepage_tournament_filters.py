"""Catalogue identities for editable homepage tournament tabs."""
from api.models import Tournament
from cms.arabic_display import arabic_display

DEFAULT_NAMES = [
    ('Premier League', 'الدوري الإنجليزي الممتاز', ('Premier League', 'English Premier League')),
    ('Champions League', 'دوري أبطال أوروبا', ('Champions League', 'UEFA Champions League')),
    ('Serie A', 'الدوري الإيطالي', ('Serie A', 'Italian Serie A', 'Italy Serie A')),
    ('La Liga', 'الدوري الإسباني', ('La Liga', 'LaLiga', 'Spanish La Liga')),
]

def tournament_tabs(extra):
    if 'tournament_filter_ids' in extra:
        ids = list(dict.fromkeys(str(value) for value in extra['tournament_filter_ids']))
        rows = Tournament.objects.in_bulk(ids)
        return [{'key': f'tournament:{pk}', 'id': pk, 'label': rows[pk].tournament_name,
                 'label_ar': next((ar for _, ar, names in DEFAULT_NAMES if rows[pk].tournament_name in names), arabic_display(rows[pk].tournament_name))} for pk in ids if pk in rows]
    names = [name for _, _, variants in DEFAULT_NAMES for name in variants]
    rows = list(Tournament.objects.filter(tournament_name__in=names))
    result = []
    for label, ar, variants in DEFAULT_NAMES:
        row = next((row for name in variants for row in rows if row.tournament_name == name), None)
        if row:
            result.append({'key': f'tournament:{row.pk}', 'id': str(row.pk), 'label': label, 'label_ar': ar})
    return result


def mixed_competition_events(qs, extra):
    """Interleave upcoming competitions, with CMS priorities first in every round."""
    from django.db.models import Case, When, Value, IntegerField, CharField, F, Window
    from django.db.models.functions import Coalesce, NullIf, RowNumber
    from cms.catalog.event_filters import tournament_events_filter_q
    tabs = tournament_tabs(extra)
    configured = extra.get('event_priority_tournament_ids')
    if isinstance(configured, list):
        ids = list(dict.fromkeys(str(pk) for pk in configured))
    else:
        preferred = ('Premier League', 'English Premier League', 'Serie A', 'Italian Serie A', 'Italy Serie A')
        ids = [row['id'] for name in preferred for row in tabs if row['label'] == name]
        ids = list(dict.fromkeys(ids + [row['id'] for row in tabs]))
    chronological = [F('lifecycle_start' if 'lifecycle_start' in qs.query.annotations else 'match_date').asc(nulls_last=True), F('event_id').asc()]
    group = Case(*[When(tournament_events_filter_q([pk]), then=Value('priority:' + pk)) for pk in ids],
        default=Coalesce(NullIf('tournament_id_external', Value('')), NullIf('tournament_name', Value('')), Value('other')),
        output_field=CharField())
    priority = Case(*[When(tournament_events_filter_q([pk]), then=Value(index)) for index, pk in enumerate(ids)],
        default=Value(len(ids)), output_field=IntegerField())
    return qs.annotate(homepage_competition_priority=priority,
        homepage_competition_round=Window(expression=RowNumber(), partition_by=[group], order_by=chronological))
