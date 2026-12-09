from django.core.management.base import BaseCommand



class Command(BaseCommand):
    help = 'Fetch events and tournaments from SeatsBrokers external API and store in MySQL.'

    def add_arguments(self, parser):
        parser.add_argument('--report', help='JSON results for the tournament/all-events backfill.')
        parser.add_argument('--all-events', action='store_true',
                            help='Use /all-events instead of /events (upsert only).')
        parser.add_argument('--tournament-id', action='append', default=[],
                            help='Sync /all-events for this tournament; repeat for multiple IDs.')
        parser.add_argument('--football-tournaments', action='store_true',
                            help='Sequentially sync the supplied football tournament IDs.')

        parser.add_argument(
            '--events-only',
            action='store_true',
            help='Sync only events',
        )
        parser.add_argument(
            '--tournaments-only',
            action='store_true',
            help='Sync only tournaments',
        )
        parser.add_argument(
            '--venues-only',
            action='store_true',
            help='Sync only venues (seating blocks and categories)',
        )
        parser.add_argument(
            '--start-page',
            type=int,
            default=1,
            help='Events API page to start from (default: 1)',
        )

    def handle(self, *args, **options):
        from django.core.management.base import CommandError
        from api.models import ApiConnection
        from api.services.catalog_jobs import enqueue, worker_once
        scopes = [key.removesuffix('_only') for key in ('events_only', 'tournaments_only', 'venues_only') if options[key]]
        if len(scopes) > 1:
            raise CommandError('Choose only one sync scope.')
        connection = ApiConnection.objects.filter(key='seatsbrokers', enabled=True).first()
        if not connection:
            raise CommandError('Configure the catalog connection in Admin > Advanced > Config first.')
        ids = list(options['tournament_id'])
        if options['football_tournaments']:
            from api.services.category_taxonomy import FOOTBALL_TOURNAMENT_IDS
            ids.extend(FOOTBALL_TOURNAMENT_IDS)
        if ids or options['all_events']:
            from contextlib import nullcontext
            from django.db import connection as db
            from api.services.catalog_jobs import catalog_lock
            from api.services.seatsbrokers import SeatsBrokersClient, SeatsBrokersError
            from api.services.sync import sync_events
            from api.services.catalog_reset import preserve_editorial_fields
            from cms.public_cache import batch_public_cache_invalidation
            if scopes and scopes != ['events']:
                raise CommandError('Tournament filters require events scope.')
            import json
            from pathlib import Path
            results = []
            report_path = Path(options['report']) if options['report'] else None
            def save_report(complete):
                if report_path:
                    report_path.write_text(json.dumps({'complete': complete, 'results': results}, indent=2) + '\n')
            save_report(False)
            lock = catalog_lock() if db.vendor == 'mysql' else nullcontext(True)
            with lock as acquired:
                if not acquired:
                    raise CommandError('Another catalog sync is running.')
                with batch_public_cache_invalidation(defer_catalog=True), preserve_editorial_fields():
                    client = SeatsBrokersClient(connection=connection)
                    for tournament_id in dict.fromkeys(ids or [None]):
                        self.stdout.write(f'Syncing tournament {tournament_id}')
                        try:
                            count = sync_events(client=client, log=self.stdout.write,
                                                start_page=max(1, options['start_page']), tournament_id=tournament_id, all_events=True)
                        except SeatsBrokersError as exc:
                            # Supplier failures must not prevent independent tournaments
                            # from being attempted. Preserve the final failure exit code.
                            results.append({'tournament_id': tournament_id, 'status': 'failed',
                                            'error': str(exc)})
                            self.stderr.write(self.style.WARNING(f'Tournament {tournament_id} incomplete: {exc}'))
                        else:
                            results.append({'tournament_id': tournament_id, 'status': 'complete', 'synced': count})
                        save_report(False)
            save_report(True)
            failed = [r['tournament_id'] for r in results if r['status'] == 'failed']
            self.stdout.write(f'Tournaments complete: {len(results) - len(failed)}/{len(results)}')
            if failed:
                raise CommandError('Incomplete tournaments (saved rows retained): ' + ', '.join(str(t) for t in failed))
            return
        run, created = enqueue(connection, trigger='command', scope=scopes[0] if scopes else 'all', start_page=max(1, options['start_page']))
        self.stdout.write(f'Sync #{run.pk}: {run.status}. Live progress is available in Admin > Advanced > Config.')
        worker_once()
        run.refresh_from_db()
        self.stdout.write(f'Sync #{run.pk}: {run.status}; counts: {run.counts}')
        if run.status == 'failed':
            raise CommandError(run.error)
