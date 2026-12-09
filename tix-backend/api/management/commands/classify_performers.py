from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import Event, Performer
from cms.models import SitePage
from cms.content.performer_source_packs import reviewed_performer_types
from cms.public_cache import batch_public_cache_invalidation, bump_public_cache


class Command(BaseCommand):
    help = 'Assign categories from events and types from reviewed source pages or unambiguous CMS identities.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save changes; default is a preview.')

    def handle(self, *args, **options):
        categories = defaultdict(set)
        for a, b, category in Event.objects.exclude(category_id=None).values_list('performer_a_id', 'performer_b_id', 'category_id').iterator():
            for performer_id in (a, b):
                if performer_id:
                    categories[performer_id].add(category)
        evidence = defaultdict(set)
        for extra in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL).values_list('extra', flat=True).iterator():
            extra = extra or {}
            pid = str(extra.get('catalog_id') or extra.get('entity_id') or '')
            if not pid:
                continue
            if extra.get('entity_kind') == 'team':
                evidence[pid].add('sports_team')
            elif extra.get('entity_kind') == 'artist':
                kind = {'person': 'person', 'group': 'music_group'}.get(extra.get('artist_type'))
                if kind:
                    evidence[pid].add(kind)
        counts = {'types': 0, 'category_links': 0, 'conflicts': 0, 'unknown': 0}
        reviewed_types = reviewed_performer_types()
        through = Performer.categories.through
        with batch_public_cache_invalidation() as publication, transaction.atomic():
            for performer in Performer.objects.prefetch_related('categories').iterator(chunk_size=500):
                types = evidence[performer.pk]
                source_type = reviewed_types.get(performer.source_url)
                if source_type:
                    types.add(source_type)
                if len(types) > 1 or (types and performer.schema_type and performer.schema_type not in types):
                    counts['conflicts'] += 1
                elif not performer.schema_type and types:
                    counts['types'] += 1
                    if options['apply']:
                        Performer.objects.filter(pk=performer.pk, schema_type='').update(schema_type=next(iter(types)))
                elif not performer.schema_type:
                    counts['unknown'] += 1
                missing = categories[performer.pk] - {c.pk for c in performer.categories.all()}
                counts['category_links'] += len(missing)
                if options['apply'] and missing:
                    through.objects.bulk_create([through(performer_id=performer.pk, category_id=pk) for pk in missing], ignore_conflicts=True)
            if options['apply'] and (counts['types'] or counts['category_links']):
                bump_public_cache()
        self.stdout.write(('Applied' if options['apply'] else 'Preview') + ': ' + ', '.join(f'{k}={v}' for k, v in counts.items()))
        if publication.get('publication_failed'):
            raise CommandError('Types saved, but cache invalidation failed; restore cache connectivity.')
