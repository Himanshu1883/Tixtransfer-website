"""One-time: save the text team and tournament pages used to generate into the empty admin fields.

Team and tournament pages no longer fill blank headings, kickers, text or buttons when they are
served (cms/generated_copy.py): a blank field now shows nothing. Run this once after deploying so
pages keep the wording they had ("Upcoming Arsenal matches", "Browse Other Teams"…) and the admin
shows exactly what the site shows. Only empty fields are filled; nothing typed in the admin is
changed. Live counts ("32 upcoming fixtures") are not saved, as they would go out of date.

    python manage.py backfill_entity_section_copy            # report only
    python manage.py backfill_entity_section_copy --apply
"""
from collections import Counter
from contextlib import contextmanager

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from cms.generated_copy import COPY_FIELDS, fill_generated_copy
from cms.models import PageSection, SitePage
from cms.services import serialize_section

KINDS = ('team', 'tournament')


@contextmanager
def _request_memo_scope():
    from cms.public_cache import _request_memo

    token = _request_memo.set({})
    try:
        yield
    finally:
        _request_memo.reset(token)


class Command(BaseCommand):
    help = 'Save generated team/tournament section text into empty admin fields (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the text (default: report only).')
        parser.add_argument('--kind', choices=KINDS, help='Only team or only tournament pages.')
        parser.add_argument('--page', help='Only the page with this slug.')

    def handle(self, *args, **options):
        apply = options['apply']
        pages = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL,
                                        extra__entity_kind__in=[options['kind']] if options['kind'] else KINDS)
        if options['page']:
            pages = pages.filter(slug=options['page'])
        limits = {name: PageSection._meta.get_field(name).max_length for name in COPY_FIELDS}
        filled, sections_changed, examples = Counter(), 0, {}
        total = pages.count()
        self.stdout.write(f'Checking {total} pages…')
        for done, page in enumerate(pages.order_by('pk').iterator(chunk_size=50), start=1):
            # One request memo per page, as when the site serves it: catalogue rows are fetched once
            # per page instead of once per section.
            with transaction.atomic(), fill_generated_copy(), _request_memo_scope():
                for section in page.sections.prefetch_related('items'):
                    # Every text field already set: nothing to fill, so skip the (slow) render.
                    if all(str(getattr(section, name) or '').strip() for name in COPY_FIELDS):
                        continue
                    payload = serialize_section(section, include_hidden=True, page=page)
                    updates = {}
                    for name in COPY_FIELDS:
                        if str(getattr(section, name) or '').strip():
                            continue
                        value = str(payload.get(name) or '').strip()
                        if value:
                            updates[name] = value[:limits[name]] if limits[name] else value
                    if not updates:
                        continue
                    sections_changed += 1
                    template = (section.extra or {}).get('template_key') or section.key
                    for name, value in updates.items():
                        filled[name] += 1
                        examples.setdefault((template, name), f'{page.slug}: {value[:70]}')
                    if apply:
                        # update() skips the per-save cache refresh; the cache is cleared once below.
                        PageSection.objects.filter(pk=section.pk).update(**updates, updated_at=timezone.now())
            if done % 25 == 0 or done == total:
                self.stdout.write(f'  {done}/{total} pages · {sum(filled.values())} fields so far')
                self.stdout.flush()
        verb = 'Filled' if apply else 'Would fill'
        self.stdout.write(f'{verb} {sum(filled.values())} fields in {sections_changed} sections '
                          f'({", ".join(f"{n} {name}" for name, n in filled.most_common())}).')
        for (template, name), example in sorted(examples.items())[:60]:
            self.stdout.write(f'  {template} · {name} — {example}')
        if apply and sections_changed:
            from cms.public_cache import bump_public_cache

            bump_public_cache()
            self.stdout.write('Cleared the CMS page cache.')
        elif not apply:
            self.stdout.write('Dry run: nothing saved. Re-run with --apply to save.')
