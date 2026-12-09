"""Storefront placement derives from catalog relationships, not performer names."""
from django.db.models import Q
from api.models import Event, Performer


def music_events_q():
    return (Q(category__name__iregex='music|concert') | Q(category__parent__name__iregex='music|concert') |
        Q(tournament__category__name__iregex='music|concert') | Q(tournament__category__parent__name__iregex='music|concert') |
        Q(category_name__iregex='music|concert') | Q(parent_category_name__iregex='music|concert'))


def football_events_q():
    return (Q(category__name__iexact='Football') | Q(tournament__category__name__iexact='Football') |
        Q(category_name__iexact='Football') | Q(subcategory_name__iexact='Football'))


def other_sports_q():
    sports = (Q(category__parent__name__iexact='Sports') | Q(category__name__iexact='Sports') |
        Q(parent_category_name__iexact='Sports') | Q(tournament__category__parent__name__iexact='Sports'))
    return sports & ~football_events_q() & ~music_events_q()


def performer_groups():
    groups = {'clubs': [], 'artists': []}
    music_ids, football_ids = set(), set()
    for predicate, identities in ((music_events_q(), music_ids), (football_events_q(), football_ids)):
        for row in Event.objects.filter(predicate).values_list('performer_a_id', 'performer_b_id', 'team_id_a', 'team_id_b'):
            identities.update(str(value) for value in row if value)
    for performer in Performer.objects.prefetch_related('categories__parent').order_by('name', 'pk'):
        names = {category.name.casefold() for category in performer.categories.all()}
        names.update(category.parent.name.casefold() for category in performer.categories.all() if category.parent_id)
        musical = bool(names & {'music', 'concerts', 'concert'}) or performer.pk in music_ids
        football = 'football' in names or performer.pk in football_ids
        if musical or performer.schema_type == 'music_group' or (performer.schema_type == 'person' and not names and performer.pk not in football_ids):
            groups['artists'].append(performer)
        elif football or (performer.schema_type == 'sports_team' and not names):
            groups['clubs'].append(performer)
    return groups
