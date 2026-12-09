from __future__ import annotations

from django.db import transaction
from django.db.models import Model, QuerySet


def sibling_queryset(instance: Model) -> QuerySet:
    manager = instance.__class__.objects
    if hasattr(instance, 'siblings'):
        return instance.siblings()
    return manager.all()


@transaction.atomic
def move_ordered(instance: Model, direction: str) -> bool:
    """Swap sort_order with the previous or next sibling. Returns True if moved."""
    if direction not in {'up', 'down'}:
        return False
    qs = list(sibling_queryset(instance).order_by('sort_order', 'pk'))
    ids = [obj.pk for obj in qs]
    try:
        index = ids.index(instance.pk)
    except ValueError:
        return False
    target = index - 1 if direction == 'up' else index + 1
    if target < 0 or target >= len(qs):
        return False
    other = qs[target]
    instance.sort_order, other.sort_order = other.sort_order, instance.sort_order
    instance.save(update_fields=['sort_order', 'updated_at'])
    other.save(update_fields=['sort_order', 'updated_at'])
    return True


def next_sort_order(queryset: QuerySet) -> int:
    last = queryset.order_by('-sort_order').values_list('sort_order', flat=True).first()
    return (last or 0) + 10


@transaction.atomic
def apply_sort_order(queryset: QuerySet, ordered_pks: list[int]) -> bool:
    """Assign sort_order 10, 20, … to rows in ``ordered_pks`` (must match queryset pks)."""
    expected = set(queryset.values_list('pk', flat=True))
    if set(ordered_pks) != expected:
        return False
    model = queryset.model
    for index, pk in enumerate(ordered_pks):
        model.objects.filter(pk=pk).update(sort_order=(index + 1) * 10)
    return True
